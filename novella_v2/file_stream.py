"""Experimental per-file turn transport. No model-generated context file."""
from __future__ import annotations

import json
from hashlib import sha256
import secrets
import shutil

from .engine import (CHUNK_SIZE, LEGACY_MODE, EngineError, atomic, chunks, digest, dump,
                     need, validate_state, validate_relations, _recent_turns,
                     _seen_request, _archived_request, CHARACTER_RULE)
from . import hooks as story_hooks, threads as open_threads, memory_views


def chunk_path(path, packet, index):
    return path / "system" / "file_stream" / packet["id"] / (packet["hashes"][index] + ".txt")


def verify_snapshot(path, packet):
    for index, expected in enumerate(packet["hashes"]):
        target = chunk_path(path, packet, index)
        need(target.is_file() and sha256(target.read_bytes()).hexdigest() == expected,
             "PACKET_CHANGED", "A file-stream snapshot chunk changed")


def _append(engine, path, packet, documents, reset=False):
    """Keep immutable chunks independently; append metadata only, never reread old text."""
    if reset:
        shutil.rmtree(path / "system" / "file_stream", ignore_errors=True)
    for name, text in documents:
        parts = chunks(text)
        file_hash = digest(text)
        for index, part in enumerate(parts):
            size = len(part.encode("utf-8"))
            packet["offsets"].append([0, size])
            packet["hashes"].append(digest(part))
            packet["documents"].append({"file": name, "file_chunk": index,
                                        "file_chunks": len(parts), "file_sha256": file_hash})
            target = chunk_path(path, packet, len(packet["hashes"]) - 1)
            if not target.is_file() or sha256(target.read_bytes()).hexdigest() != digest(part):
                atomic(target, part)
    packet["sha256"] = digest(dump(packet["hashes"]))


def check_reminder(engine, meta, packet):
    return None


def _manifest(engine, packet, meta, reused=False):
    result = engine._manifest(packet, meta["audit_due"], reused)
    result["file_stream"] = True
    result["dynamic_context_enabled"] = bool(packet.get("dynamic_context"))
    result["external_canon_enabled"] = bool(packet.get("external_canon"))
    result.pop("chunk_hashes", None)
    result.pop("sha256", None)
    result["documents"] = packet["documents"]
    if packet.get("dynamic_context"):
        result["scene_context_required"] = not bool(packet.get("scene_context_sha256"))
        result["scene_context_chars"] = packet.get("scene_context_chars", 0)
    if "cast" in packet:
        result["cast"] = packet["cast"]
    result["ready_to_write"] = packet["phase"] == "stream_skin" and result["all_chunks_read"]
    result["ready_to_audit"] = packet["phase"] == "stream_audit" and result["all_chunks_read"]
    if result["ready_to_write"] or result["ready_to_audit"]:
        result["read_token"] = packet["read_token"]
    return result


def _check(engine, path, meta, packet_id, request_id):
    packet = meta.get("packet")
    need(packet is not None and packet.get("file_stream") and
         packet["id"] == packet_id and packet["version"] == meta["version"],
         "PACKET_EXPIRED", "Resume the current file stream")
    need(packet["request_id"] == request_id, "REQUEST_ID_MISMATCH", "Use original request")
    need(engine.file_stream_enabled and not engine.scene_context_enabled and not engine.scene_review_enabled,
         "STREAM_MODE", "File stream requires collector and strict review disabled")
    need((path / "system" / "file_stream" / packet["id"]).is_dir(),
         "PACKET_CHANGED", "File snapshots missing")
    need(bool(packet.get("dynamic_context")) == engine.dynamic_context_enabled and
         bool(packet.get("external_canon")) == engine.external_canon_enabled,
         "CONTEXT_MODE_CHANGED", "Restart the same logical request in the current context mode")
    if packet["phase"] == "stream_skin":
        check_reminder(engine, meta, packet)
    need(packet["source_signature"] == engine._source_signature(
         path, set(packet["participants"]) - set(packet["new_characters"]), "turn"),
         "SOURCE_CHANGED", "A source changed; restart the turn")
    for name, key in (("rules.md", "rules_sha256"), ("skin_builder.md", "skin_sha256")):
        need(digest(engine._read(engine.instructions, name)) == packet[key],
             "RULES_VERSION_CHANGED" if name == "rules.md" else "SKIN_VERSION_CHANGED",
             "Instructions changed; restart the turn")
    return packet


def start(engine, sid, reader_text, request_id):
    need(isinstance(reader_text, str) and isinstance(request_id, str)
         and 1 <= len(request_id) <= 100, "INPUT_TEXT", "Invalid reader input or request")
    need(engine.file_stream_enabled and not engine.scene_context_enabled and not engine.scene_review_enabled,
         "STREAM_MODE", "File stream requires collector and strict review disabled")
    with engine._locked(sid) as (path, meta):
        if _seen_request(meta, request_id):
            old, reverted = _archived_request(path, request_id)
            if old is not None:
                need(not reverted and not meta.get("requests", {}).get(request_id, {}).get("reverted")
                     and old["reader_text"] == reader_text,
                     "REQUEST_REUSED", "Request was committed or rolled back")
                return {"already_committed_duplicate": True, "saved": True,
                        "turn": old["turn"], "version": meta["version"],
                        "narration": old["narration"], "request_id": request_id}
        need(meta["approved"] and not meta["audit_due"], "AUDIT_GATE",
             "Approval or mandatory audit required")
        old = meta.get("packet")
        if old and old.get("file_stream") and old["request_id"] == request_id:
            need(old["reader_text"] == reader_text, "REQUEST_REUSED", "Reader input changed")
            try:
                current = _check(engine, path, meta, old["id"], request_id)
                verify_snapshot(path, current)
                return _manifest(engine, current, meta, True)
            except EngineError as exc:
                if exc.code not in {"PACKET_EXPIRED", "PACKET_CHANGED", "SOURCE_CHANGED",
                                    "RULES_VERSION_CHANGED", "SKIN_VERSION_CHANGED", "CONTEXT_MODE_CHANGED"}:
                    raise
                # Rebuild only when the original snapshot truly expired.
                # Keep the same logical request ID and reader input.
    with engine._locked(sid) as (path, meta):
        need(meta["approved"] and not meta["audit_due"],
             "STALE_VERSION", "Session changed during preparation")
        cast = engine._cast(path)
        state = json.loads(engine._read(path, "state.md"))
        validate_state(state, cast, meta["turn"])
        need(state["location"] != "НЕ ЗАДАНА", "OPENING_MISSING", "Set opening")
        rules = engine._rules()
        skin = engine._read(engine.instructions, "skin_builder.md")
        novel = engine._read(path, "novel.md")
        relations = engine._read(path, "relationships.md")
        need(not meta.get("novel_hash") or digest(novel) == meta["novel_hash"],
             "CANON_CHANGED", "Author canon changed")
        rel = validate_relations(json.loads(relations), cast)
        need(not meta.get("relation_rule_hash") or digest(rel["rules"]) == meta["relation_rule_hash"],
             "RELATION_RULE_CHANGED", "Relationship rule changed")
        need(not meta.get("relationship_file_hash") or digest(relations) == meta["relationship_file_hash"],
             "RELATION_FILE_CHANGED", "Relationship file changed")
        ledger = engine._hook_ledger(path, meta)
        arcs = (engine._read(path, "open_threads.md") if (path / "open_threads.md").exists()
                else open_threads.HEADER)
        story_hooks.validate_links(story_hooks.parse(ledger, cast), open_threads.parse(arcs))
        recent = _recent_turns(path, 3)
        views = memory_views.load(engine, path)
        docs = [("rules.md", rules), ("novel.md", novel),
                ("timeline.md", memory_views.read(engine, path, "timeline.md", views)), ("state.md", engine._read(path, "state.md")),
                ("relationships.md", relations), ("open_threads.md", arcs), ("hooks.md", ledger)]
        if engine.external_canon_enabled:
            docs = [(name, text) for name, text in docs if name not in ("novel.md", "state.md")]
            docs[1:1] = [("state.md", engine._read(path, "state.md")),
                         ("canon_changes.json", engine.external_canon_changes(path))]
        docs += [(f"history/{row['turn']}.json", dump(row)) for row in recent]
        docs += [("knowledge/pov.md", memory_views.read(engine, path, "knowledge/pov.md", views))]
        if engine.dynamic_context_enabled:
            # State and the first complete artistic instruction precede collection.
            # Keep original source documents, never a summary of a previous context.
            by_name = dict(docs)
            first_names = ["rules.md", "state.md"]
            docs = [(name, by_name[name]) for name in first_names] + [
                ("skin_builder_initial.md", skin)] + [
                (name, text) for name, text in docs if name not in first_names]
        p = {"id": secrets.token_hex(16), "kind": "turn", "version": meta["version"],
             "reader_text": reader_text, "request_id": request_id, "participants": [],
             "new_characters": {}, "cast": json.loads(engine._read(path, "system/cast.json")),
             "source_signature": engine._source_signature(path, set(), "turn"),
             "instructions_mode": LEGACY_MODE, "file_stream": True, "phase": "stream_world",
             "dynamic_context": engine.dynamic_context_enabled,
             "external_canon": engine.external_canon_enabled,
             "rules_sha256": digest(rules), "skin_sha256": digest(skin),
             "scene_review_enabled": False, "skin_chunk_start": None,
             "hashes": [], "received": [], "offsets": [], "documents": []}
        _append(engine, path, p, docs, reset=True)
        atomic(path / "system/meta.json", dump({**meta, "packet": p}))
        return _manifest(engine, p, meta)


def participants(engine, sid, packet_id, request_id, ids, proposals=None):
    with engine._locked(sid) as (path, meta):
        p = _check(engine, path, meta, packet_id, request_id)
        need(p["phase"] in ("stream_world", "stream_characters", "stream_skin"),
             "STREAM_PHASE", "Select characters in an active turn")
        cast = engine._cast(path)
        need(isinstance(ids, list) and all(isinstance(i, str) for i in ids) and len(ids) == len(set(ids)), "PARTICIPANTS", "Unique IDs")
        proposed = engine._character_proposals(proposals, cast)
        need(set(proposed) <= set(ids), "CHARACTER_PROPOSALS", "Select proposed characters")
        need(set(ids) <= cast | set(proposed) | set(p["new_characters"]),
             "UNKNOWN_CHARACTER", "Unknown cast ID")
        for name, row in proposed.items():
            need(name not in p["new_characters"] or p["new_characters"][name] == row,
                 "CHARACTER_PROPOSALS", "Do not change staged proposal")
        new = set(ids) - set(p["participants"])
        first = p["phase"] == "stream_world"
        if not first and not new:
            return _manifest(engine, p, meta, True)
        if p["phase"] == "stream_skin":
            # Discard only the artistic tail; preserve all world and previous NPC reads.
            boundary = p["artistic_start"]
            for key in ("documents", "hashes", "offsets"):
                p[key] = p[key][:boundary]
            p["received"] = [i for i in p["received"] if i < boundary]
            p["skin_chunk_start"] = None
            p.pop("read_token", None)
            p["phase"] = "stream_characters"
        need(len(p["received"]) == len(p["hashes"]), "PACKET_INCOMPLETE",
             "Read every current full-text chunk before selecting additional participants")
        if p.get("dynamic_context"):
            # A changed cast invalidates the collected character dossiers.
            for key in ("scene_context", "scene_context_sha256", "scene_context_chars"):
                p.pop(key, None)
        p["new_characters"].update(proposed)
        docs = []
        views = memory_views.load(engine, path)
        for name in sorted(new):
            knowledge = f"knowledge/{name}.md"
            if name in p["new_characters"]:
                docs.append((knowledge, "# Новые знания: " + name + "\n"))
            else:
                docs.append((knowledge, memory_views.read(engine, path, knowledge, views)))
        p["participants"] = sorted(set(p["participants"]) | set(ids))
        p["source_signature"] = engine._source_signature(
            path, set(p["participants"]) - set(p["new_characters"]), "turn")
        p["phase"] = "stream_characters"
        _append(engine, path, p, docs)
        atomic(path / "system/meta.json", dump(meta))
        return _manifest(engine, p, meta)


def seal(engine, sid, packet_id, request_id, story_plan=None):
    with engine._locked(sid) as (path, meta):
        p = _check(engine, path, meta, packet_id, request_id)
        need(story_plan is None, "STORY_PLAN_DISABLED", "V3 has no mandatory story plan")
        if p["phase"] == "stream_skin":
            return _manifest(engine, p, meta, True)
        need(p["phase"] == "stream_characters" and len(p["received"]) == len(p["hashes"]),
             "PACKET_INCOMPLETE", "Read the full world and selected personal knowledge first")
        if p.get("dynamic_context"):
            need(bool(p.get("scene_context_sha256")), "SCENE_CONTEXT_REQUIRED",
                 "Submit structured context for POV and the selected NPCs before sealing")
        p["artistic_start"] = len(p["hashes"])
        p["author_reminder_sha256"] = None
        if p.get("dynamic_context"):
            _append(engine, path, p, [
                ("state_final.md", engine._read(path, "state.md")),
                ("scene_context.json", p["scene_context"])])
        p["skin_chunk_start"] = len(p["hashes"])
        p["phase"] = "stream_skin"
        p["read_token"] = secrets.token_hex(24)
        _append(engine, path, p, [("skin_builder.md", engine._read(engine.instructions, "skin_builder.md"))])
        atomic(path / "system/meta.json", dump(meta))
        return _manifest(engine, p, meta)


def audit_packet(engine, path, meta, context, signature, request_id, rules_sha, audit_ids):
    views = memory_views.load(engine, path)
    files = context["files"]
    docs = [("rules.md", context["rules"]["content"])]
    if engine.external_canon_enabled:
        docs.append(("canon_changes.json", engine.external_canon_changes(path)))
    for name in ("novel.md", "timeline.md", "state.md", "relationships.md", "open_threads.md", "hooks.md"):
        if engine.external_canon_enabled and name == "novel.md":
            continue
        text = files[name]
        docs.append((name, memory_views.project(text, views.get(name)) if name == "timeline.md" else text))
    for name, text in files.items():
        if name in {n for n, _ in docs} or (engine.external_canon_enabled and name in ("novel.md", "original.txt")):
            continue
        docs.append((name, memory_views.project(text, views.get(name)) if name.startswith("knowledge/") else text))
    docs += [(f"history/{row['turn']}.json", dump(row)) for row in context["recent_scenes"]]
    docs.append(("audit.json", dump({k: v for k, v in context.items() if k not in
                                    {"rules", "files", "recent_scenes"}})))
    p = {"id": secrets.token_hex(16), "version": meta["version"], "kind": "audit",
         "request_id": request_id, "reader_text": context["reader_text"],
         "participants": context["participants"], "source_signature": signature,
         "instructions_mode": LEGACY_MODE, "file_stream": True, "phase": "stream_audit",
         "rules_sha256": rules_sha, "skin_sha256": None, "skin_chunk_start": None,
         "scene_review_enabled": False, "new_characters": {}, "story_plan": None,
         "audit_story_ids": audit_ids, "external_canon": engine.external_canon_enabled, "hashes": [], "received": [], "offsets": [],
         "documents": [], "read_token": secrets.token_hex(24)}
    _append(engine, path, p, docs, reset=True)
    atomic(path / "system/meta.json", dump({**meta, "packet": p}))
    return _manifest(engine, p, meta)
