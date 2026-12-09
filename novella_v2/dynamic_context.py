"""Structured V3 collection and explicit memory routing; not a semantic oracle."""
from __future__ import annotations

from collections import Counter
import json

from . import file_stream, memory_views
from .engine import CHUNK_SIZE, atomic, chunks, digest, dump, need

SECTIONS = {"continuity", "characters", "relationships", "history",
            "world_activity", "arcs_hooks", "hidden_lore", "source_index"}
DOSSIER = {"appearance", "character", "profile_note", "knows",
           "does_not_know", "beliefs", "sources"}
SOURCE_FILES = {
    "novel": "novel.md", "state": "state.md", "timeline": "timeline.md",
    "relationships": "relationships.md", "arcs": "open_threads.md",
    "hooks": "hooks.md", "original": "original.txt", "rules": "rules.md",
    "skin_builder": "skin_builder.md", "scene_context": "scene_context.json",
}
CHANNELS = {"heard", "saw", "read", "experienced", "inferred", "reported"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _texts(value):
    return isinstance(value, list) and all(_text(x) for x in value)


def validate_context(context, cast, novel, proposals):
    need(isinstance(context, dict) and set(context) == SECTIONS,
         "SCENE_CONTEXT_SECTIONS", "Supply all eight structured context sections")
    for key in SECTIONS - {"characters", "source_index"}:
        need(_text(context[key]), "SCENE_CONTEXT_SECTIONS",
             f"{key}: supply grounded material or explicitly state no relevant data")
    need(_texts(context["source_index"]) and bool(context["source_index"]),
         "SCENE_CONTEXT_SOURCES", "Provide a source index")
    people = context["characters"]
    need(isinstance(people, dict) and set(people) == cast | {"pov"},
         "SCENE_CONTEXT_ACTORS", "Include POV and every loaded NPC exactly once")
    for owner, row in people.items():
        need(isinstance(row, dict) and set(row) == DOSSIER and _text(row["profile_note"]),
             "SCENE_CONTEXT_DOSSIER", f"{owner}: supply all seven dossier fields")
        for key in DOSSIER - {"profile_note"}:
            need(_texts(row[key]), "SCENE_CONTEXT_DOSSIER", f"{owner}.{key}: use a list of strings")
        source = proposals[owner]["established_text"] if owner in proposals else novel
        for key in ("appearance", "character"):
            need(all(excerpt in source for excerpt in row[key]), "SCENE_CONTEXT_EVIDENCE",
                 f"{owner}.{key}: use verbatim excerpts of the current questionnaire")
        need(bool(row["sources"]), "SCENE_CONTEXT_SOURCES", f"{owner}: cite source files or turn IDs")
    text = json.dumps(context, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    need(0 < len(text) <= CHUNK_SIZE, "SCENE_CONTEXT_SIZE",
         "Structured context is at most 36000 Unicode characters; load extra originals on demand")
    return text


def submit(engine, sid, packet_id, request_id, context):
    with engine._locked(sid) as (path, meta):
        p = file_stream._check(engine, path, meta, packet_id, request_id)
        need(p.get("dynamic_context"), "CONTEXT_MODE_DISABLED", "Dynamic context is disabled")
        need(p["phase"] in ("stream_characters", "stream_skin"), "STREAM_PHASE",
             "Load and read NPC knowledge first (an empty selection is allowed)")
        state = json.loads(engine._read(path, "state.md"))
        selected = set(p["participants"])
        need(set(state["present"]) | set(state["remote"]) <= selected,
             "SCENE_CONTEXT_ACTORS", "Load all present and remote NPCs before collection")
        text = validate_context(context, selected, engine._read(path, "novel.md"), p["new_characters"])
        if p.get("scene_context_sha256") == digest(text):
            return file_stream._manifest(engine, p, meta, True)
        need(len(p["received"]) == len(p["hashes"]), "PACKET_INCOMPLETE",
             "Finish reading the current packet before replacing the context")
        if p["phase"] == "stream_skin":
            boundary = p["artistic_start"]
            for key in ("documents", "hashes", "offsets"):
                p[key] = p[key][:boundary]
            p["received"] = [i for i in p["received"] if i < boundary]
            p["sha256"] = digest(dump(p["hashes"]))
            p["skin_chunk_start"] = None
            p.pop("read_token", None)
            p["phase"] = "stream_characters"
        p["scene_context"] = text
        p["scene_context_sha256"] = digest(text)
        p["scene_context_chars"] = len(text)
        atomic(path / "system/meta.json", dump(meta))
        return file_stream._manifest(engine, p, meta)


def source(engine, sid, packet_id, request_id, kind, character_id=None, chunk_index=0, raw=False):
    with engine._locked(sid) as (path, meta):
        p = file_stream._check(engine, path, meta, packet_id, request_id)
        need(type(raw) is bool, "SOURCE_RAW", "raw must be boolean")
        if kind == "knowledge":
            need(isinstance(character_id, str) and
                 character_id in engine._cast(path) | {"pov"} | set(p["new_characters"]),
                 "UNKNOWN_CHARACTER", "Use an existing or staged character ID")
            name = "knowledge/" + character_id + ".md"
            if character_id in p["new_characters"]:
                text = "# Новые знания: " + character_id + "\n"
            else:
                text = (engine._read(path, name) if raw else
                        memory_views.read(engine, path, name, memory_views.load(engine, path)))
        else:
            need(isinstance(kind, str) and kind in SOURCE_FILES and character_id is None,
                 "SOURCE_KIND", "Use an allowed source; only knowledge takes a character ID")
            name = SOURCE_FILES[kind]
            if kind == "scene_context":
                need(bool(p.get("scene_context")), "SCENE_CONTEXT_REQUIRED", "No context submitted")
                text = p["scene_context"]
            elif kind in ("rules", "skin_builder"):
                text = engine._read(engine.instructions, name)
            elif kind == "timeline" and not raw:
                text = memory_views.read(engine, path, name, memory_views.load(engine, path))
            else:
                need((path / name).is_file(), "SOURCE_MISSING", "Requested source does not exist")
                text = engine._read(path, name)
        parts = chunks(text)
        need(type(chunk_index) is int and 0 <= chunk_index < len(parts),
             "CHUNK_INDEX", "Invalid source chunk index")
        return {"source": kind, "file": name, "character_id": character_id,
                "version": p["version"], "file_sha256": digest(text), "raw": raw,
                "chunk_index": chunk_index, "chunk_count": len(parts),
                "next_chunk_index": chunk_index + 1 if chunk_index + 1 < len(parts) else None,
                "content": parts[chunk_index]}


def validate_knowledge_review(narration, segments, knowledge, review):
    """Match the model's witness-by-witness routing to exact committed records.
    Visibility, hearing and semantic implication still require author judgment.
    """
    need(isinstance(review, list) and len(review) == len(segments) and bool(segments),
         "KNOWLEDGE_REVIEW", "Review every actual episode, even when it yields no new knowledge")
    expected = Counter()
    seen_sources = set()
    for i, block in enumerate(review):
        need(isinstance(block, dict) and set(block) == {"segment", "note", "items"} and
             type(block["segment"]) is int and block["segment"] == i and
             _text(block["note"]) and isinstance(block["items"], list),
             "KNOWLEDGE_REVIEW", "Review episodes in order, explain no-new-knowledge cases")
        seg = segments[i]
        witnesses = set(seg["participants"]) | ({"pov"} if seg["pov_access"] else set())
        for item in block["items"]:
            need(isinstance(item, dict) and set(item) == {"source", "recipients", "excluded"},
                 "KNOWLEDGE_REVIEW", "Each acquisition needs evidence, recipients and exclusions")
            quote, recipients, excluded = item["source"], item["recipients"], item["excluded"]
            need(isinstance(quote, str) and 3 <= len(quote) <= 400 and
                 narration.count(quote) == 1 and quote in narration[seg["start"]:seg["end"]] and
                 quote not in seen_sources, "KNOWLEDGE_REVIEW_SOURCE",
                 "Use one unique literal quote from the correct episode; group recipients by quote")
            seen_sources.add(quote)
            need(isinstance(recipients, dict) and isinstance(excluded, dict) and
                 bool(recipients) and not (set(recipients) & set(excluded)) and
                 set(recipients) | set(excluded) == witnesses and all(_text(x) for x in excluded.values()),
                 "KNOWLEDGE_REVIEW_WITNESSES",
                 "Consider every accessible person separately; explain all non-recipients")
            for owner, row in recipients.items():
                need(isinstance(row, dict) and set(row) == {"facts", "channel", "reason"} and
                     _texts(row["facts"]) and bool(row["facts"]) and
                     isinstance(row["channel"], str) and row["channel"] in CHANNELS and _text(row["reason"]),
                     "KNOWLEDGE_REVIEW", f"{owner}: specify acquisition, evidence meaning and atomic facts")
                for fact in row["facts"]:
                    expected[(owner, fact, quote)] += 1
    actual = Counter()
    for entry in knowledge:
        need(isinstance(entry, dict) and set(entry) == {"owner", "fact", "source"} and
             all(isinstance(v, str) for v in entry.values()), "KNOWLEDGE_FIELDS", "Invalid knowledge record")
        actual[(entry["owner"], entry["fact"], entry["source"])] += 1
    need(actual == expected and all(n == 1 for n in actual.values()), "KNOWLEDGE_REVIEW_MISMATCH",
         "Saved personal knowledge must exactly match reviewed recipient facts without duplicates")
