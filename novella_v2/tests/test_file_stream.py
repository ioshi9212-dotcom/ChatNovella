"""Regression tests for the experimental file stream, isolated from production."""
import unittest

from novella_v2 import file_stream
from novella_v2.engine import EngineError, CHUNK_SIZE, digest
from novella_v2.tests import test_engine


class FileStreamTest(unittest.TestCase):
    def setUp(self):
        self.fixture = test_engine.TestEngine()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.engine = self.fixture.engine
        self.engine.scene_review_enabled = False
        self.engine.file_stream_enabled = True
        self.sid = self.fixture.sid
        self.req = "req-1"
        self.text = "Привет"

    def start(self):
        return file_stream.start(self.engine, self.sid, self.text, self.req)

    def read(self, packet):
        result = []
        for index in packet["unread_chunk_indices"]:
            row = self.engine.read_chunk(self.sid, packet["packet_id"], index)
            self.assertLessEqual(len(row["content"]), CHUNK_SIZE)
            self.assertNotIn("sha256", row)
            self.assertEqual(row["file"], packet["documents"][index]["file"])
            result.append(row)
        return result

    def select(self, p, ids):
        return file_stream.participants(self.engine, self.sid, p["packet_id"], self.req, ids)

    def seal(self, p):
        return file_stream.seal(self.engine, self.sid, p["packet_id"], self.req)

    def turn(self, p, token=None):
        turn = self.fixture.turn(packet={**p, "chunk_hashes": []})
        turn.pop("chunk_hashes")
        turn["scene_segments"] = [{"start": "", "participants": turn["participants"], "pov_access": True}]
        if token is not None:
            turn["read_token"] = token
        return turn

    def test_full_order_resume_incremental_selection_and_commit(self):
        p = self.start()
        self.assertEqual(p["documents"][0]["file"], "rules.md")
        self.assertEqual(p["documents"][1]["file"], "timeline.md")
        self.assertFalse(p["ready_to_write"])
        first = self.engine.read_chunk(self.sid, p["packet_id"], 0)
        self.assertEqual(first["content"], "Технические правила")
        p = self.start()
        self.assertNotIn(0, p["unread_chunk_indices"])
        self.read(p)
        p = self.select(p, ["adrian"])
        self.assertEqual([p["documents"][i]["file"] for i in p["unread_chunk_indices"]],
                         ["characters/pov.md", "knowledge/pov.md", "context/pov.json",
                          "characters/adrian.md", "knowledge/adrian.md", "context/adrian.json"])
        self.read(p)
        q = self.select(p, ["silas"])
        self.assertEqual(q["packet_id"], p["packet_id"])
        self.assertEqual([q["documents"][i]["file"] for i in q["unread_chunk_indices"]],
                         ["characters/silas.md", "knowledge/silas.md", "context/silas.json"])
        self.read(q)
        q = self.seal(q)
        self.assertEqual(q["documents"][-1]["file"], "skin_builder.md")
        self.assertFalse(q["ready_to_write"])
        last = self.read(q)[-1]
        self.assertTrue(last["ready_to_write"])
        turn = self.turn(q, last["read_token"])
        result = self.engine.commit(self.sid, turn)
        self.assertTrue(result["saved"])
        self.assertTrue(self.start()["already_committed_duplicate"])

    def test_state_patch_persists_and_rolls_back(self):
        import json
        p = self.start()
        self.read(p)
        p = self.select(p, ["adrian"])
        self.read(p)
        p = self.seal(p)
        token = self.read(p)[-1]["read_token"]
        turn = self.turn(p, token)
        turn.pop("state")
        turn["narration"] = "Адриан надел пальто."
        turn["state_patch"] = {"present": {"adrian": {"clothing": "пальто"}}}
        with self.assertRaises(EngineError):
            self.engine.commit(self.sid, turn)
        turn["physical_evidence"] = {"adrian.clothing": turn["narration"]}
        path = self.engine._dir(self.sid) / "physical_memory.json"
        before = path.read_bytes()
        result = self.engine.commit(self.sid, turn)
        self.assertEqual(json.loads(path.read_bytes())["actors"]["adrian"]["actor"]["clothing"], "пальто")
        self.engine.rollback(self.sid, result["version"], self.req, "Тест")
        self.assertEqual(path.read_bytes(), before)

    def test_large_file_stream_restarts_only_missing_chunk(self):
        from novella_v2.engine import atomic
        path = self.engine._dir(self.sid)
        text = "Факт о мире и дате. 🐈\n" * 31000
        atomic(path / "timeline.md", text)
        p = self.start()
        indexes = [n for n, d in enumerate(p["documents"]) if d["file"] == "timeline.md"]
        self.assertGreater(len(text), 600000)
        first = self.engine.read_chunk(self.sid, p["packet_id"], 0)
        received = []
        for index in indexes[:5]:
            received.append(self.engine.read_chunk(self.sid, p["packet_id"], index)["content"])
        resumed = self.start()
        self.assertEqual(resumed["packet_id"], p["packet_id"])
        self.assertEqual(resumed["next_chunk_index"], indexes[5])
        for row in self.read(resumed):
            if row["file"] == "timeline.md":
                received.append(row["content"])
        self.assertEqual("".join(received), text)
        p = self.select(resumed, ["adrian"])
        self.read(p)
        p = self.seal(p)
        token = self.read(p)[-1]["read_token"]
        turn = self.turn(p, token)
        self.assertTrue(self.engine.commit(self.sid, turn)["saved"])
        self.assertTrue(self.engine.commit(self.sid, turn)["saved"])

    def test_bloom_false_positive_is_not_duplicate_request(self):
        import base64
        import json
        from novella_v2.engine import atomic, dump, REQUEST_FILTER_BYTES
        path = self.engine._dir(self.sid) / "system/meta.json"
        meta = json.loads(path.read_text())
        meta["request_filter"] = base64.b64encode(bytes([255]) * REQUEST_FILTER_BYTES).decode("ascii")
        atomic(path, dump(meta))
        self.assertFalse(self.start().get("already_committed_duplicate", False))

    def test_timeline_compaction_preserves_dates_participants_and_events(self):
        from novella_v2.memory_views import compact_exact
        old = "Ход 2 · 2026-01-01\nУчастники: adrian, pov\nСостоялась встреча.\n\nХод 3 · 2026-01-02\nУчастники: silas\nСайлас нашёл ключ."
        new = compact_exact("timeline.md", old, {})
        self.assertLess(len(new), len(old))
        for literal in ("Ход 2", "2026-01-01", "adrian, pov", "Состоялась встреча.",
                        "Ход 3", "2026-01-02", "silas", "Сайлас нашёл ключ."):
            self.assertIn(literal, new)

    def test_600_consecutive_stream_turns_with_audits(self):
        for n in range(1, 601):
            self.req = "req-" + str(n)
            self.text = "Ответ номер " + str(n)
            p = self.start()
            self.read(p)
            p = self.select(p, ["adrian"])
            self.read(p)
            p = self.seal(p)
            last = self.read(p)[-1]
            scene = "Адриан сообщил факт номер " + str(n) + "."
            turn = self.fixture.turn(n, self.text, scene, packet={**p, "chunk_hashes": []})
            turn.pop("chunk_hashes")
            turn["read_token"] = last["read_token"]
            turn["scene_segments"] = [{"start": "", "participants": ["adrian"], "pov_access": True}]
            if n % 10 == 0:
                turn["knowledge"] = [{"owner": "adrian", "fact": "Сообщил факт " + str(n), "source": scene}]
            saved = self.engine.commit(self.sid, turn)
            self.assertEqual(saved["turn"], n)
            if n % 15 == 0:
                audit = self.engine.prepare(self.sid, "", [], "audit", "audit-" + str(n))
                self.assertIn("knowledge/silas.md", [doc["file"] for doc in audit["documents"]])
                last = self.read(audit)[-1]
                domains = ["continuity", "state", "knowledge", "timeline", "relationships"]
                if n % 60 == 0:
                    domains.append("long_term")
                self.assertTrue(self.engine.audit(
                    self.sid, audit["version"], audit["packet_id"], None,
                    {key: "Проверено" for key in domains}, read_token=last["read_token"])["audited"])
        self.assertEqual(self.engine.status(self.sid)["turn"], 600)
        self.assertEqual(len(self.engine.history(self.sid)), 600)
        first = self.engine.history_page(self.sid, query="факт номер", limit=20)
        self.assertEqual(len(first["matches"]), 20)
        self.assertIsNotNone(first["next_end"])
        second = self.engine.history_page(self.sid, end=first["next_end"], query="факт номер", limit=20)
        self.assertEqual(len(second["matches"]), 20)
        self.assertFalse({row["turn"] for row in first["matches"]} &
                         {row["turn"] for row in second["matches"]})

    def test_gate_rejects_missing_reads_and_skin(self):
        p = self.start()
        with self.assertRaises(EngineError):
            self.select(p, ["adrian"])
        self.read(p)
        p = self.select(p, ["adrian"])
        with self.assertRaises(EngineError):
            self.seal(p)
        last = self.read(p)[-1]
        with self.assertRaises(EngineError):
            self.engine.commit(self.sid, self.turn(p, last.get("read_token")))

    def test_new_scene_selection_is_not_previous_cast(self):
        p = self.start()
        self.read(p)
        p = self.select(p, ["silas"])
        self.assertEqual(p["participants"], ["silas"])
        self.assertNotIn("characters/adrian.md", [d["file"] for d in p["documents"]])
        self.read(p)
        p = self.seal(p)
        self.read(p)
        with self.assertRaises(EngineError):
            self.engine.commit(self.sid, self.turn(p, self.start().get("read_token")))

    def test_reopen_skin_only_and_reject_old_receipt(self):
        p = self.start()
        self.read(p)
        p = self.select(p, ["adrian"])
        self.read(p)
        sealed = self.seal(p)
        token = self.read(sealed)[-1]["read_token"]
        reopened = self.select(sealed, ["silas"])
        self.assertEqual([reopened["documents"][i]["file"] for i in reopened["unread_chunk_indices"]],
                         ["characters/silas.md", "knowledge/silas.md", "context/silas.json"])
        self.read(reopened)
        sealed = self.seal(reopened)
        new_token = self.read(sealed)[-1]["read_token"]
        self.assertNotEqual(token, new_token)
        with self.assertRaises(EngineError):
            self.engine.commit(self.sid, self.turn(sealed, token))
        self.assertTrue(self.engine.commit(self.sid, self.turn(sealed, new_token))["saved"])

    def test_legacy_gameplay_blocked(self):
        with self.assertRaisesRegex(EngineError, "start_v2_file_turn"):
            self.engine.prepare(self.sid, self.text, ["adrian"], "turn", self.req)

    def test_closed_episode_is_not_pov_knowledge(self):
        p = self.start()
        self.read(p)
        p = self.select(p, ["adrian", "silas"])
        self.read(p)
        p = self.seal(p)
        token = self.read(p)[-1]["read_token"]
        turn = self.turn(p, token)
        turn["participants"] = ["adrian", "silas"]
        turn["narration"] = "Адриан дома.\nЗа кадром: Сайлас спрятал ключ."
        turn["scene_segments"] = [
            {"start": "", "participants": ["adrian"], "pov_access": True},
            {"start": "За кадром:", "participants": ["silas"], "pov_access": False}]
        turn["scene_access"] = [{"character": "silas", "channel": "physical", "source": "Сайлас спрятал ключ."}]
        turn["events"] = [{"text": "Сайлас спрятал ключ.", "participants": ["silas"], "source": "Сайлас спрятал ключ."}]
        turn["knowledge"] = [{"owner": "pov", "fact": "Сайлас спрятал ключ.", "source": "Сайлас спрятал ключ."}]
        with self.assertRaisesRegex(EngineError, "accessible"):
            self.engine.commit(self.sid, turn)
        turn["knowledge"][0]["owner"] = "silas"
        self.assertTrue(self.engine.commit(self.sid, turn)["saved"])
        page = self.engine.history_page(self.sid, query="спрятал")
        self.assertEqual(page["matches"][0]["turn"], 1)
        self.assertIn("спрятал ключ", self.engine.history_page(self.sid, 1, 1, mode="full")["content"])

    def test_audit_all_cast_and_compaction_preserves_raw(self):
        self.engine.file_stream_enabled = False
        for n in range(1, 16):
            text = "Запись " + str(n)
            narration = "Адриан сообщает: ключ лежит на полке. " + str(n)
            p, _ = self.fixture.packet(text)
            fact = "Ключ лежит на полке, сообщение " + str(n)
            turn = self.fixture.turn(n, text, narration, knowledge=[
                {"owner": "adrian", "fact": fact, "source": "ключ лежит на полке"}], packet=p)
            self.engine.commit(self.sid, turn)
        self.engine.file_stream_enabled = True
        p = self.engine.prepare(self.sid, "", [], "audit", "audit-15")
        self.assertIn("knowledge/silas.md", [d["file"] for d in p["documents"]])
        last = self.read(p)[-1]
        self.assertTrue(last["ready_to_audit"])
        folder = self.engine._dir(self.sid)
        raw = self.engine._read(folder, "knowledge/adrian.md")
        old = raw[raw.index("Ход 1 "):].rstrip("\n")
        patch = {"file": "knowledge/adrian.md", "before_sha256": digest(raw),
                 "old": old, "new": "",
                 "reason": "Объединены повторные сообщения об одном месте ключа.",
                 "kind": "compact", "source_turn": 1, "evidence": "ключ лежит на полке"}
        report = {key: "Проверено" for key in
                  ("continuity", "state", "knowledge", "timeline", "relationships")}
        result = self.engine.audit(self.sid, p["version"], p["packet_id"], None,
                                   report, read_token=last["read_token"], memory_compactions=[patch])
        self.assertTrue(result["audited"])
        self.assertEqual(self.engine._read(folder, "knowledge/adrian.md"), raw)
        from novella_v2 import memory_views
        view = memory_views.read(self.engine, folder, patch["file"], memory_views.load(self.engine, folder))
        self.assertLess(len(view), len(raw))
        for n in range(1, 16):
            self.assertIn("Ключ лежит на полке, сообщение " + str(n), view)
        self.assertEqual(len(self.engine.history(self.sid)), 15)
