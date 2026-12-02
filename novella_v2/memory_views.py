"""Audited working-memory projections; original records are never overwritten."""
import json
import re

from .engine import digest, need, archived_witness, knowledge_marker

NAME = "system/memory_views.json"


def load(engine, path):
    return json.loads(engine._read(path, NAME)) if (path / NAME).exists() else {}


def project(raw, entry):
    if not entry:
        return raw
    n = entry["raw_chars"]
    need(n <= len(raw) and digest(raw[:n]) == entry["raw_sha256"],
         "MEMORY_VIEW_STALE", "Immutable memory prefix changed")
    return entry["text"] + raw[n:]


def read(engine, path, name, views):
    return project(engine._read(path, name), views.get(name))


def compact_exact(name, old, rows):
    """Pack generated dated entries without changing facts or dates.
    Literal evidence remains in the immutable source records/scene archive.
    Unknown or previously edited formats are not guessed at.
    """
    blocks = re.split(r"\n\s*\n(?=Ход \d+ · )", old.rstrip("\n"))
    out = []
    for block in blocks:
        lines = block.splitlines()
        need(bool(lines and re.fullmatch(r"Ход \d+ · .+", lines[0])),
             "MEMORY_PATCH", "Compaction accepts only original dated blocks")
        if name.startswith("knowledge/"):
            need(len(lines) == 2 and lines[1].startswith("- ") and
                 " [источник: " in lines[1] and lines[1].endswith("]"),
                 "MEMORY_PATCH", "Unknown knowledge format; preserve it")
            turn = int(lines[0].split(" ", 2)[1])
            owner = name[10:-3]
            matches = [entry["fact"] for entry in rows.get(turn, {}).get("knowledge", [])
                       if entry["owner"] == owner and knowledge_marker(entry["fact"], entry["source"]) == lines[1]]
            need(len(matches) == 1, "MEMORY_EVIDENCE", "Exact archived fact required for compaction")
            out.append(lines[0] + " | " + matches[0].strip())
        else:
            need(len(lines) == 3 and lines[1].startswith("Участники: "),
                 "MEMORY_PATCH", "Unknown timeline format; preserve it")
            out.append(lines[0] + " [" + lines[1][len("Участники: "):] + "] " + lines[2])
    return "\n\n".join(out)


def revise(engine, path, views, patches, archived, cast):
    """Exact block edits with evidence; old content retained in raw records and audit.
    Semantic fidelity remains the writer's responsibility.
    """
    need(isinstance(patches, list) and len(patches) <= 128,
         "MEMORY_PATCHES", "At most 128 explicit memory edits per audit")
    rows = {row["turn"]: row for row in archived}
    changes, trail, baselines = {}, [], {}
    for patch in patches:
        keys = {"file", "before_sha256", "old", "new", "reason", "kind", "source_turn", "evidence"}
        need(isinstance(patch, dict) and set(patch) == keys, "MEMORY_PATCH", "Invalid patch fields")
        name = patch["file"]
        need(isinstance(name, str) and (name == "timeline.md" or
             name in {"knowledge/" + c + ".md" for c in cast | {"pov"}}),
             "MEMORY_PATCH", "Only timeline and personal memory")
        raw = engine._read(path, name)
        current = changes[name] if name in changes else project(raw, views.get(name))
        if name not in baselines:
            baselines[name] = digest(current)
        need(baselines[name] == patch["before_sha256"], "AUDIT_STALE", "Working memory version changed")
        old, new, reason, kind, evidence = (patch[k] for k in ("old", "new", "reason", "kind", "evidence"))
        need(all(isinstance(x, str) for x in (old, new, reason, kind, evidence)) and
             1 <= len(old) <= 36000 and len(new) <= 36000 and
             8 <= len(reason.strip()) <= 1000 and 8 <= len(evidence) <= 400 and
             kind in {"compact", "correct", "retract"},
             "MEMORY_PATCH", "Invalid edit size, reason or type")
        need(old.startswith(("Ход ", "Ходы ")), "MEMORY_PATCH", "Select complete dated blocks")
        needle = "\n" + old.rstrip("\n") + "\n"
        need(current.count(needle) == 1, "MEMORY_PATCH", "Old block must occur exactly once")
        tail = current[current.index(needle) + len(needle):].lstrip("\n")
        need(not tail or tail.startswith(("Ход ", "Ходы ")),
             "MEMORY_PATCH", "Edit must end at a dated block boundary")
        turn = patch["source_turn"]
        need(type(turn) is int and turn in rows and evidence in rows[turn]["narration"],
             "MEMORY_EVIDENCE", "Exact evidence from an active archived scene required")
        if name.startswith("knowledge/") and kind != "retract":
            need(archived_witness(rows[turn], name[10:-3], evidence), "MEMORY_EVIDENCE",
                 "Replacement personal knowledge needs an accessible source")
        if kind == "compact":
            need(not new.strip(), "MEMORY_PATCH", "Leave new empty; server preserves exact facts")
            new = compact_exact(name, old, rows)
            replacement = "\n" + new + "\n"
            need(len(replacement) < len(needle), "MEMORY_PATCH", "Compaction must reduce length")
        elif kind == "retract":
            need(not new.strip() and len(re.findall(r"(?m)^Ход(?:ы)? ", old)) == 1,
                 "MEMORY_PATCH", "Retract one evidenced erroneous block only")
            need(old.startswith("Ход " + str(turn) + " · "),
                 "MEMORY_EVIDENCE", "Retraction must cite the affected turn")
            replacement = "\n"
        else:
            need(new.startswith(("Ход ", "Ходы ")) and
                 len(re.findall(r"(?m)^Ход(?:ы)? ", old)) == 1,
                 "MEMORY_PATCH", "Correct one dated block at a time")
            replacement = "\n" + new.rstrip("\n") + "\n"
        updated = current.replace(needle, replacement, 1)
        changes[name] = updated
        views[name] = {"raw_chars": len(raw), "raw_sha256": digest(raw), "text": updated}
        trail.append({"file": name, "kind": kind, "before": old, "after": new,
                      "reason": reason, "source_turn": turn, "evidence": evidence})
    return views, trail
