"""Isolated API for ChatNovella V3. Does not import or expose Lite sessions."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .engine import Engine, EngineError
from . import file_stream, dynamic_context
from .mcp_adapter import build_mcp

# V3 has a single ordinary-turn protocol. Never select legacy modes.
store = Engine(os.getenv("CHATNOVELLA_V3_DATA_DIR", "./.novella_v3_data"),
               scene_context_enabled=False, scene_review_enabled=False,
               file_stream_enabled=True,
               dynamic_context_enabled=os.getenv("CHATNOVELLA_V3_DYNAMIC_CONTEXT", "1") != "0")
mcp = build_mcp(lambda: store)
mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(_app):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="ChatNovella V3", version="0.1.0", lifespan=lifespan)


@app.exception_handler(EngineError)
async def engine_error(_request: Request, exc: EngineError):
    return JSONResponse({"code": exc.code, "detail": str(exc)}, status_code=exc.status)


@app.exception_handler(ValueError)
async def invalid_value(_request: Request, exc: ValueError):
    return JSONResponse({"code": "INVALID_VALUE", "detail": str(exc)}, status_code=422)


@app.exception_handler(TypeError)
async def invalid_type(_request: Request, _exc: TypeError):
    return JSONResponse({"code": "INVALID_TYPE", "detail": "Invalid field type"}, status_code=422)


@app.exception_handler(KeyError)
async def missing_key(_request: Request, _exc: KeyError):
    return JSONResponse({"code": "MISSING_FIELD", "detail": "Required field missing"}, status_code=422)


@app.get("/healthz")
def healthz():
    return {"status": "ok", "engine": "chatnovella-v3"}


@app.get("/v3/instructions")
def load_instructions(rules_only: bool = False):
    """Full Rules + Skin Builder, explicitly once per chat or when asked."""
    return store.load_instructions(rules_only)


@app.get("/v3/instructions/versions")
def instruction_versions():
    """Small optional version check, without returning instruction texts."""
    return store.instruction_versions()


@app.post("/v3/novels")
def create(body: dict):
    return store.create(
        original=body["original"], blocks=[],
        names=body["names"], genre_answers=None,
        relationships=body.get("relationships"),
        initial_threads=body.get("initial_threads"),
        initial_hooks=body.get("initial_hooks"))


@app.get("/v3/novels/{sid}")
def status(sid: str):
    return store.status(sid)


@app.post("/v3/novels/{sid}/approve")
def approve(sid: str, body: dict):
    return store.approve(sid, body["expected_version"], body["canon_hash"],
                         body["confirmation"])


@app.post("/v3/novels/{sid}/opening")
def opening(sid: str, body: dict):
    return store.set_opening(sid, body["expected_version"], body["state"],
                             body.get("relationships"))


@app.post("/v3/novels/{sid}/characters")
def add_character(sid: str, body: dict):
    return store.add_character(sid, body["expected_version"], body["name"],
                               body["display"], body["established_text"])


@app.post("/v3/novels/{sid}/hooks/backfill")
def hooks_backfill(sid: str, body: dict):
    return store.backfill_hooks(
        sid, body["expected_version"], body["additions"], body.get("arc_repairs"))


@app.post("/v3/novels/{sid}/file-turn/start")
def start_file_turn(sid: str, body: dict):
    return file_stream.start(store, sid, body["reader_text"], body["request_id"])


@app.post("/v3/novels/{sid}/file-turn/participants")
def select_file_participants(sid: str, body: dict):
    return file_stream.participants(store, sid, body["packet_id"], body["request_id"],
                                    body["participants"], body.get("new_characters"))


@app.post("/v3/novels/{sid}/file-turn/context")
def submit_dynamic_context(sid: str, body: dict):
    return dynamic_context.submit(store, sid, body["packet_id"], body["request_id"],
                                  body["scene_context"])


@app.post("/v3/novels/{sid}/file-turn/source")
def load_dynamic_source(sid: str, body: dict):
    return dynamic_context.source(store, sid, body["packet_id"], body["request_id"],
                                  body["source"], body.get("character_id"),
                                  body.get("chunk_index", 0), body.get("raw", False))


@app.post("/v3/novels/{sid}/file-turn/seal")
def seal_file_turn(sid: str, body: dict):
    return file_stream.seal(store, sid, body["packet_id"], body["request_id"])


@app.post("/v3/novels/{sid}/prepare")
def prepare(sid: str, body: dict):
    return store.prepare(sid, reader_text=body.get("reader_text", ""),
                         participants=body.get("participants", []),
                         kind=body.get("kind", "turn"),
                         request_id=body.get("request_id"), story_plan=body.get("story_plan"),
                         new_characters=body.get("new_characters"))


@app.get("/v3/novels/{sid}/chunks/{packet_id}/{index}")
def read_chunk(sid: str, packet_id: str, index: int):
    return store.read_chunk(sid, packet_id, index)


@app.post("/v3/novels/{sid}/turns")
def commit(sid: str, body: dict):
    return store.commit(sid, body)


@app.post("/v3/novels/{sid}/rollback")
def rollback(sid: str, body: dict):
    return store.rollback(sid, body["expected_version"], body["request_id"],
                          body["reason"])


@app.post("/v3/novels/{sid}/audit")
def audit(sid: str, body: dict):
    return store.audit(sid, body["expected_version"], body["packet_id"],
                       body.get("chunk_hashes"), body["report"],
                       body.get("corrections"), body.get("read_token"), body.get("memory_compactions"))


@app.get("/v3/novels/{sid}/history")
def history(sid: str, start: int = 1, end: int | None = None, query: str = "",
            limit: int = 30, mode: str = "index", offset: int = 0):
    if store.file_stream_enabled:
        return store.history_page(sid, start, end, query, limit, mode, offset)
    return {"scenes": store.history(sid, start=start, end=end, query=query)}


# Register REST routes before mounting the V3 MCP adapter.
app.mount("/", mcp_app)
