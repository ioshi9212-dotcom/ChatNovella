"""Persistent physical snapshots and evidence-bound updates for file-stream V2."""
from copy import deepcopy
import json

def load(path, state):
    target = path / "physical_memory.json"
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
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
                previous = old["actor"][key]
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
        need(isinstance(quote, str) and 3 <= len(quote) <= 500 and quote in narration,
             "PHYSICAL_EVIDENCE", "Missing departure or scene transition: " + token)
        used.add(token)
    need(set(evidence) == used, "PHYSICAL_EVIDENCE", "Remove unused change evidence")
    return result

def relation_slice(relations, ident):
    return {"rules": relations.get("rules", ""),
            "familiarity_out": relations.get("familiarity", {}).get(ident, {}),
            "familiarity_in": {k: v[ident] for k, v in relations.get("familiarity", {}).items() if ident in v},
            "npc_to_pov": relations.get("npc_to_pov", {}).get(ident, {}) if ident != "pov" else relations.get("npc_to_pov", {}),
            "npc_to_npc_out": relations.get("npc_to_npc", {}).get(ident, {}),
            "npc_to_npc_in": {k: v[ident] for k, v in relations.get("npc_to_npc", {}).items() if ident in v}}
