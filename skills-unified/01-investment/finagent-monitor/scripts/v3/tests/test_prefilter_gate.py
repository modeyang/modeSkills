import importlib.util
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "ops" / "prefilter_gate.py"
SPEC = importlib.util.spec_from_file_location("prefilter_gate_under_test", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
prefilter = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prefilter)


class PrefilterGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Path(self.temp.name) / "queue.sqlite"
        with sqlite3.connect(self.db) as conn:
            conn.executescript("""
                CREATE TABLE finagent_research_queue(raw_event_id INTEGER PRIMARY KEY, signal_id INTEGER,
                    status TEXT NOT NULL, last_error TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE raw_events(id INTEGER PRIMARY KEY, source TEXT, source_post_id TEXT,
                    created_at TEXT, raw_json TEXT);
                CREATE TABLE normalized_posts(raw_event_id INTEGER, canonical_text TEXT);
                INSERT INTO finagent_research_queue VALUES(1,11,'pending',NULL,CURRENT_TIMESTAMP);
                INSERT INTO finagent_research_queue VALUES(2,12,'pending',NULL,CURRENT_TIMESTAMP);
                INSERT INTO finagent_research_queue VALUES(3,13,'pending',NULL,CURRENT_TIMESTAMP);
                INSERT INTO raw_events VALUES(1,'bird','p1','2026-11-28','{"text":"market analysis"}');
                INSERT INTO raw_events VALUES(2,'bird','p2','2026-11-28','{"text":"market opinion"}');
                INSERT INTO raw_events VALUES(3,'bird','p3','2026-11-28','{"text":"irrelevant post"}');
            """)
            now_iso = datetime.now(timezone.utc).isoformat()
            conn.execute("UPDATE raw_events SET created_at=?", (now_iso,))

    def tearDown(self):
        self.temp.cleanup()

    def test_research_low_confidence_and_archive_rules_and_idempotency(self):
        decisions = iter([("research", .9), ("commentary", .49), ("noise", .8)])
        with patch.object(prefilter, "classify", side_effect=lambda *_: (*next(decisions), "jev")) as classify:
            first = prefilter.run(self.db, days=2, limit=20, apply=True)
            self.assertEqual(3, first["processed"])
            self.assertEqual({"research": 1, "commentary": 1, "noise": 1}, first["verdict_distribution"])
            self.assertEqual(1, first["confidence_distribution"]["<0.5"])
            with sqlite3.connect(self.db) as conn:
                statuses = dict(conn.execute("SELECT raw_event_id,status FROM finagent_research_queue"))
                results = dict(conn.execute("SELECT raw_event_id,verdict FROM prefilter_results"))
                reason = conn.execute("SELECT last_error FROM finagent_research_queue WHERE raw_event_id=3").fetchone()[0]
            self.assertEqual({1: "pending", 2: "pending", 3: "rejected"}, statuses)
            self.assertEqual({1: "research", 2: "commentary", 3: "noise"}, results)
            self.assertIn("prefilter archive", reason)
            second = prefilter.run(self.db, days=2, limit=20, apply=True)
            self.assertEqual(0, second["candidates"])
            self.assertEqual(3, classify.call_count)

    def test_errors_retry_and_do_not_change_queue_state(self):
        with patch.object(prefilter, "classify", side_effect=ValueError("temporarily unavailable")):
            result = prefilter.run(self.db, days=2, limit=1, apply=True)
        self.assertEqual(1, result["errors"])
        with sqlite3.connect(self.db) as conn:
            self.assertEqual("pending", conn.execute("SELECT status FROM finagent_research_queue WHERE raw_event_id=1").fetchone()[0])
            self.assertEqual("prefilter_error", conn.execute("SELECT verdict FROM prefilter_results WHERE raw_event_id=1").fetchone()[0])
        with patch.object(prefilter, "classify", return_value=("research", .8, "jev")) as classify:
            retried = prefilter.run(self.db, days=2, limit=1, apply=True)
        self.assertEqual(1, retried["processed"])
        classify.assert_called_once()

    def test_dry_run_does_not_write_schema_or_data(self):
        before = self.db.read_bytes()
        with patch.object(prefilter, "classify") as classify:
            result = prefilter.run(self.db, days=2, limit=20, apply=False)
        classify.assert_not_called()
        self.assertEqual(3, result["candidates"])
        self.assertEqual(before, self.db.read_bytes())

    def test_confidence_threshold_cannot_be_lowered(self):
        with self.assertRaisesRegex(ValueError, "cannot be below 0.5"):
            prefilter.run(self.db, min_confidence=.49)

    def test_zero_confidence_is_valid_and_undecided(self):
        self.assertEqual(("noise", 0.0), prefilter._validated("noise", 0))

    def test_flash_threshold_is_stricter_than_jev(self):
        self.assertEqual(0.7, prefilter.FLASH_MIN_CONFIDENCE)

    def test_classify_falls_back_to_flash_when_jev_fails(self):
        with patch.object(prefilter, "classify_jev", side_effect=ValueError("402")), \
             patch.object(prefilter, "classify_flash", return_value=("commentary", .75)):
            self.assertEqual(("commentary", .75, "flash"), prefilter.classify("x"))
        with patch.object(prefilter, "classify_jev", return_value=("research", .9)):
            self.assertEqual(("research", .9, "jev"), prefilter.classify("x"))


if __name__ == "__main__":
    unittest.main()
