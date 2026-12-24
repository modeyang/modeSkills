"""Offline unit tests for finagent_overnight_export.py."""
from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import finagent_overnight_export as foe  # noqa: E402


def _create_base_schema(conn: sqlite3.Connection, *, with_assessments: bool = True) -> None:
    conn.executescript(
        """
        CREATE TABLE raw_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            source_post_id TEXT NOT NULL,
            author_username TEXT,
            author_name TEXT,
            created_at TEXT,
            fetched_at TEXT NOT NULL,
            raw_json TEXT NOT NULL
        );

        CREATE TABLE normalized_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_event_id INTEGER NOT NULL UNIQUE,
            canonical_text TEXT,
            links_json TEXT
        );

        CREATE TABLE fact_signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_event_id INTEGER NOT NULL,
            event_key TEXT NOT NULL,
            signal_type TEXT NOT NULL,
            sentiment TEXT NOT NULL,
            score REAL NOT NULL,
            confidence REAL NOT NULL,
            categories_json TEXT,
            tags_json TEXT,
            evidence_json TEXT,
            generated_at TEXT NOT NULL
        );
        """
    )
    if with_assessments:
        conn.execute(
            """
            CREATE TABLE content_assessments (
                raw_event_id INTEGER PRIMARY KEY,
                input_hash TEXT NOT NULL,
                assessment_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
    conn.commit()


class FinagentOvernightExportTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_privacy_red_light_never_leaks_evidence_portfolio_fields(self) -> None:
        """Injected portfolio/matched_positions/exposure_score in evidence_json must never appear in output."""
        db_path = self.tmp_dir / "privacy.db"
        conn = sqlite3.connect(db_path)
        _create_base_schema(conn, with_assessments=True)

        conn.execute(
            """
            INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
            VALUES (1, 'bird', '18880001', 'macro_watch', 'Macro Watch', '2026-12-23T12:00:00+00:00', '2026-12-23T12:05:00+00:00', '{}')
            """
        )
        conn.execute(
            """
            INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json)
            VALUES (1, '光模块供应链海外扩产提速，明年订单能见度上调。', '["https://example.com/report"]')
            """
        )
        poisoned_evidence = json.dumps(
            {
                "matched_positions": ["002432"],
                "portfolio_exposure_score": 99,
                "portfolio": {"account_id": "ACCT-SECRET-999", "rzrqFundKey": "RZRQ-123"},
            }
        )
        conn.execute(
            """
            INSERT INTO fact_signals(id, raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at)
            VALUES (10, 1, 'evt1', 'watchlist', 'bullish', 88.5, 0.91, '["sectors"]', '["机会"]', ?, '2026-12-23T12:06:00+00:00')
            """,
            (poisoned_evidence,),
        )
        conn.execute(
            """
            INSERT INTO content_assessments(raw_event_id, input_hash, assessment_json, updated_at)
            VALUES (1, 'h1', ?, '2026-12-23T12:10:00+00:00')
            """,
            (json.dumps({"summary": "海外光模块扩产提速", "source_url": "https://x.com/macro_watch/status/18880001"}),),
        )
        conn.commit()
        conn.close()

        res = foe.export_overnight(
            db_path=db_path,
            trade_date="2026-12-24",
            limit=10,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 1)
        serialized = json.dumps(res, ensure_ascii=False).lower()
        for forbidden in ("002432", "matched_positions", "portfolio", "exposure_score", "account_id", "rzrq"):
            self.assertNotIn(forbidden, serialized)

        item = res["items"][0]
        self.assertEqual(item["title_or_summary"], "海外光模块扩产提速")
        self.assertEqual(item["created_at_cst"], "2026-12-23T20:00:00+08:00")
        self.assertEqual(item["source_tier"], "unverified")
        self.assertEqual(item["url"], "https://x.com/macro_watch/status/18880001")

        # Also directly test recursive anti-leak sanitizer on nested structures.
        dirty = {
            "ok": True,
            "items": [
                {
                    "title_or_summary": "public text",
                    "matched_positions": ["002432"],
                    "nested": {"Portfolio_Exposure_Score": 99, "account_id": "X", "rzrq_key": "Y", "safe": 1},
                }
            ],
        }
        cleaned, stripped = foe.strip_forbidden_keys(dirty)
        self.assertEqual(len(stripped), 4)
        self.assertEqual(cleaned["items"][0], {"title_or_summary": "public text", "nested": {"safe": 1}})

    def test_fact_signals_1_to_n_deduplicates_by_max_id(self) -> None:
        """Multiple fact_signals rows for the same raw_event_id must collapse to MAX(id) only."""
        db_path = self.tmp_dir / "dedup.db"
        conn = sqlite3.connect(db_path)
        _create_base_schema(conn, with_assessments=True)

        conn.execute(
            """
            INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
            VALUES (1, 'x-list', '20001', 'analyst_a', 'Analyst A', '2026-12-23T14:00:00Z', '2026-12-23T14:05:00Z', '{}')
            """
        )
        conn.execute(
            """
            INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json)
            VALUES (1, '最新晶圆代工报价上调', '[]')
            """
        )
        # Older lower-id signal (score 95.0) vs newer MAX(id) signal (score 72.5)
        conn.execute(
            """
            INSERT INTO fact_signals(id, raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at)
            VALUES (101, 1, 'e1', 'watchlist', 'bearish', 95.0, 0.5, '["old"]', '["old_tag"]', '{}', '2026-12-23T14:06:00+00:00')
            """
        )
        conn.execute(
            """
            INSERT INTO fact_signals(id, raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at)
            VALUES (205, 1, 'e1', 'watchlist', 'bullish', 72.5, 0.85, '["semiconductor"]', '["涨价"]', '{}', '2026-12-23T14:15:00+00:00')
            """
        )
        conn.commit()
        conn.close()

        res = foe.export_overnight(db_path=db_path, trade_date="2026-12-24", limit=10)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 1)
        item = res["items"][0]
        self.assertEqual(item["score"], 72.5)
        self.assertEqual(item["sentiment"], "bullish")
        self.assertEqual(item["categories"], ["semiconductor"])
        self.assertEqual(item["tags"], ["涨价"])
        self.assertEqual(item["url"], "https://x.com/analyst_a/status/20001")

    def test_utc_to_cst_window_boundaries_and_null_created_at_fallback(self) -> None:
        """Exact UTC->CST boundary filtering, mixed ISO formats, and created_at IS NULL fallback to fetched_at."""
        db_path = self.tmp_dir / "window.db"
        conn = sqlite3.connect(db_path)
        _create_base_schema(conn, with_assessments=True)

        # Window for trade_date=2026-12-24 (default prev day 15:00 CST -> 07:30 CST)
        # => UTC: 2026-12-23T07:00:00+00:00 .. 2026-12-23T23:30:00+00:00
        rows = [
            # 1) 1 second before start (06:59:59 UTC = 14:59:59 CST) -> EXCLUDED
            (1, "bird", "p1", "u1", "Before", "2026-12-23T06:59:59+00:00", "2026-12-23T07:01:00+00:00", 99.0),
            # 2) Exact start boundary (07:00:00Z = 15:00:00 CST) -> INCLUDED
            (2, "bird", "p2", "u2", "AtStart", "2026-12-23T07:00:00Z", "2026-12-23T07:02:00Z", 70.0),
            # 3) created_at IS NULL, falls back to naive UTC fetched_at (2026-12-23 18:00:00 = 2026-12-24 02:00:00 CST) -> INCLUDED
            (3, "bird", "p3", "u3", "NullCreated", None, "2026-12-23 18:00:00", 80.0),
            # 4) Exact end boundary (23:30:00+00:00 = 07:30:00 CST) -> INCLUDED
            (4, "bird", "p4", "u4", "AtEnd", "2026-12-23T23:30:00+00:00", "2026-12-23T23:31:00+00:00", 60.0),
            # 5) 1 second after end (23:30:01 UTC = 07:30:01 CST) -> EXCLUDED
            (5, "bird", "p5", "u5", "After", "2026-12-23T23:30:01+00:00", "2026-12-23T23:31:00+00:00", 98.0),
        ]
        for rid, src, pid, user, name, c_at, f_at, score in rows:
            conn.execute(
                "INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, '{}')",
                (rid, src, pid, user, name, c_at, f_at),
            )
            conn.execute(
                "INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json) VALUES (?, ?, '[]')",
                (rid, f"post-{rid}"),
            )
            conn.execute(
                "INSERT INTO fact_signals(raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at) "
                "VALUES (?, ?, 'watchlist', 'neutral', ?, 0.8, '[]', '[]', '{}', ?)",
                (rid, f"ek-{rid}", score, f_at),
            )
        conn.commit()
        conn.close()

        res = foe.export_overnight(db_path=db_path, trade_date="2026-12-24", limit=10)
        self.assertTrue(res["ok"])
        self.assertEqual(res["window"]["start_cst"], "2026-12-23T15:00:00+08:00")
        self.assertEqual(res["window"]["end_cst"], "2026-12-24T07:30:00+08:00")
        self.assertEqual(res["count"], 3)
        # Ordered by score DESC: 80.0 (id=3) -> 70.0 (id=2) -> 60.0 (id=4)
        self.assertEqual(
            [item["title_or_summary"] for item in res["items"]],
            ["post-3", "post-2", "post-4"],
        )
        self.assertEqual(
            [item["created_at_cst"] for item in res["items"]],
            [
                "2026-12-24T02:00:00+08:00",
                "2026-12-23T15:00:00+08:00",
                "2026-12-24T07:30:00+08:00",
            ],
        )

        # Verify --prev-trade-date spans weekends (e.g. Friday 15:00 -> Monday 07:30)
        res_prev = foe.export_overnight(
            db_path=db_path,
            trade_date="2026-12-24",
            prev_trade_date="2026-12-21",
            limit=10,
        )
        self.assertEqual(res_prev["window"]["start_cst"], "2026-12-21T15:00:00+08:00")
        self.assertEqual(res_prev["count"], 4)  # includes id=1 now

    def test_missing_content_assessments_table_is_gracefully_supported(self) -> None:
        """Legacy DB without content_assessments table must succeed and fall back to canonical_text."""
        db_path = self.tmp_dir / "no_assessments.db"
        conn = sqlite3.connect(db_path)
        _create_base_schema(conn, with_assessments=False)

        conn.execute(
            """
            INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
            VALUES (1, 'rss', 'rss-1', '', 'FinanceWire', '2026-12-23T16:00:00+00:00', '2026-12-23T16:05:00+00:00',
                    '{"url": "https://news.example.com/1", "title": "央行逆回购放量"}')
            """
        )
        conn.execute(
            """
            INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json)
            VALUES (1, '正文内容', '[]')
            """
        )
        conn.execute(
            """
            INSERT INTO fact_signals(raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at)
            VALUES (1, 'e-rss', 'macro', 'bullish', 82.0, 0.9, '["macro"]', '["流动性"]', '{}', '2026-12-23T16:06:00+00:00')
            """
        )
        conn.commit()
        conn.close()

        res = foe.export_overnight(db_path=db_path, trade_date="2026-12-24", limit=5)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 1)
        item = res["items"][0]
        self.assertEqual(item["title_or_summary"], "央行逆回购放量")
        self.assertEqual(item["url"], "https://news.example.com/1")
        self.assertEqual(item["author"], "FinanceWire")

    def test_missing_db_returns_graceful_json_and_exit_zero(self) -> None:
        missing = self.tmp_dir / "does_not_exist.db"
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = foe.main(
                [
                    "--db",
                    str(missing),
                    "--trade-date",
                    "2026-12-24",
                    "--limit",
                    "5",
                ]
            )
        self.assertEqual(rc, 0)
        self.assertFalse(missing.exists(), "read-only CLI must never create missing DB file")
        parsed = json.loads(buf.getvalue())
        self.assertFalse(parsed["ok"])
        self.assertEqual(parsed["count"], 0)
        self.assertEqual(parsed["items"], [])
        self.assertTrue(parsed["gaps"])

    def test_ranking_prefers_score_then_summary_then_recency_with_limit(self) -> None:
        """Sorting must prioritize score DESC, has assessment summary DESC, recency DESC, and cap by limit."""
        db_path = self.tmp_dir / "ranking.db"
        conn = sqlite3.connect(db_path)
        _create_base_schema(conn, with_assessments=True)

        # Equal score=80: id=1 has summary (older), id=2 has no summary (newer), id=3 has summary (newer)
        # Lower score=50: id=4
        rows = [
            (1, "2026-12-23T10:00:00+00:00", 80.0, "有摘要-较早", "原文1"),
            (2, "2026-12-23T18:00:00+00:00", 80.0, None, "无摘要-较新"),
            (3, "2026-12-23T15:00:00+00:00", 80.0, "有摘要-较新", "原文3"),
            (4, "2026-12-23T20:00:00+00:00", 50.0, "低分摘要", "原文4"),
        ]
        for rid, ts, score, summary, text in rows:
            conn.execute(
                "INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json) "
                "VALUES (?, 'bird', ?, 'u', 'U', ?, ?, 'not-valid-json')",
                (rid, f"p{rid}", ts, ts),
            )
            conn.execute(
                "INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json) VALUES (?, ?, '[]')",
                (rid, text),
            )
            conn.execute(
                "INSERT INTO fact_signals(raw_event_id, event_key, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at) "
                "VALUES (?, ?, 'watchlist', 'neutral', ?, 0.8, 'bad-json', '[]', '{}', ?)",
                (rid, f"e{rid}", score, ts),
            )
            if summary is not None:
                conn.execute(
                    "INSERT INTO content_assessments(raw_event_id, input_hash, assessment_json, updated_at) "
                    "VALUES (?, 'h', ?, ?)",
                    (rid, json.dumps({"summary": summary}), ts),
                )
        conn.commit()
        conn.close()

        res = foe.export_overnight(db_path=db_path, trade_date="2026-12-24", limit=3)
        self.assertTrue(res["ok"])
        self.assertEqual(res["count"], 3)
        self.assertEqual(
            [item["title_or_summary"] for item in res["items"]],
            ["有摘要-较新", "有摘要-较早", "无摘要-较新"],
        )


if __name__ == "__main__":
    unittest.main()
