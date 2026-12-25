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
