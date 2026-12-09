"""Dynamic V3 protocol: source retrieval, collection and witness routing."""
import unittest
from novella_v2 import dynamic_context, file_stream
from novella_v2.engine import EngineError
from novella_v2.tests.test_v3_live_canon import V3Test


class DynamicTest(V3Test):
    def setUp(self):
        super().setUp()
        self.engine.dynamic_context_enabled = True

    def context(self, ids):
        def row(owner):
            excerpt = {"pov": "Белые волосы.", "dante": "любит музыку.",
                       "edwin": "наблюдательный.", "hana": "скрытная."}.get(owner)
            return {"appearance": [excerpt] if owner == "pov" else [],
                    "character": [excerpt] if owner != "pov" and excerpt else [],
                    "profile_note": "Только установленные данные", "knows": [],
                    "does_not_know": [], "beliefs": [], "sources": ["novel.md"]}
        return {"continuity": "Разговор", "characters": {x: row(x) for x in ["pov", *ids]},
                "relationships": "Из источника", "history": "Нет новых данных",
                "world_activity": "Текущая сцена", "arcs_hooks": "Нет",
                "hidden_lore": "Нет", "source_index": ["novel.md", "state.md"]}

    def start_collection(self, request="dynamic"):
        p = file_stream.start(self.engine, self.sid, "Разговор", request)
        world = self.read(p)
        p = file_stream.participants(self.engine, self.sid, p["packet_id"], request, ["dante", "edwin"])
        self.read(p)
        return p, world

    def finish_collection(self, p, request="dynamic"):
        p = dynamic_context.submit(self.engine, self.sid, p["packet_id"], request,
                                   self.context(["dante", "edwin"]))
        p = file_stream.seal(self.engine, self.sid, p["packet_id"], request)
        tail = self.read(p)
        return p, tail

    def test_dynamic_order_and_required_context(self):
        p, world = self.start_collection()
        self.assertEqual([x["file"] for x in world][:3],
                         ["rules.md", "state.md", "skin_builder_initial.md"])
        with self.assertRaises(EngineError) as err:
            file_stream.seal(self.engine, self.sid, p["packet_id"], "dynamic")
        self.assertEqual(err.exception.code, "SCENE_CONTEXT_REQUIRED")
        p, tail = self.finish_collection(p)
        self.assertEqual([x["file"] for x in tail],
                         ["state_final.md", "scene_context.json", "skin_builder.md"])
        self.assertTrue(tail[-1]["ready_to_write"])
        src = dynamic_context.source(self.engine, self.sid, p["packet_id"], "dynamic", "knowledge", "hana")
        self.assertEqual(src["file"], "knowledge/hana.md")
        novel = dynamic_context.source(self.engine, self.sid, p["packet_id"], "dynamic", "novel")
        self.assertEqual(novel["content"], self.original)
        ctx = self.context(["dante", "edwin"])
        ctx["continuity"] = "Уточнённая ситуация"
        p = dynamic_context.submit(self.engine, self.sid, p["packet_id"], "dynamic", ctx)
        self.assertFalse(p["ready_to_write"])
        p = file_stream.seal(self.engine, self.sid, p["packet_id"], "dynamic")
        self.assertNotEqual(tail[-1]["read_token"], self.read(p)[-1]["read_token"])

    def test_memory_routing(self):
        p, _ = self.start_collection()
        p, tail = self.finish_collection(p)
        data = self.turn(p, tail[-1]["read_token"], request="dynamic")
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "KNOWLEDGE_REVIEW")
        quote = data["narration"]
        rec = {x["owner"]: {"facts": [x["fact"]], "channel": "heard",
                            "reason": "Присутствовал при сообщении"} for x in data["knowledge"]}
        data["knowledge_review"] = [{"segment": 0, "note": "Новое сообщение о весе",
            "items": [{"source": quote, "recipients": rec, "excluded": {"pov": "Свой вес уже знает"}}]}]
        data["knowledge_review"][0]["items"][0]["recipients"]["hana"] = {
            "facts": ["Акира весит 50 кг."], "channel": "heard", "reason": "Не присутствовала"}
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "KNOWLEDGE_REVIEW_WITNESSES")
        del data["knowledge_review"][0]["items"][0]["recipients"]["hana"]
        data["knowledge"].pop()
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "KNOWLEDGE_REVIEW_MISMATCH")
        data["knowledge"].append({"owner": "edwin", "fact": rec["edwin"]["facts"][0], "source": quote})
        self.assertTrue(self.engine.commit(self.sid, data)["saved"])


# Do not inherit the legacy protocol tests under the dynamic flag.
for name in V3Test.__dict__:
    if name.startswith("test_"):
        setattr(DynamicTest, name, None)

del V3Test
