import sqlite3
import tempfile
import unittest
from pathlib import Path
import sys

TEST_DIR = Path(__file__).resolve().parent
V3_DIR = TEST_DIR.parent
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.feedback.service import add_feedback, build_feedback_weights
from finagent_monitor_v3.storage.schema import SCHEMA_SQL
from finagent_monitor_v3.utils.time import utc_now_iso


class TestFeedbackWeights(unittest.TestCase):
    def test_build_feedback_weights_contains_author_and_theme(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.db"
            conn = sqlite3.connect(str(db_path))
            conn.executescript(SCHEMA_SQL)
            now = utc_now_iso()
            conn.execute(
                """
                INSERT INTO raw_events(source, source_post_id, source_cursor, author_id, author_username, author_name, created_at, fetched_at, raw_json)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                ("bird", "p1", None, "a1", "alice", "Alice", now, now, "{}"),
            )
            raw_id = conn.execute("SELECT id FROM raw_events LIMIT 1").fetchone()[0]
            conn.execute(
                """
                INSERT INTO fact_signals(raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at)
                VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (raw_id, "e1", "alpha_candidate", "bullish", 80.0, 0.8, '["sectors"]', '["买入"]', "{}", now),
            )
            signal_id = conn.execute("SELECT id FROM fact_signals LIMIT 1").fetchone()[0]
            conn.commit()
            conn.close()

            add_feedback(db_path, signal_id=signal_id, label="useful")
            add_feedback(db_path, signal_id=signal_id, label="useful")
            add_feedback(db_path, signal_id=signal_id, label="useful")
            add_feedback(db_path, signal_id=signal_id, label="neutral")

            weights = build_feedback_weights(db_path, days=30)
            self.assertGreaterEqual(float(weights.get("global_multiplier", 1.0)), 1.0)
            self.assertIn("alice", weights.get("author_adjustments", {}))
            self.assertIn("sectors", weights.get("theme_adjustments", {}))


if __name__ == "__main__":
    unittest.main()
