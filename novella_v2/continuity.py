"""Persistent physical snapshots and evidence-bound updates for file-stream V2."""
from copy import deepcopy
import json

def load(path, state):
    target = path / "physical_memory.json"
    if target.exists():
        result = json.loads(target.read_text(encoding="utf-8"))
        # Current state is authoritative for actors actually in the scene, including audit repairs.
        result["actors"].update(seed(state)["actors"])
        return result
    return seed(state)

def seed(state):
    result = {"actors": {}, "locations": {}}
    for ident, actor in {"pov": state["pov"], **state["present"]}.items():
        result["actors"][ident] = {"actor": deepcopy(actor), "location": state["location"], "last_seen": state["turn"]}
    return result

def advance(memory, before, proposed, evidence, narration, segments, witness, need):
    """Unchanged fields are inherited; changed fields require exact witnessed text.
    The model cannot prove semantics merely by citing text; this is a provenance gate.
    """
    result = deepcopy(memory)
    evidence = evidence or {}
    need(isinstance(evidence, dict), "PHYSICAL_EVIDENCE", "Expected field evidence map")
    used = set()
    for ident, current in {"pov": proposed["pov"], **proposed["present"]}.items():
        old = result["actors"].get(ident)
        if old:
            for key, value in current.items():
                previous = old["actor"].get(key, "")
                if value == previous:
                    continue
                token = ident + "." + key
                quote = evidence.get(token)
                need(isinstance(quote, str) and 3 <= len(quote) <= 500 and
                     witness(narration, segments, ident, quote),
                     "PHYSICAL_EVIDENCE", "Missing witnessed change: " + token)
                used.add(token)
        result["actors"][ident] = {"actor": deepcopy(current), "location": proposed["location"], "last_seen": proposed["turn"]}
    for ident in set(before["present"]) - set(proposed["present"]):
        token = ident + ".exit"
        quote = evidence.get(token)
        need(isinstance(quote, str) and 3 <= len(quote) <= 500 and
             (witness(narration, segments, "pov", quote) or witness(narration, segments, ident, quote)),
             "PHYSICAL_EVIDENCE", "Missing departure or scene transition: " + token)
        used.add(token)
    need(set(evidence) == used, "PHYSICAL_EVIDENCE", "Remove unused change evidence")
    return result

def relation_slice(relations, ident):
    return {"rules": relations.get("rules", ""),
            "familiarity_out": relations.get("familiarity", {}).get(ident, {}),
            "familiarity_in": {k: v[ident] for k, v in relations.get("familiarity", {}).items() if ident in v},
            "npc_to_pov": relations.get("npc_to_pov", {}).get(ident, {}),
            "npc_to_npc_out": relations.get("npc_to_npc", {}).get(ident, {}),
            "npc_to_npc_in": {k: v[ident] for k, v in relations.get("npc_to_npc", {}).items() if ident in v}}

def apply_patch(before, memory, patch, empty_actor, need):
    need(isinstance(patch, dict) and set(patch) <= {
        "datetime", "location", "pov", "present", "leave", "remote", "objects", "unfinished"
    }, "STATE_PATCH", "Unknown state patch field")
    out = deepcopy(before)
    out["turn"] += 1
    for key in ("datetime", "location", "remote", "objects", "unfinished"):
        if key in patch:
            out[key] = deepcopy(patch[key])
    def merge(base, changes):
        need(isinstance(changes, dict) and set(changes) <= set(base) | {"hair"},
             "STATE_PATCH", "Unknown actor patch field")
        return {**deepcopy(base), **deepcopy(changes)}
    if "pov" in patch:
        out["pov"] = merge(out["pov"], patch["pov"])
    updates, leave = patch.get("present", {}), patch.get("leave", [])
    need(isinstance(updates, dict) and isinstance(leave, list)
         and all(isinstance(x, str) for x in leave) and len(leave) == len(set(leave))
         and set(leave) <= set(out["present"]) and not set(leave) & set(updates),
         "STATE_PATCH", "Invalid explicit departures")
    for ident in leave:
        del out["present"][ident]
    if out["location"] != before["location"] and "objects" not in patch:
        saved = [row["objects"] for row in memory.get("locations", {}).values() if row["label"] == out["location"]]
        need(len(saved) <= 1, "LOCATION_LABEL", "Ambiguous stored location label")
        out["objects"] = deepcopy(saved[0]) if saved else []
    for ident, changes in updates.items():
        previous = memory["actors"].get(ident, {}).get("actor", empty_actor())
        out["present"][ident] = merge(out["present"].get(ident, previous), changes)
    return out

def update_location(memory, state, update, canonical_ids, loaded_ids, narration, segments, witness, need):
    import re
    locations = memory.setdefault("locations", {})
    matches = {ident for ident, row in locations.items() if row["label"] == state["location"]}
    if update is None:
        need(len(matches) <= 1, "LOCATION_LABEL", "Ambiguous stored location label")
        if not matches:
            return
        update = {"id": next(iter(matches))}
    need(isinstance(update, dict) and set(update) <= {"id", "description", "source", "objects_source"}
         and isinstance(update.get("id"), str) and re.fullmatch(r"[a-z][a-z0-9_]{1,49}", update["id"]),
         "LOCATION_UPDATE", "Invalid permanent location update")
    ident = update["id"]
    old = locations.get(ident)
    known = old is not None or ident in canonical_ids
    need(not matches or matches == {ident}, "LOCATION_UPDATE", "Use existing ID for this location")
    need(not known or ident in loaded_ids, "LOCATION_UNLOADED", "Read known location before writing")
    def check_quote(key):
        quote = update.get(key)
        need(isinstance(quote, str) and 3 <= len(quote) <= 500 and
             witness(narration, segments, "pov", quote),
             "LOCATION_EVIDENCE", "Missing accessible location evidence: " + key)
    description = update.get("description")
    if known:
        need(description is None, "LOCATION_IMMUTABLE", "Do not rewrite established permanent description")
    else:
        need(isinstance(description, str) and 1 <= len(description) <= 12000,
             "LOCATION_UPDATE", "New recurring location needs an established description")
        check_quote("source")
        need(description in narration, "LOCATION_EVIDENCE", "New location description must be literal scene text")
    if old:
        need(old["label"] == state["location"], "LOCATION_LABEL", "Use stable location label")
        if old["objects"] != state["objects"]:
            check_quote("objects_source")
    locations[ident] = {"label": state["location"],
                        "description": old["description"] if old else (description or ""),
                        "objects": deepcopy(state["objects"])}

def render_header(narration, state, opening, need):
    """Render objective header fields from final state, never alter scene body."""
    import re
    from datetime import datetime
    markers = ["📖", "🗓", "📌", "🌤", "🎬", "👥", "👤", "👕", "🎒"]
    offsets = []
    cursor = 0
    for mark in markers:
        offset = narration.find(mark, cursor)
        need(0 <= offset < 3500, "HEADER_FORMAT", "Missing or misplaced header marker " + mark)
        offsets.append(offset)
        cursor = offset + len(mark)
    # Inventory is the last header line. The prose starts on a new line.
    end = narration.find("\n", offsets[-1])
    need(end >= 0, "HEADER_FORMAT", "End header with a newline before the scene")
    sections = [narration[x:y] for x, y in zip(offsets, offsets[1:] + [end])]
    def replace_field(i, text):
        raw = sections[i]
        marker = re.match(re.escape(markers[i]) + "\\ufe0f?", raw).group(0)
        suffix = re.search(r"(?:[ \t]*[·|][ \t]*|[ \t]*\r?\n[ \t]*|[ \t]+)$", raw)
        sections[i] = marker + " " + text + (suffix.group(0) if suffix else (" " if i < 8 else ""))
    if state["datetime"]:
        dt = datetime.fromisoformat(state["datetime"])
        days = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")
        day = ""
        if opening:
            start = datetime.fromisoformat(opening)
            day = "День " + str((dt.date() - start.date()).days + 1) + " · "
        else:
            existing = re.search(r"День\s+\d+", sections[1], re.IGNORECASE)
            day = existing.group(0) + " · " if existing else ""
        replace_field(1, day + days[dt.weekday()] + ", " + dt.strftime("%d.%m.%Y, %H:%M"))
    else:
        replace_field(1, "Дата и время не установлены")
    replace_field(2, state["location"])
    pov = state["pov"]
    clothes = "; ".join(x for x in (pov["clothing"], pov["footwear"]) if x) or "не установлена"
    replace_field(7, "Одежда: " + clothes + "; волосы: " + (pov.get("hair") or "не установлены"))
    replace_field(8, "Инвентарь: " + (", ".join(pov["items"]) or "нет записанных предметов"))
    return narration[:offsets[0]] + "".join(sections) + narration[end:]

def narrative_witness(narration, segments, owner, source):
    """Never accept a generated header as evidence for its own state."""
    inventory = narration.find("🎒")
    first = narration.find("📖")
    end = narration.find("\n", inventory) if 0 <= first < inventory < 3500 else -1
    body_start = end + 1 if end >= 0 else 0
    if not segments:
        return source in narration[body_start:]
    return any(source in narration[max(body_start, row["start"]):row["end"]] and
               (row["pov_access"] if owner == "pov" else owner in row["participants"])
               for row in segments)
