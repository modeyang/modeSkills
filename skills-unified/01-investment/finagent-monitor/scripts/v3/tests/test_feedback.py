from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.feedback.service import add_feedback, build_feedback_weights, init_feedback_table


class FeedbackRegressionTest(unittest.TestCase):
    def test_unscored_raw_feedback_has_no_fake_signal_and_calibrates_author(self) -> None:
        with TemporaryDirectory() as td:
            db = Path(td) / "feedback.db"
            conn = sqlite3.connect(db)
            try:
                conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY,author_username TEXT)")
                conn.execute("CREATE TABLE fact_signals(id INTEGER PRIMARY KEY,raw_event_id INTEGER,categories_json TEXT,tags_json TEXT,evidence_json TEXT)")
                conn.execute("INSERT INTO raw_events VALUES(1,'author')")
                conn.commit()
            finally:
                conn.close()
            add_feedback(db, signal_id=None, raw_event_id=1, label="useful")
            add_feedback(db, signal_id=None, raw_event_id=1, label="useful")
            conn = sqlite3.connect(db)
            try:
                self.assertEqual(conn.execute("SELECT count(*) FROM feedback").fetchone()[0], 0)
                self.assertEqual(conn.execute("SELECT count(*) FROM raw_feedback").fetchone()[0], 2)
            finally:
                conn.close()
            weights = build_feedback_weights(db)
            self.assertGreater(weights["author_adjustments"]["author"], 1)

    def test_build_feedback_weights_contains_author_theme_tag(self) -> None:
        with TemporaryDirectory() as td:
            db = Path(td) / "feedback.db"
            conn = sqlite3.connect(db)
            try:
                init_feedback_table(conn)
                conn.execute("CREATE TABLE raw_events(id INTEGER PRIMARY KEY, author_username TEXT)")
                conn.execute(
                    """
                    CREATE TABLE fact_signals(
                        id INTEGER PRIMARY KEY,
                        raw_event_id INTEGER,
                        categories_json TEXT,
                        tags_json TEXT,
                        evidence_json TEXT
                    )
                    """
                )
                conn.execute("INSERT INTO raw_events(id, author_username) VALUES(1, 'alpha')")
                evidence = json.dumps({"portfolio": {"matched_themes": ["新能源"]}})
                conn.execute(
                    "INSERT INTO fact_signals(id, raw_event_id, categories_json, tags_json, evidence_json) VALUES(?,?,?,?,?)",
                    (1, 1, json.dumps(["sectors"]), json.dumps(["买入"]), evidence),
                )
                conn.commit()
            finally:
                conn.close()

            add_feedback(db, signal_id=1, label="useful")
            add_feedback(db, signal_id=1, label="useful")
            add_feedback(db, signal_id=1, label="neutral")

            weights = build_feedback_weights(db, days=30)
            self.assertIn("author_adjustments", weights)
            self.assertIn("theme_adjustments", weights)
            self.assertIn("tag_adjustments", weights)
            self.assertIn("alpha", weights["author_adjustments"])
            self.assertIn("sectors", weights["theme_adjustments"])
            self.assertIn("买入", weights["tag_adjustments"])


if __name__ == "__main__":
    unittest.main()
