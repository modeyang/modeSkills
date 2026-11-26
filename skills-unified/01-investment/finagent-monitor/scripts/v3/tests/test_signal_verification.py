from __future__ import annotations

import json
import sqlite3
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.analysis.verification import (  # noqa: E402
    ensure_evidence_schema,
    import_bookmarks,
    import_reports,
    verify_recent_signals,
)


class SignalVerificationTest(unittest.TestCase):
    def setUp(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE raw_events (
                id INTEGER PRIMARY KEY, source TEXT, source_post_id TEXT,
                author_username TEXT, created_at TEXT, raw_json TEXT
            );
            CREATE TABLE fact_signals (
                id INTEGER PRIMARY KEY, raw_event_id INTEGER, generated_at TEXT
            );
            CREATE TABLE content_assessments (
                raw_event_id INTEGER PRIMARY KEY, assessment_json TEXT, updated_at TEXT
            );
            CREATE TABLE signal_entities (
                raw_event_id INTEGER, entity_type TEXT, entity_value TEXT, canonical_key TEXT
            );
        """)
        ensure_evidence_schema(self.conn)
        self._add_signal()

    def tearDown(self) -> None:
        self.conn.close()

    def _add_signal(self) -> None:
        self.conn.execute(
            "INSERT INTO raw_events VALUES (1,'x-search','original-1','signal-author',?,'{}')",
            ("2026-11-10T00:00:00+00:00",),
        )
        self.conn.execute("INSERT INTO fact_signals VALUES (1,1,'2026-11-10T00:00:00+00:00')")
        assessment = {
            "gate": "accepted",
            "purpose": "research",
            "verification_status": "unverified",
            "summary": "订单与产能进展",
            "entities": ["远辰科技"],
            "claims": [{
                "claim": "远辰科技获得服务器订单并扩充产能",
                "quote": "远辰科技获得服务器订单，正在扩充产能。",
            }],
        }
        self.conn.execute(
            "INSERT INTO content_assessments VALUES (1,?,?)",
            (json.dumps(assessment, ensure_ascii=False), "2026-11-10T00:00:00+00:00"),
        )
        self.conn.execute(
            "INSERT INTO signal_entities VALUES (1,'ticker','远辰科技','远辰科技')"
        )
        self.conn.commit()

    def _report(self, report_id: str = "report-1", published_at: str = "2026-11-12T00:00:00Z") -> dict:
        return {
            "id": report_id,
            "canonical_code": "SSE:600001",
            "security_name": "远辰科技",
            "source_label": "示例证券研究所",
            "title": "远辰科技订单与产能进展",
            "published_at": published_at,
            "doc_kind": "research_report",
            "full_text_available": True,
            "content_truncated": False,
            "full_text": "远辰科技新增服务器订单，产能扩建后将提升交付。",
        }

    def _bookmark(self, post_id: str, author: str) -> dict:
        return {
            "id": post_id,
            "author": author,
            "text": "远辰科技新增服务器订单，产能扩建后将提升交付。",
            "created_at": "Thu Nov 12 00:00:00 +0000 2026",
            "url": f"https://x.com/{author}/status/{post_id}",
            "links": [],
        }

    def test_reports_writeback_is_idempotent_and_preserves_assessment(self) -> None:
        rows = [self._report()]
        self.assertEqual(import_reports(self.conn, rows), 1)
        self.assertEqual(import_reports(self.conn, rows), 1)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM signal_evidence").fetchone()[0], 1)

        result = verify_recent_signals(
            self.conn, limit=10, now=datetime(2026, 11, 20, tzinfo=UTC), writeback=True
        )
        self.assertEqual(result["distribution"]["verified_secondary"], 1)
        self.assertEqual(result["top_eligible"], 1)
        stored = json.loads(self.conn.execute(
            "SELECT assessment_json FROM content_assessments WHERE raw_event_id=1"
        ).fetchone()[0])
        self.assertEqual(stored["gate"], "accepted")
        self.assertEqual(stored["claims"][0]["quote"], "远辰科技获得服务器订单，正在扩充产能。")
        self.assertEqual(stored["verification_status"], "verified_secondary")
        self.assertEqual(len(stored["verification_evidence_refs"]), 1)
        self.assertEqual(stored["verification_evidence_refs"][0]["source_id"], "report-1")

    def test_two_independent_bookmark_authors_are_only_corroborated(self) -> None:
        bookmarks = [self._bookmark("post-2", "analyst-a"), self._bookmark("post-3", "analyst-b")]
        self.assertEqual(import_bookmarks(self.conn, bookmarks), 2)
        result = verify_recent_signals(
            self.conn, limit=10, now=datetime(2026, 11, 20, tzinfo=UTC), writeback=True
        )
        self.assertEqual(result["distribution"]["corroborated"], 1)
        self.assertEqual(result["top_eligible"], 0)
        stored = json.loads(self.conn.execute(
            "SELECT assessment_json FROM content_assessments WHERE raw_event_id=1"
        ).fetchone()[0])
        self.assertEqual(stored["verification_status"], "corroborated")
        self.assertEqual(len(stored["verification_evidence_refs"]), 2)

    def test_expired_evidence_rolls_status_back_to_unverified(self) -> None:
        import_reports(self.conn, [self._report()])
        verify_recent_signals(
            self.conn, limit=10, now=datetime(2026, 11, 20, tzinfo=UTC), writeback=True
        )
        result = verify_recent_signals(
            self.conn, limit=10, now=datetime(2027, 2, 11, tzinfo=UTC), writeback=True
        )
        self.assertEqual(result["distribution"]["unverified"], 1)
        self.assertEqual(result["top_eligible"], 0)
        stored = json.loads(self.conn.execute(
            "SELECT assessment_json FROM content_assessments WHERE raw_event_id=1"
        ).fetchone()[0])
        self.assertEqual(stored["verification_status"], "unverified")
        self.assertEqual(stored["verification_evidence_refs"], [])
        self.assertEqual(stored["gate"], "accepted")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM signal_evidence").fetchone()[0], 1)

    def test_report_without_full_text_or_institution_is_not_secondary(self) -> None:
        report = self._report()
        report["source_label"] = ""
        report["full_text_available"] = False
        self.assertEqual(import_reports(self.conn, [report]), 0)
        result = verify_recent_signals(
            self.conn, limit=10, now=datetime(2026, 11, 20, tzinfo=UTC), writeback=True
        )
        self.assertEqual(result["distribution"]["unverified"], 1)
        self.assertEqual(result["top_eligible"], 0)

    def test_official_link_in_bookmark_yields_verified_primary(self) -> None:
        bookmark = self._bookmark("post-4", "analyst-c")
        bookmark["links"] = ["https://www.cninfo.com.cn/new/disclosure/detail?stockCode=600001"]
        self.assertEqual(import_bookmarks(self.conn, [bookmark]), 1)
        result = verify_recent_signals(
            self.conn, limit=10, now=datetime(2026, 11, 20, tzinfo=UTC), writeback=True
        )
        self.assertEqual(result["distribution"]["verified_primary"], 1)
        self.assertEqual(result["top_eligible"], 1)
        stored = json.loads(self.conn.execute(
            "SELECT assessment_json FROM content_assessments WHERE raw_event_id=1"
        ).fetchone()[0])
        self.assertEqual(stored["verification_status"], "verified_primary")
        self.assertEqual(stored["evidence_type"], "primary")
        self.assertTrue(stored["verification_evidence_refs"][0]["source_url"].startswith("https://www.cninfo.com.cn/"))


if __name__ == "__main__":
    unittest.main()
