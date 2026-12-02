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
            self.assertEqual(digest(row["content"]), row["sha256"])
            self.assertEqual(row["file"], packet["documents"][index]["file"])
            result.append(row)
        return result

    def select(self, p, ids):
        return file_stream.participants(self.engine, self.sid, p["packet_id"], self.req, ids)

    def seal(self, p):
        return file_stream.seal(self.engine, self.sid, p["packet_id"], self.req)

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
                         ["characters/pov.md", "knowledge/pov.md",
                          "characters/adrian.md", "knowledge/adrian.md"])
        self.read(p)
        q = self.select(p, ["silas"])
        self.assertEqual(q["packet_id"], p["packet_id"])
        self.assertEqual([q["documents"][i]["file"] for i in q["unread_chunk_indices"]],
                         ["characters/silas.md", "knowledge/silas.md"])
        self.read(q)
        q = self.seal(q)
        self.assertEqual(q["documents"][-1]["file"], "skin_builder.md")
        self.assertFalse(q["ready_to_write"])
        last = self.read(q)[-1]
        self.assertTrue(last["ready_to_write"])
        turn = self.fixture.turn(packet=q)
        result = self.engine.commit(self.sid, turn)
        self.assertTrue(result["saved"])
        self.assertTrue(self.start()["already_committed_duplicate"])

    def test_gate_rejects_missing_reads_and_skin(self):
        p = self.start()
        with self.assertRaises(EngineError):
            self.select(p, ["adrian"])
        self.read(p)
        p = self.select(p, ["adrian"])
        with self.assertRaises(EngineError):
            self.seal(p)
        self.read(p)
        with self.assertRaises(EngineError):
            self.engine.commit(self.sid, self.fixture.turn(packet=p))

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
            self.engine.commit(self.sid, self.fixture.turn(packet=p))
