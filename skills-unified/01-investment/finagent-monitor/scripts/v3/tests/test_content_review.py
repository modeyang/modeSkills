from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finagent_monitor_v3.analysis.content import fallback_content
from finagent_monitor_v3.analysis.content_review import review_content
from finagent_monitor_v3.analysis.llm_client import LLMConfig
from finagent_monitor_v3.output.reports import render_intraday


class ContentReviewTest(unittest.TestCase):
    def database(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript("""
            CREATE TABLE raw_events(id INTEGER PRIMARY KEY,source TEXT,source_post_id TEXT,created_at TEXT,raw_json TEXT);
            CREATE TABLE normalized_posts(raw_event_id INTEGER PRIMARY KEY,canonical_text TEXT);
            CREATE TABLE content_enrichments(raw_event_id INTEGER PRIMARY KEY,video_meta_json TEXT,link_meta_json TEXT);
        """)
        conn.execute("INSERT INTO raw_events VALUES(1,'x-list','100',?,'{}')", (datetime.now(timezone.utc).isoformat(),))
        conn.execute("INSERT INTO normalized_posts VALUES(1,'认为PCB产业订单可能增长，需要核验需求')")
        conn.commit()
        return closing(conn)

    def test_dry_run_never_creates_table_and_apply_is_idempotent_offline(self):
        with self.database() as conn:
            cfg = LLMConfig(api_key=None)
            self.assertEqual(review_content(conn, config=cfg, apply=False)["reviewed"], 1)
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='content_assessments'").fetchone())
            self.assertEqual(review_content(conn, config=cfg)["reviewed"], 1)
            self.assertEqual(review_content(conn, config=cfg)["cached"], 1)
            self.assertEqual(conn.execute("SELECT count(*) FROM content_assessments").fetchone()[0], 1)

    def test_cache_refreshes_when_recovered_body_changes(self):
        with self.database() as conn:
            review_content(conn, config=LLMConfig(api_key=None))
            conn.execute("INSERT INTO content_enrichments VALUES(1,?,NULL)", (json.dumps([{"_longform": {"status": "ok", "body": "产业研究完整正文补充，订单与新增产能的关系发生变化，需要重新审核。"}}]),))
            self.assertEqual(review_content(conn, config=LLMConfig(api_key=None))["reviewed"], 1)

    def test_invalid_budget_does_not_review(self):
        with self.database() as conn:
            with self.assertRaises(ValueError):
                review_content(conn, limit=0)

    def test_report_uses_same_cached_summary_and_links_without_claiming_verification(self):
        content = {**fallback_content("原文", source_url="https://example.com/research"),
                   "summary": "作者认为订单增长可能改善供需，仍须核验", "summary_kind": "synthesized",
                   "purpose": "research", "entities": ["甲公司"], "gate": "accepted"}
        with tempfile.TemporaryDirectory() as td:
            path = render_intraday(Path(td), [{"text": "原文", "content_assessment": content,
                "score": 90, "created_at": "2026-10-25T08:00:00Z", "author_username": "author"}], min_score=60)
            output = path.read_text()
        self.assertIn(content["summary"], output)
        self.assertIn("https://example.com/research", output)
        self.assertIn("未核验", output)
        self.assertIn("研究日期：未识别", output)
        self.assertIn("不等于完整入库", output)


if __name__ == "__main__":
    unittest.main()
