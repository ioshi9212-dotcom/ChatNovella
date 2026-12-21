"""V3 regression tests. All storage is isolated in a temporary directory."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from novella_v2 import file_stream
from novella_v2.engine import Engine, EngineError, empty_actor


class V3Test(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine = Engine(Path(tmp.name) / "data", scene_review_enabled=False,
                             file_stream_enabled=True)
        self.original = "Акира: вес 44 кг. Белые волосы.\r\nДантэ: любит музыку.\r\nЭдвин: наблюдательный.\r\nХана: скрытная.\r\n"
        self.names = {"pov": "Акира", "dante": "Дантэ", "edwin": "Эдвин", "hana": "Хана"}
        s = self.engine.create(self.original, [], self.names)
        self.sid = s["session_id"]
        self.path = self.engine.root / self.sid
        self.engine.approve(self.sid, s["version"], s["canon_hash"], "Утверждаю")
        self.engine.set_opening(self.sid, self.engine.status(self.sid)["version"], self.state(0))

    def state(self, turn):
        return {"turn": turn, "datetime": "1206-08-31T03:31:00",
                "location": "Дом", "pov": empty_actor(),
                "present": {"dante": empty_actor(), "edwin": empty_actor()},
                "remote": {}, "objects": [], "unfinished": []}

    def read(self, p):
        return [self.engine.read_chunk(self.sid, p["packet_id"], i)
                for i in p["unread_chunk_indices"]]

    def packet(self, request="r1", ids=None):
        ids = ["dante", "edwin"] if ids is None else ids
        p = file_stream.start(self.engine, self.sid, "Разговор", request)
        world = self.read(p)
        p = file_stream.participants(self.engine, self.sid, p["packet_id"], request, ids)
        personal = self.read(p)
        p = file_stream.seal(self.engine, self.sid, p["packet_id"], request)
        tail = self.read(p)
        return p, tail[-1]["read_token"], world, personal, tail

    def turn(self, p, token, request="r1", number=1, offscreen=False):
        dialogue = "Акира сказала Дантэ при Эдвине: теперь я вешу 50 кг."
        narration = dialogue
        used = ["dante", "edwin"]
        segments = [{"start": "", "participants": list(used), "pov_access": True}]
        events = [{"text": "Акира сообщила о своём новом весе в присутствии двух знакомых.",
                   "participants": ["pov", "dante", "edwin"], "source": dialogue}]
        knowledge = [{"owner": n, "fact": "Акира сказала, что весит 50 кг.", "source": dialogue}
                     for n in used]
        access = []
        if offscreen:
            secret = "В другом доме Хана спрятала письмо в ящик."
            narration += "\n" + secret
            used.append("hana")
            segments.append({"start": secret, "participants": ["hana"], "pov_access": False})
            events.append({"text": "Хана спрятала письмо.", "participants": ["hana"], "source": secret})
            access.append({"character": "hana", "channel": "physical", "source": secret})
        return {"request_id": request, "expected_version": p["version"], "packet_id": p["packet_id"],
                "read_token": token, "reader_text": "Разговор", "narration": narration,
                "participants": used, "state": self.state(number), "knowledge": knowledge,
                "events": events, "relations": [], "scene_segments": segments, "scene_access": access,
                "canon_updates": [{"old": "Акира: вес 44 кг.", "new": "Акира: вес 50 кг.",
                                   "reason": "Вес установлен в сцене.", "evidence": dialogue}]}

    def test_exact_canon_order_and_selective_knowledge(self):
        self.assertTrue(self.sid.startswith("NV3_"))
        self.assertEqual((self.path / "original.txt").read_bytes(), self.original.encode())
        self.assertEqual((self.path / "novel.md").read_bytes(), self.original.encode())
        self.assertFalse((self.path / "characters").exists())
        p, token, world, personal, tail = self.packet()
        files = [r["file"] for r in world]
        self.assertEqual(files[:7], ["rules.md", "novel.md", "timeline.md", "state.md",
                                     "relationships.md", "open_threads.md", "hooks.md"])
        self.assertEqual(files[-1], "knowledge/pov.md")
        self.assertNotIn("original.txt", files)
        self.assertNotIn("director.json", files)
        self.assertEqual("".join(r["content"] for r in world if r["file"] == "novel.md"), self.original)
        self.assertEqual([r["file"] for r in personal], ["knowledge/dante.md", "knowledge/edwin.md"])
        self.assertTrue(all(r["file"] == "skin_builder.md" for r in tail))
        self.assertTrue(tail[-1]["ready_to_write"])

    def test_witnesses_offscreen_timeline_patch_and_rollback(self):
        p, token, *_ = self.packet(ids=["dante", "edwin", "hana"])
        data = self.turn(p, token, offscreen=True)
        result = self.engine.commit(self.sid, data)
        self.assertTrue(result["saved"])
        self.assertEqual(self.engine.commit(self.sid, data), result)
        self.assertEqual((self.path / "original.txt").read_bytes(), self.original.encode())
        self.assertEqual((self.path / "novel.md").read_bytes(),
                         self.original.replace("44 кг", "50 кг").encode())
        timeline = (self.path / "timeline.md").read_text()
        self.assertIn("Хана спрятала письмо.", timeline)
        self.assertNotIn("теперь я вешу", timeline)
        for owner in ("dante", "edwin"):
            self.assertIn("Акира сказала, что весит 50 кг.", (self.path / ("knowledge/" + owner + ".md")).read_text())
        self.assertNotIn("спрятала", (self.path / "knowledge/pov.md").read_text())
        self.assertNotIn("50 кг", (self.path / "knowledge/hana.md").read_text())
        self.assertIn(data["narration"], json.loads((self.path / "history.jsonl").read_text().splitlines()[0])["narration"])
        self.engine.rollback(self.sid, result["version"], "r1", "Проверка отката")
        self.assertEqual((self.path / "novel.md").read_bytes(), self.original.encode())
        self.assertNotIn("Хана спрятала", (self.path / "timeline.md").read_text())

    def test_missing_summary_or_unwitnessed_knowledge_rejected(self):
        p, token, *_ = self.packet(ids=["dante", "edwin", "hana"])
        data = self.turn(p, token, offscreen=True)
        data["events"] = data["events"][:1]
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "EVENT_SEGMENT_MISSING")
        data = self.turn(p, token, offscreen=True)
        data["knowledge"].append({"owner": "pov", "fact": "Хана спрятала письмо.",
                                   "source": "В другом доме Хана спрятала письмо в ящик."})
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "KNOWLEDGE_SOURCE")
        data = self.turn(p, token, offscreen=True)
        data["canon_updates"][0]["evidence"] = "Этой цитаты нет в сцене."
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "CANON_PATCH")
        self.assertEqual(self.engine.status(self.sid)["turn"], 0)

    def test_timeline_required_on_quiet_turn(self):
        p, token, *_ = self.packet()
        data = self.turn(p, token)
        data["events"] = []
        with self.assertRaises(EngineError) as err:
            self.engine.commit(self.sid, data)
        self.assertEqual(err.exception.code, "EVENT_REQUIRED")

    def test_indirect_awareness_is_directed_and_not_acquaintance(self):
        from novella_v2 import relations
        cast = {"dante", "edwin", "hana"}
        initial = {"npc_to_pov": {}, "npc_to_npc": {}}
        change = {"source": "dante", "target": "hana", "status": "aware",
                  "reason": "POV showed Hana's photo to Dante."}
        current = relations.update(initial, [change], cast, {"dante"},
                                   "POV showed Hana's photo to Dante.")
        self.assertEqual(current["familiarity"], {"dante": {"hana": "aware"}})
        for bad in ({**change, "status": "acquainted"},
                    {**change, "source": "hana", "target": "dante"},
                    {**change, "target": "unknown"}):
            with self.assertRaises(relations.RelationProblem):
                relations.update(initial, [bad], cast, {"dante"})
        acquainted = {"familiarity": {"dante": {"hana": "acquainted"}},
                       "npc_to_pov": {}, "npc_to_npc": {}}
        with self.assertRaises(relations.RelationProblem):
            relations.update(acquainted, [change], cast, {"dante"})
        feeling = {"source": "dante", "target": "hana", "metric": None,
                   "value": "Доверие", "reason": "Знакомство"}
        with self.assertRaises(relations.RelationProblem):
            relations.update(acquainted, [feeling], cast, {"dante"})

    def test_sixty_turns_with_four_audits(self):
        checkpoint_15 = None
        for n in range(1, 61):
            req = "long-" + str(n)
            p, token, world, *_ = self.packet(request=req)
            scene = "Дантэ и Эдвин услышали, что найден предмет номер " + str(n) + "."
            data = self.turn(p, token, request=req, number=n)
            data["narration"] = scene
            data["canon_updates"] = []
            data["knowledge"] = [
                {"owner": owner, "fact": "Найден предмет номер " + str(n), "source": scene}
                for owner in ("dante", "edwin")]
            data["events"] = [{"text": "Стало известно о находке " + str(n) + ".",
                               "participants": ["pov", "dante", "edwin"], "source": scene}]
            if n == 1:
                photo = " Акира показала Дантэ и Эдвину фотографию Ханы и назвала её имя."
                data["narration"] += photo
                data["events"].append({"text": "Акира показала фотографию Ханы.",
                    "participants": ["pov", "dante", "edwin"], "source": photo.strip()})
                data["relations"] = [{"source": owner, "target": "hana", "status": "aware",
                                      "reason": "Акира показала фотографию и назвала Хану."}
                                     for owner in ("dante", "edwin")]
                data["knowledge"].extend({"owner": owner, "fact": "Знает имя Ханы и видел её фото.",
                                          "source": photo.strip()}
                                         for owner in ("dante", "edwin"))
            saved = self.engine.commit(self.sid, data)
            self.assertEqual(saved["turn"], n)
            if n == 1:
                rel = json.loads((self.path / "relationships.md").read_text())
                self.assertEqual(rel["familiarity"]["dante"]["hana"], "aware")
                self.assertNotIn("hana", rel["familiarity"])
            self.assertEqual(len([r for r in world if r["file"].startswith("history/")]), min(n-1, 3))
            if n % 15 == 0:
                audit = self.engine.prepare(self.sid, "", [], "audit", "audit-" + str(n))
                self.assertIn("knowledge/hana.md", [d["file"] for d in audit["documents"]])
                self.assertFalse(any(d["file"].startswith("characters/") for d in audit["documents"]))
                last = self.read(audit)[-1]
                domains = ["continuity", "state", "knowledge", "timeline", "relationships"]
                if n == 60:
                    domains.append("long_term")
                self.assertTrue(self.engine.audit(self.sid, audit["version"], audit["packet_id"], None,
                    {key: "Проверено" for key in domains}, read_token=last["read_token"])["audited"])
                if n == 15:
                    checkpoint_15 = {name: (self.path / name).read_bytes()
                                     for name in self.engine._checkpoint_names(self.path)}
        self.assertEqual(self.engine.status(self.sid)["turn"], 60)
        timeline = (self.path / "timeline.md").read_text()
        self.assertEqual(timeline.count("Участники:"), 61)
        self.assertEqual((self.path / "novel.md").read_bytes(), self.original.encode())
        # Roll back across three completed audits, beyond the receipt cache.
        old = self.engine.status(self.sid)
        ref = self.engine._active(self.path)[15]["pre_checkpoint"]
        cp = self.path / "system/checkpoints" / (ref + ".z")
        content = cp.read_bytes()
        cp.write_bytes(b"broken")
        with self.assertRaises(EngineError) as err:
            self.engine.rollback(self.sid, old["version"], "rollback-to:15", "Reader request")
        self.assertEqual(err.exception.code, "ROLLBACK_CHECKPOINT")
        self.assertEqual(self.engine.status(self.sid), old)
        self.assertEqual((self.path / "timeline.md").read_text().count("Участники:"), 61)
        cp.write_bytes(content)
        result = self.engine.rollback(self.sid, old["version"], "rollback-to:15", "Reader request")
        self.assertEqual(result["turn"], 15)
        self.assertEqual(result["cancelled_turns"], 45)
        self.assertEqual(result["audit_due"], 0)
        self.assertGreater(result["version"], old["version"])
        self.assertEqual({name: (self.path / name).read_bytes()
                          for name in self.engine._checkpoint_names(self.path)}, checkpoint_15)
        self.assertEqual([r["turn"] for r in self.engine._active(self.path)], list(range(1, 16)))
        archive = [json.loads(line) for line in (self.path / "history.jsonl").read_text().splitlines()]
        self.assertEqual(len([r for r in archive if r["kind"] == "turn"]), 60)
        self.assertEqual(len([r for r in archive if r["kind"] == "rollback"]), 45)
        # The next saved turn is 16, with a fresh request id.
        p, token, *_ = self.packet(request="new-16")
        data = self.turn(p, token, request="new-16", number=16)
        data["canon_updates"] = []
        data["knowledge"] = []
        self.assertEqual(self.engine.commit(self.sid, data)["turn"], 16)
        # Repeated rollback remains possible after replacing the cancelled branch.
        version = self.engine.status(self.sid)["version"]
        self.assertEqual(self.engine.rollback(self.sid, version, "rollback-to:14", "Reader request")["turn"], 14)

    def test_new_character_is_registered_only_on_commit_and_rollback(self):
        req = "new-npc"
        intro = "В комнату вошла новая знакомая по имени Лекси."
        p = file_stream.start(self.engine, self.sid, "Разговор", req)
        self.read(p)
        p = file_stream.participants(self.engine, self.sid, p["packet_id"], req,
            ["dante", "edwin", "lexi"],
            [{"name": "lexi", "display": "Лекси", "established_text": intro}])
        self.assertFalse((self.path / "knowledge/lexi.md").exists())
        self.read(p)
        p = file_stream.seal(self.engine, self.sid, p["packet_id"], req)
        token = self.read(p)[-1]["read_token"]
        data = self.turn(p, token, request=req)
        data["narration"] = intro
        data["participants"].append("lexi")
        data["state"]["present"]["lexi"] = empty_actor()
        data["scene_segments"][0]["participants"].append("lexi")
        data["events"] = [{"text": "Появилась Лекси.", "participants": ["pov", "dante", "edwin", "lexi"], "source": intro}]
        data["knowledge"] = []
        data["canon_updates"] = []
        saved = self.engine.commit(self.sid, data)
        self.assertIn("Лекси", (self.path / "novel.md").read_text())
        self.assertTrue((self.path / "knowledge/lexi.md").exists())
        self.assertFalse((self.path / "characters").exists())
        self.engine.rollback(self.sid, saved["version"], "rollback-to:0", "Проверка отката")
        self.assertFalse((self.path / "knowledge/lexi.md").exists())
        self.assertEqual((self.path / "novel.md").read_bytes(), self.original.encode())

if __name__ == "__main__":
    unittest.main()
