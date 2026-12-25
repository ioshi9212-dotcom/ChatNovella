import unittest
from novella_v2 import continuity
from novella_v2.engine import empty_state, empty_actor, need, witness_source, EngineError

class ContinuityTests(unittest.TestCase):
    def test_clothing_requires_evidence(self):
        before = empty_state()
        before["pov"]["clothing"] = "dress"
        after = empty_state()
        after["pov"]["clothing"] = "shorts"
        with self.assertRaises(EngineError):
            continuity.advance(continuity.seed(before), before, after, {}, "Nothing happened.", [], witness_source, need)
        memory = continuity.advance(continuity.seed(before), before, after, {"pov.clothing": "Changed into shorts."}, "Changed into shorts.", [], witness_source, need)
        self.assertEqual(memory["actors"]["pov"]["actor"]["clothing"], "shorts")

    def test_departed_actor_retained(self):
        before = empty_state()
        before["present"]["adrian"] = empty_actor()
        before["present"]["adrian"]["clothing"] = "coat"
        after = empty_state()
        memory = continuity.advance(continuity.seed(before), before, after, {"adrian.exit": "Adrian left."}, "Adrian left.", [], witness_source, need)
        self.assertEqual(memory["actors"]["adrian"]["actor"]["clothing"], "coat")

    def test_patch_inherits_clothing_and_inventory(self):
        before = empty_state()
        before["pov"]["clothing"] = "dress"
        before["pov"]["items"] = ["keys"]
        after = continuity.apply_patch(before, continuity.seed(before), {"pov": {"position": "door"}}, empty_actor, need)
        self.assertEqual(after["pov"]["clothing"], "dress")
        self.assertEqual(after["pov"]["items"], ["keys"])
        self.assertEqual(after["turn"], 1)

    def test_location_requires_read_and_object_evidence(self):
        state = empty_state()
        state["location"] = "Kitchen"
        state["objects"] = ["table"]
        memory = continuity.seed(state)
        continuity.update_location(memory, state, {"id": "kitchen", "description": "A white table.", "source": "A white table."}, set(), set(), "A white table.", [], witness_source, need)
        state["objects"] = ["chair"]
        with self.assertRaises(EngineError):
            continuity.update_location(memory, state, {"id": "kitchen"}, set(), {"kitchen"}, "Nothing changed.", [], witness_source, need)
        with self.assertRaises(EngineError):
            continuity.update_location(memory, state, {"id": "kitchen", "objects_source": "Moved the table."}, set(), set(), "Moved the table.", [], witness_source, need)
