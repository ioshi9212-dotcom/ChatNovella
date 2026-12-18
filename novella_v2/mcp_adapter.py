"""Streamable HTTP MCP adapter for V3, using the same isolated REST engine.

The V3 server exposes /mcp without an API token. Keep the service private
at the hosting/network level if novels must not be public. Blocking store I/O stays in
Starlette's thread pool so a session lock cannot block the async server.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated, Any, Callable, Literal

from pydantic import Field

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.concurrency import run_in_threadpool

from .engine import Engine, EngineError
from . import file_stream, dynamic_context
from .hooks import HookProblem
from .threads import ThreadProblem
from .mcp_models import (
    AnchorBlock, AuditReport, Checksum, Correction, MemoryCompaction, HistoricalArc, HistoricalHook, StoryPlan, NewCharacterProposal,
    RangeBlock, Relationships,
    RequestId, ReviewCheck, RuleCheck, SessionId, State, Turn, Version,
)


def build_mcp(engine: Callable[[], Engine]) -> FastMCP:
    # Current Amvera application keeps its existing domain after the
    # main-branch V2 switchover; allow that host without a new secret.
    # Override only if the project uses a different actual hostname.
    host = os.getenv(
        "CHATNOVELLA_V3_PUBLIC_HOST",
        "",
    ).strip().lower()
    hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*", "testserver"]
    origins = ["https://chatgpt.com", "http://localhost:*", "http://127.0.0.1:*"]
    if host:
        if any(c in host for c in "/:@?# "):
            raise RuntimeError("CHATNOVELLA_V3_PUBLIC_HOST must contain only the actual public hostname")
        hosts += [host, host + ":*"]
        origins += ["https://" + host]
    server = FastMCP(
        "ChatNovella V3",
        instructions=Path(__file__).with_name("MCP_INSTRUCTIONS.md" if engine().file_stream_enabled else "MCP_INSTRUCTIONS_LEGACY.md").read_text(encoding="utf-8"),
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts, allowed_origins=origins),
    )
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
    repeat = ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                             idempotentHint=True, openWorldHint=False)

    async def call(method: str, *args, **kwargs) -> Any:
        try:
            return await run_in_threadpool(getattr(engine(), method), *args, **kwargs)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None
        except HookProblem as exc:
            raise ToolError(f"INVALID_HOOK: {exc}") from None
        except ThreadProblem as exc:
            raise ToolError(f"INVALID_THREAD: {exc}") from None
        except (ValueError, TypeError, KeyError):
            raise ToolError("INVALID_VALUE: Invalid V3 field value or type") from None

    @server.tool(annotations=read)
    async def load_v3_instructions(rules_only: bool = False) -> dict[str, Any]:
        """Use rules_only=true at chat bootstrap before the director. Full pair only for explicit inspection; turn packets always supply fresh Rules and Skin Builder."""
        return await call("load_instructions", rules_only)

    @server.tool(annotations=read)
    async def get_v3_instruction_versions() -> dict[str, Any]:
        """Return only instruction hashes, without full texts or a gameplay turn."""
        return await call("instruction_versions")

    @server.tool(annotations=write)
    async def create_v3_novel(
        original: str, names: dict[str, str],
        relationships: Relationships | None = None,
        initial_threads: Any = None,
        initial_hooks: Any = None,
    ) -> dict[str, Any]:
        """Save NEW NV3_ original and live novel verbatim, without splitting. Omit legacy initial_threads/initial_hooks:
        initialize story memory with backfill_v3_hooks after canon approval.
        Preview full canon before approval. Never migrate LITE_.
        """
        return await call(
            "create", original, [], names, None,
            relationships.model_dump() if relationships is not None else None,
            initial_threads, initial_hooks,
        )

    @server.tool(annotations=read)
    async def get_v3_status(session_id: SessionId) -> dict[str, Any]:
        """Read current V3 version, canon hash, approval, turn and required audit."""
        return await call("status", session_id)

    @server.tool(annotations=write)
    async def approve_v3_canon(
        session_id: SessionId, expected_version: Version, canon_hash: Checksum,
        confirmation: str,
    ) -> dict[str, Any]:
        """Only after explicit reader approval of the complete preview and exact canon_hash; does not create a scene."""
        return await call("approve", session_id, expected_version, canon_hash, confirmation)

    @server.tool(annotations=write)
    async def set_v3_opening(
        session_id: SessionId, expected_version: Version, state: State,
        relationships: Relationships | None = None,
    ) -> dict[str, Any]:
        """Set the approved starting physical scene at turn zero, with all eight state fields. Preserve author relationships and rule."""
        return await call("set_opening", session_id, expected_version, state.model_dump(),
                          relationships.model_dump() if relationships is not None else None)

    @server.tool(annotations=read)
    async def add_v3_character(
        session_id: SessionId, expected_version: Version,
        name: str, display: str, established_text: str,
    ) -> dict[str, Any]:
        """Validate a temporary NPC proposal only. Pass returned proposal in submit_v3_scene_context.new_characters (or prepare_v3_context.new_characters in legacy mode); final successful scene save creates permanent files."""
        return await call("add_character", session_id, expected_version, name, display, established_text)

    @server.tool(annotations=write)
    async def backfill_v3_hooks(
        session_id: SessionId, expected_version: Version,
        additions: list[HistoricalHook], arc_repairs: list[HistoricalArc] | None = None,
    ) -> dict[str, Any]:
        """One-off safe existing-session story-memory backfill. Each hook MUST
        quote the original author text (origin_turn=0) or a real archived scene.
        Does not rewrite scenes, canon or relationships. Explicit arc_repairs can restore
        missing open arcs with archived evidence; use stable existing arc IDs.
        Supply origin_turn and optional last_turn/last_evidence separately.
        Reopen an incorrectly closed hook with reopen=true and the same identity.
        Reconcile an existing open hook with historical closure using reconcile=true.
        The latest turn cannot be used while rollback is possible.
        """
        return await call("backfill_hooks", session_id, expected_version,
                          [h.model_dump() for h in additions],
                          [a.model_dump() for a in (arc_repairs or [])])

    @server.tool(annotations=repeat)
    async def start_v3_file_turn(session_id: SessionId, reader_text: str,
                                 request_id: RequestId) -> dict[str, Any]:
        """Start full Rules, live questionnaire, timeline, state, relations, arcs, hooks, recent scenes and POV knowledge.
        Read one complete chunk per execution. Never use hash-only.
        Reuse the request ID to resume or recover an already committed turn."""
        try:
            return await run_in_threadpool(file_stream.start, engine(), session_id, reader_text, request_id)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None
        except (HookProblem, ThreadProblem, ValueError, TypeError, KeyError) as exc:
            raise ToolError(f"INVALID_VALUE: {exc}") from None

    @server.tool(annotations=repeat)
    async def load_v3_npc_knowledge(
        session_id: SessionId, packet_id: str, request_id: RequestId,
        participants: list[str], new_characters: list[NewCharacterProposal] | None = None,
    ) -> dict[str, Any]:
        """Load individual knowledge for NPCs relevant to the scene, without committing to their appearance.
        All author biographies are already in novel.md. Add other NPCs with this same tool;
        only new files are appended. After sealing, adding a new NPC invalidates only the artistic tail; seal again. Empty list is valid for POV alone."""
        try:
            return await run_in_threadpool(file_stream.participants, engine(), session_id,
                packet_id, request_id, participants,
                [row.model_dump() for row in new_characters] if new_characters is not None else None)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None
        except (HookProblem, ThreadProblem, ValueError, TypeError, KeyError) as exc:
            raise ToolError(f"INVALID_VALUE: {exc}") from None

    @server.tool(annotations=repeat)
    async def submit_v3_scene_context(
        session_id: SessionId, packet_id: str, request_id: RequestId,
        scene_context: dict[str, Any],
    ) -> dict[str, Any]:
        """Submit or replace a structured, source-based scene context (up to 36000 characters).
        Include POV and every loaded NPC. No future script. Then seal and read the final context and Skin Builder.
        Required keys: continuity, characters, relationships, history, world_activity, arcs_hooks, hidden_lore, source_index.
        Each character: appearance and character literal excerpts (arrays), profile_note, knows, does_not_know, beliefs, sources."""
        try:
            return await run_in_threadpool(dynamic_context.submit, engine(), session_id,
                                           packet_id, request_id, scene_context)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None

    @server.tool(annotations=read)
    async def load_v3_source(
        session_id: SessionId, packet_id: str, request_id: RequestId,
        source: Literal["novel", "state", "timeline", "relationships", "arcs", "hooks",
                        "knowledge", "original", "rules", "skin_builder", "scene_context"],
        character_id: str | None = None, chunk_index: int = 0, raw: bool = False,
    ) -> dict[str, Any]:
        """Read a specific source page at any active phase, including after seal.
        Knowledge requires the stable character ID; raw=true bypasses audited memory projection.
        Other sources use no character ID. History remains search_v3_history.
        Read-only retrieval does not load an NPC for actual participation."""
        try:
            return await run_in_threadpool(dynamic_context.source, engine(), session_id,
                                           packet_id, request_id, source, character_id, chunk_index, raw)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None

    @server.tool(annotations=repeat)
    async def seal_v3_file_turn(
        session_id: SessionId, packet_id: str, request_id: RequestId,
    ) -> dict[str, Any]:
        """After full knowledge reading, append Skin Builder last.
        Read every remaining full-text chunk. Write only when ready_to_write=true. Save using read_token, not chunk_hashes."""
        try:
            return await run_in_threadpool(file_stream.seal, engine(), session_id, packet_id,
                request_id)
        except EngineError as exc:
            raise ToolError(f"{exc.code}: {exc}") from None
        except (HookProblem, ThreadProblem, ValueError, TypeError, KeyError) as exc:
            raise ToolError(f"INVALID_VALUE: {exc}") from None

    @server.tool(annotations=repeat)
    async def prepare_v3_context(
        session_id: SessionId, reader_text: str, participants: list[str],
        kind: Literal["audit", "canon"], request_id: RequestId,
    ) -> dict[str, Any]:
        """Read full canon preview or mandatory audit. Ordinary turns use start_v3_file_turn."""
        return await call("prepare", session_id, reader_text, participants, kind, request_id)

    @server.tool(annotations=repeat)
    async def read_v3_chunk(session_id: SessionId, packet_id: str, index: int) -> dict[str, Any]:
        """Read one full chunk in order; reread a missing specific chunk as needed. ready_to_write confirms delivery only."""
        return await call("read_chunk", session_id, packet_id, index)

    @server.tool(annotations=repeat)
    async def save_v3_turn(session_id: SessionId, turn: Turn) -> dict[str, Any]:
        """In collector mode require the final director packet ID and hashes, not the raw collector packet.
        When scene_review_enabled=false, save final narration directly without review.
        Atomically save scene, short timeline summary of each episode, witnessed knowledge, canon_updates and evidence-backed hook_updates. Never
        erase old unresolved hooks when advancing another one. Publish only after saved=true."""
        return await call("commit", session_id, turn.model_dump(exclude_unset=True))

    @server.tool(annotations=write)
    async def finish_v3_audit(
        session_id: SessionId, expected_version: Version, packet_id: str,
        report: AuditReport, chunk_hashes: list[Checksum] | None = None,
        corrections: dict[str, Correction] | None = None, read_token: str | None = None,
        memory_compactions: list[MemoryCompaction] | None = None,
    ) -> dict[str, Any]:
        """Finish required 15/60 audit after all verified chunks. Corrections require file hashes/reasons and witnessed evidence; never rewrite original/history or relationship rules."""
        return await call(
            "audit", session_id, expected_version, packet_id, chunk_hashes,
            report.model_dump(exclude_none=True),
            {k: v.model_dump(exclude_none=True) for k, v in (corrections or {}).items()},
            read_token, [v.model_dump() for v in (memory_compactions or [])],
        )

    @server.tool(annotations=read)
    async def search_v3_history(
        session_id: SessionId, start: int = 1, end: int | None = None, query: str = "",
        limit: int = 30, mode: Literal["index", "full"] = "index", offset: int = 0,
    ) -> dict[str, Any]:
        """File-stream: bounded exact-text search returns turn IDs; paginate with next_end.
        To read one complete archived turn set start=end=turn, mode=full and follow next_offset.
        Legacy mode retains original response."""
        if engine().file_stream_enabled:
            return await call("history_page", session_id, start, end, query, limit, mode, offset)
        return {"scenes": await call("history", session_id, start, end, query)}

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, openWorldHint=False))
    async def rollback_v3_turn(
        session_id: SessionId, expected_version: Version, request_id: RequestId, reason: str,
    ) -> dict[str, Any]:
        """Only on explicit reader request, use current version and exact last saved request_id for single undo, or request_id="rollback-to:N" to restore the end of turn N (0 = opening). Requires a stored checkpoint; all later scenes are archived. No new game turn."""
        return await call("rollback", session_id, expected_version, request_id, reason)

    return server
