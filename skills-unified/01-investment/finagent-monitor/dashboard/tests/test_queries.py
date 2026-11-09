import json
import sqlite3
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from dashboard.queries import (
    fetch_feed_rows,
    fetch_trace_detail,
    fetch_authors,
    _derive_status,
    _collect_report_modes,
)


def _seed_incomplete(conn: sqlite3.Connection) -> int:
    """Insert a raw_event that only reached normalized (no enrichment/signal) and return its id."""
    conn.execute("""
        INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
        VALUES(2, 'rss-feed', 'rss2', 'bob', 'Bob', '2026-04-19T10:00:00+00:00', '2026-04-19T10:01:00+00:00',
               '{"text":"RSS item no signal","entities":{"urls":["http://x.com"],"media":[]}}')
    """)
    conn.execute("""
        INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json, is_reply, is_repost)
        VALUES(2, 'RSS item no signal', '["http://x.com"]', 0, 0)
    """)
    conn.commit()
    return 2


def _seed_db(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE raw_events(
            id INTEGER PRIMARY KEY,
            source TEXT, source_post_id TEXT,
            author_username TEXT, author_name TEXT,
            created_at TEXT, fetched_at TEXT, raw_json TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE normalized_posts(
            raw_event_id INTEGER UNIQUE,
            canonical_text TEXT, normalized_text_hash TEXT,
            links_json TEXT, image_urls_json TEXT, video_urls_json TEXT,
            referenced_post_ids_json TEXT, is_reply INTEGER, is_repost INTEGER
        )
    """)
    conn.execute("""
        CREATE TABLE content_enrichments(
            raw_event_id INTEGER PRIMARY KEY,
            link_meta_json TEXT, image_ocr_json TEXT, video_meta_json TEXT,
            status TEXT, error_text TEXT, updated_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE content_completeness(
            raw_event_id INTEGER PRIMARY KEY,
            completeness_score REAL,
            missing_reasons_json TEXT,
            coverage_json TEXT,
            updated_at TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE fact_signals(
            id INTEGER PRIMARY KEY, raw_event_id INTEGER,
            signal_type TEXT, sentiment TEXT, score REAL, confidence REAL,
            categories_json TEXT, tags_json TEXT, evidence_json TEXT,
            generated_at TEXT, event_key TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE analysis_packets(
            id INTEGER PRIMARY KEY, raw_event_id INTEGER, signal_id INTEGER,
            score REAL, confidence REAL, completeness_score REAL,
            evidence_refs_json TEXT, packet_json TEXT, status TEXT,
            created_at TEXT, error_text TEXT
        )
    """)
    conn.execute("""
        CREATE TABLE events(
            event_key TEXT PRIMARY KEY, title TEXT,
            first_seen_at TEXT, last_seen_at TEXT,
            post_count INTEGER, representative_raw_event_id INTEGER
        )
    """)
    conn.execute("""
        INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
        VALUES(1, 'bird', 'post1', 'alice', 'Alice', '2026-04-19T09:00:00+00:00', '2026-04-19T09:01:00+00:00',
               '{"text":"Test post with $AAPL","entities":{"urls":[],"media":[]}}')
    """)
    conn.execute("""
        INSERT INTO normalized_posts(raw_event_id, canonical_text, links_json, image_urls_json, video_urls_json, is_reply, is_repost)
        VALUES(1, 'Test post with $AAPL', '[]', '[]', '[]', 0, 0)
    """)
    conn.execute("""
        INSERT INTO content_enrichments(raw_event_id, status, updated_at)
        VALUES(1, 'success', '2026-04-19T09:01:30+00:00')
    """)
    conn.execute("""
        INSERT INTO content_completeness(raw_event_id, completeness_score, missing_reasons_json, coverage_json, updated_at)
        VALUES(1, 92.0, '[]', '{"links":{"expected":0,"covered":0}}', '2026-04-19T09:01:40+00:00')
    """)
    conn.execute("""
        INSERT INTO fact_signals(id, raw_event_id, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at, event_key)
        VALUES(10, 1, 'alpha_candidate', 'positive', 78.5, 0.82, '["sectors"]', '["AAPL","tech"]',
               '{"content_genre":"flash","objective_impact":{"impact_sectors":["消费"],"impact_tickers":["AAPL"]}}',
               '2026-04-19T09:02:00+00:00', NULL)
    """)
    conn.execute("""
        INSERT INTO analysis_packets(id, raw_event_id, signal_id, score, confidence, completeness_score, evidence_refs_json, packet_json, status, created_at)
        VALUES(20, 1, 10, 78.5, 0.82, 92.0, '["tweet:post1"]', '{"source":{"tweet_url":"https://x.com/alice/status/post1"}}', 'queued', '2026-04-19T09:02:10+00:00')
    """)
    conn.commit()


def _create_report(report_dir: Path, spid: str, mode: str = "intraday") -> None:
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / f"FinAgent-v3-{mode}-20260419.md").write_text(
        f"source_post_id={spid}\nsignal content\n", encoding="utf-8"
    )


class DashboardReadOnlyTest(unittest.TestCase):
    def test_feed_query_does_not_change_schema(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            before = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type IN ('table', 'index')"
            ).fetchone()[0]
            user_version = conn.execute("PRAGMA user_version").fetchone()[0]
            conn.close()

            fetch_feed_rows(db_path, Path(td) / "reports", limit=10)

            conn = sqlite3.connect(db_path)
            after = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type IN ('table', 'index')"
            ).fetchone()[0]
            self.assertEqual(after, before)
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], user_version)
            conn.close()


class DeriveStatusTest(unittest.TestCase):
    def test_ingested_only(self):
        self.assertEqual(_derive_status(False, False, False, []), "ingested")

    def test_normalized_only(self):
        self.assertEqual(_derive_status(True, False, False, []), "normalized")

    def test_enriched_only(self):
        self.assertEqual(_derive_status(True, True, False, []), "enriched")

    def test_scored(self):
        self.assertEqual(_derive_status(True, True, True, []), "scored")

    def test_reported(self):
        self.assertEqual(_derive_status(True, True, True, ["intraday"]), "reported")

    def test_reported_over_scored(self):
        self.assertEqual(_derive_status(True, True, True, ["premarket"]), "reported")


class FeedFilterTest(unittest.TestCase):
    def test_fetch_authors_disambiguates_duplicate_display_names(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.executemany(
                """
                INSERT INTO raw_events(
                    id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        2,
                        "bird",
                        "post2",
                        "aaron_alpha",
                        "Aaron",
                        "2026-04-19T10:00:00+00:00",
                        "2026-04-19T10:01:00+00:00",
                        '{"text":"first"}',
                    ),
                    (
                        3,
                        "bird",
                        "post3",
                        "aaron_beta",
                        "Aaron",
                        "2026-04-19T11:00:00+00:00",
                        "2026-04-19T11:01:00+00:00",
                        '{"text":"second"}',
                    ),
                ],
            )
            conn.commit()
            conn.close()

            authors = fetch_authors(db_path)

            labels = {item["key"]: item["label"] for item in authors}
            self.assertEqual(labels["aaron_alpha"], "Aaron (@aaron_alpha)")
            self.assertEqual(labels["aaron_beta"], "Aaron (@aaron_beta)")

    def test_fetch_authors_normalizes_whitespace_before_disambiguation(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.executemany(
                """
                INSERT INTO raw_events(
                    id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        2,
                        "bird",
                        "post2",
                        "aaron_alpha",
                        "Aaron ",
                        "2026-04-19T10:00:00+00:00",
                        "2026-04-19T10:01:00+00:00",
                        '{"text":"first"}',
                    ),
                    (
                        3,
                        "bird",
                        "post3",
                        "aaron_beta",
                        " Aaron",
                        "2026-04-19T11:00:00+00:00",
                        "2026-04-19T11:01:00+00:00",
                        '{"text":"second"}',
                    ),
                ],
            )
            conn.commit()
            conn.close()

            authors = fetch_authors(db_path)

            labels = {item["key"]: item["label"] for item in authors}
            self.assertEqual(labels["aaron_alpha"], "Aaron (@aaron_alpha)")
            self.assertEqual(labels["aaron_beta"], "Aaron (@aaron_beta)")

    def test_source_filter(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _seed_incomplete(conn)
            conn.close()
            report_dir = Path(td) / "reports"

            rows = fetch_feed_rows(db_path, report_dir, limit=10, source="bird")
            self.assertTrue(all(r["source"] == "bird" for r in rows))

    def test_time_window_filter(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            now = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                UPDATE raw_events
                SET created_at = ?, fetched_at = ?
                WHERE id = 1
                """,
                (now, now),
            )
            conn.commit()
            conn.close()
            report_dir = Path(td) / "reports"

            rows = fetch_feed_rows(db_path, report_dir, limit=10, time_window_hours=1)
            self.assertTrue(len(rows) >= 1)

    def test_has_signal_filter(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _seed_incomplete(conn)
            conn.close()
            report_dir = Path(td) / "reports"

            rows = fetch_feed_rows(db_path, report_dir, limit=10, has_signal=True)
            self.assertTrue(all(r["has_signal"] for r in rows))

            rows_no = fetch_feed_rows(db_path, report_dir, limit=10, has_signal=False)
            self.assertTrue(all(not r["has_signal"] for r in rows_no))

    def test_has_report_filter(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _create_report(report_dir, "post1")
            conn.close()

            rows = fetch_feed_rows(db_path, report_dir, limit=10, has_report=True)
            self.assertTrue(all(r["has_report"] for r in rows))

    def test_score_range_filter_and_feed_fields(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            _seed_incomplete(conn)
            conn.close()
            report_dir = Path(td) / "reports"

            rows = fetch_feed_rows(db_path, report_dir, limit=10, min_score=70, max_score=80)

            self.assertEqual([r["raw_event_id"] for r in rows], [1])
            self.assertEqual(rows[0]["latest_signal_score"], 78.5)
            self.assertEqual(rows[0]["latest_signal_confidence"], 0.82)
            self.assertEqual(rows[0]["completeness_score"], 92.0)
            self.assertEqual(rows[0]["packet_status"], "queued")
            self.assertEqual(rows[0]["content_genre"], "flash")
            self.assertEqual(rows[0]["content_genre_label"], "消息")
            self.assertIn("消费", rows[0]["impact_sectors"])

    def test_content_genre_and_invest_only_filters(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            # essay signal
            conn.execute(
                """
                INSERT INTO raw_events(id, source, source_post_id, author_username, author_name, created_at, fetched_at, raw_json)
                VALUES(5, 'x-list', 'essay1', 'writer', 'Writer', '2026-04-19T12:00:00+00:00', '2026-04-19T12:01:00+00:00',
                       '{"text":"长文小作文论述半导体设备景气"}')
                """
            )
            conn.execute(
                """
                INSERT INTO fact_signals(id, raw_event_id, signal_type, sentiment, score, confidence, categories_json, tags_json, evidence_json, generated_at, event_key)
                VALUES(11, 5, 'alpha_candidate', 'bullish', 88.0, 0.9, '["sectors"]', '[]',
                       '{"content_genre":"essay","enrichment":{"longform":{"status":"ok","essay_kind":"thread","body":"展开正文","thread_count":3}},"objective_impact":{"impact_sectors":["半导体"],"impact_tickers":["NVDA"]}}',
                       '2026-04-19T12:02:00+00:00', NULL)
                """
            )
            conn.commit()
            conn.close()
            report_dir = Path(td) / "reports"

            essays = fetch_feed_rows(db_path, report_dir, limit=10, content_genre="essay")
            self.assertTrue(all(r["content_genre"] == "essay" for r in essays))
            self.assertEqual(essays[0]["raw_event_id"], 5)
            self.assertEqual(essays[0]["essay_kind"], "thread")
            self.assertGreater(essays[0]["longform_body_len"], 0)

            invest = fetch_feed_rows(db_path, report_dir, limit=10, invest_only=True)
            self.assertTrue(all((r["latest_signal_score"] or 0) >= 60 for r in invest))
            self.assertTrue(any(r["raw_event_id"] == 5 for r in invest))
            self.assertTrue(any(r["raw_event_id"] == 1 for r in invest))


class TraceDetailTest(unittest.TestCase):
    def test_full_chain_has_all_stages(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.close()

            detail = fetch_trace_detail(db_path, raw_event_id=1, report_dir=report_dir)
            self.assertIsNotNone(detail)
            self.assertIn("input", detail["stages"])
            self.assertIn("normalized", detail["stages"])
            self.assertIn("enrichment", detail["stages"])
            self.assertIn("completeness", detail["stages"])
            self.assertIn("result", detail["stages"])
            self.assertEqual(detail["content_genre"], "flash")
            self.assertEqual(detail["stages"]["result"]["content_genre"], "flash")

    def test_complete_flags(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.close()
            report_dir = Path(td) / "reports"

            detail = fetch_trace_detail(db_path, raw_event_id=1, report_dir=report_dir)
            self.assertTrue(detail["stages"]["input"]["complete"])
            self.assertTrue(detail["stages"]["normalized"]["complete"])
            self.assertTrue(detail["stages"]["enrichment"]["complete"])
            self.assertTrue(detail["stages"]["completeness"]["complete"])
            self.assertTrue(detail["stages"]["result"]["complete"])

    def test_trace_detail_includes_completeness_and_packet_status(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.close()

            detail = fetch_trace_detail(db_path, raw_event_id=1, report_dir=report_dir)

            self.assertEqual(detail["stages"]["completeness"]["score"], 92.0)
            self.assertEqual(detail["stages"]["completeness"]["missing_reasons"], [])
            self.assertEqual(detail["stages"]["result"]["packet_status"], "queued")
            self.assertEqual(detail["stages"]["result"]["evidence_refs"], ["tweet:post1"])

    def test_incomplete_chain(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            raw_id = _seed_incomplete(conn)
            conn.close()

            detail = fetch_trace_detail(db_path, raw_event_id=raw_id, report_dir=report_dir)
            self.assertIsNotNone(detail)
            self.assertTrue(detail["stages"]["input"]["complete"])
            self.assertTrue(detail["stages"]["normalized"]["complete"])
            self.assertFalse(detail["stages"]["enrichment"]["complete"])
            self.assertFalse(detail["stages"]["result"]["complete"])
            self.assertEqual(detail["stages"]["result"]["stopped_at"], "normalized")

    def test_unknown_id_returns_none(self):
        with TemporaryDirectory() as td:
            db_path = Path(td) / "db"
            report_dir = Path(td) / "reports"
            conn = sqlite3.connect(db_path)
            _seed_db(conn)
            conn.close()
            self.assertIsNone(fetch_trace_detail(db_path, raw_event_id=9999, report_dir=report_dir))


if __name__ == "__main__":
    unittest.main()
