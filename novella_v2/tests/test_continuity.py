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

    def test_header_uses_end_state_and_preserves_body(self):
        state = empty_state()
        state["datetime"] = "2026-09-12T19:05:00"
        state["location"] = "Подъезд"
        state["pov"].update(clothing="платье", footwear="туфли", hair="распущены", items=["ключи"])
        body = "\n\nГероиня вышла."
        draft = "📖 Новелла · 🗓️ День 1 · 12.09.2026, 19:00 📌 Дом · 🌤️ Ясно 🎬 Выход 👥 Никто 👤 Рената 👕 Шорты 🎒 Телефон" + body
        text = continuity.render_header(draft, state, "2026-09-12T19:00:00", need)
        self.assertIn("19:05", text)
        self.assertIn("📌 Подъезд", text)
        self.assertIn("платье; туфли; волосы: распущены", text)
        self.assertIn("🎒 Инвентарь: ключи", text)
        self.assertNotIn("Шорты", text)
        self.assertTrue(text.endswith(body))

    def test_location_patch_restores_objects_or_clears(self):
        state = empty_state()
        state["location"] = "Hall"
        state["objects"] = ["mirror"]
        memory = continuity.seed(state)
        memory["locations"]["kitchen"] = {"label": "Kitchen", "objects": ["table"]}
        patch = continuity.apply_patch(state, memory, {"location": "Kitchen"}, empty_actor, need)
        self.assertEqual(patch["objects"], ["table"])
        patch = continuity.apply_patch(state, memory, {"location": "Street"}, empty_actor, need)
        self.assertEqual(patch["objects"], [])

    def test_header_is_not_evidence(self):
        text = "📖 Novel 👕 coat 🎒 keys\n\nShe sat down."
        seg = [{"start": 0, "end": len(text), "participants": [], "pov_access": True}]
        self.assertFalse(continuity.narrative_witness(text, seg, "pov", "coat"))
        self.assertTrue(continuity.narrative_witness(text, seg, "pov", "She sat down."))
