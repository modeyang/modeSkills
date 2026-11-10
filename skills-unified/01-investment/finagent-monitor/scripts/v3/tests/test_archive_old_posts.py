from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tarfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT_DIR = Path(__file__).resolve().parents[3]
ARCHIVER = ROOT_DIR / "scripts" / "ops" / "archive_old_posts.py"
FACT_TABLES = (
    "analysis_packets",
    "content_assessments",
    "content_completeness",
    "content_enrichments",
    "content_remediation_cases",
    "entity_extraction_state",
    "event_members",
    "fact_signals",
    "normalized_posts",
    "raw_feedback",
    "signal_entities",
)
class ArchiveOldPostsCliTest(unittest.TestCase):
    def _seed_database(self, path: Path) -> tuple[int, int]:
        now = datetime.now(UTC)
        old_created = (now - timedelta(days=61)).isoformat(timespec="seconds")
        recent_created = (now - timedelta(days=59)).isoformat(timespec="seconds")
        old_fetched = now.isoformat(timespec="seconds")
        recent_fetched = (now - timedelta(days=100)).isoformat(timespec="seconds")
        conn = sqlite3.connect(path)
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;
            CREATE TABLE raw_events (
                id INTEGER PRIMARY KEY, source TEXT, source_post_id TEXT UNIQUE,
                created_at TEXT, fetched_at TEXT, raw_json TEXT NOT NULL
            );
            CREATE TABLE events (event_key TEXT PRIMARY KEY, representative_raw_event_id INTEGER);
            CREATE TABLE report_event_state (event_key TEXT, report_mode TEXT);
            CREATE TABLE event_members (
                event_key TEXT NOT NULL, raw_event_id INTEGER NOT NULL, created_at TEXT,
                PRIMARY KEY(event_key, raw_event_id),
                FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
            );
            CREATE TABLE dead_letter_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT, raw_event_id INTEGER NOT NULL,
                source TEXT NOT NULL, source_post_id TEXT, step TEXT NOT NULL,
                error_text TEXT NOT NULL, error_type TEXT, payload_json TEXT,
                retry_count INTEGER NOT NULL DEFAULT 0, max_retries INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE
            );
            CREATE INDEX idx_dlq_status ON dead_letter_queue(status, created_at DESC);
            CREATE TABLE source_cursors (source TEXT PRIMARY KEY, cursor_value TEXT);
            CREATE TABLE report_watermarks (report_mode TEXT PRIMARY KEY, watermark TEXT);
            CREATE TABLE author_timeline_sync_state (author_username TEXT PRIMARY KEY, last_success_at TEXT);
            CREATE TABLE ingestion_runs (id INTEGER PRIMARY KEY, source TEXT, status TEXT);
            CREATE TABLE pipeline_events (id INTEGER PRIMARY KEY, ts TEXT, step TEXT);
            CREATE TABLE author_profiles (source TEXT, author_username TEXT);
            CREATE TABLE author_professionalism (author_username TEXT PRIMARY KEY, score REAL);
            CREATE TABLE finagent_research_queue (raw_event_id INTEGER PRIMARY KEY, status TEXT);
            CREATE TABLE feedback (id INTEGER PRIMARY KEY, value TEXT);
            """
        )
        for table in FACT_TABLES:
            if table == "event_members":
                continue
            if table == "content_remediation_cases":
                conn.execute(
                    "CREATE TABLE content_remediation_cases (id INTEGER PRIMARY KEY, raw_event_id INTEGER NOT NULL, component TEXT, status TEXT, FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE)"
                )
            elif table == "analysis_packets":
                conn.execute(
                    "CREATE TABLE analysis_packets (id INTEGER PRIMARY KEY, raw_event_id INTEGER, created_at TEXT, payload TEXT, FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE)"
                )
            elif table == "content_assessments":
                conn.execute(
                    "CREATE TABLE content_assessments (id INTEGER PRIMARY KEY, raw_event_id INTEGER, payload TEXT, FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE NO ACTION)"
                )
            else:
                conn.execute(
                    f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY, raw_event_id INTEGER, payload TEXT, FOREIGN KEY(raw_event_id) REFERENCES raw_events(id) ON DELETE CASCADE)'
                )

        conn.execute(
            "INSERT INTO raw_events(source,source_post_id,created_at,fetched_at,raw_json) VALUES('x','old',?,?,?)",
            (old_created, old_fetched, json.dumps({"text": "x" * 2_000_000})),
        )
        old_id = conn.execute("SELECT id FROM raw_events WHERE source_post_id='old'").fetchone()[0]
        conn.execute(
            "INSERT INTO raw_events(source,source_post_id,created_at,fetched_at,raw_json) VALUES('x','recent',?,?,?)",
            (recent_created, recent_fetched, '{"text":"recent"}'),
        )
        recent_id = conn.execute("SELECT id FROM raw_events WHERE source_post_id='recent'").fetchone()[0]

        for table in FACT_TABLES:
            if table == "event_members":
                continue
            if table == "analysis_packets":
                conn.execute(
                    "INSERT INTO analysis_packets(raw_event_id,created_at,payload) VALUES(?,?,?)",
                    (old_id, old_created, "old packet"),
                )
            elif table == "content_assessments":
                conn.execute(
                    "INSERT INTO content_assessments(raw_event_id,payload) VALUES(?,?)",
                    (old_id, "old assessment"),
                )
            elif table == "content_remediation_cases":
                conn.execute(
                    "INSERT INTO content_remediation_cases(raw_event_id,component,status) VALUES(?,?,?)",
                    (old_id, "text", "retryable"),
                )
            else:
                conn.execute(
                    f'INSERT INTO "{table}"(raw_event_id,payload) VALUES(?,?)',
                    (old_id, f"old {table}"),
                )

        conn.execute("INSERT INTO event_members VALUES('shared',?,?)", (old_id, old_created))
        conn.execute("INSERT INTO event_members VALUES('shared',?,?)", (recent_id, recent_created))
        conn.execute("INSERT INTO event_members VALUES('expired-only',?,?)", (old_id, old_created))
        conn.execute("INSERT INTO events VALUES('shared',?)", (old_id,))
        conn.execute("INSERT INTO events VALUES('expired-only',?)", (old_id,))
        conn.execute("INSERT INTO report_event_state VALUES('shared','intraday')")
        conn.execute("INSERT INTO report_event_state VALUES('expired-only','intraday')")
        conn.execute(
            "INSERT INTO dead_letter_queue(raw_event_id,source,source_post_id,step,error_text,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (old_id, "x", "old", "normalize", "kept queue state", old_created, old_created),
        )
        conn.execute(
            "INSERT INTO dead_letter_queue(raw_event_id,source,source_post_id,step,error_text,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (recent_id, "x", "recent", "normalize", "recent queue state", recent_created, recent_created),
        )
        for table, columns, values in (
            ("source_cursors", "source,cursor_value", ("x", "cursor-7")),
            ("report_watermarks", "report_mode,watermark", ("intraday", "watermark-3")),
            ("author_timeline_sync_state", "author_username,last_success_at", ("writer", recent_created)),
            ("ingestion_runs", "id,source,status", (1, "x", "success")),
            ("pipeline_events", "id,ts,step", (1, recent_created, "collect")),
            ("author_profiles", "source,author_username", ("x", "writer")),
            ("author_professionalism", "author_username,score", ("writer", 0.8)),
            ("finagent_research_queue", "raw_event_id,status", (old_id, "retry")),
            ("feedback", "id,value", (1, "useful")),
        ):
            placeholders = ",".join("?" for _ in values)
            conn.execute(f'INSERT INTO "{table}"({columns}) VALUES({placeholders})', values)
        conn.commit()
        conn.close()
        return old_id, recent_id

    def _run(self, db_path: Path, out_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(ARCHIVER), "--db", str(db_path), "--out", str(out_dir), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_dry_run_then_apply_archives_old_facts_and_preserves_control_state(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / "isolated.db"
            out_dir = root / "archives"
            old_id, recent_id = self._seed_database(db_path)
            size_before = db_path.stat().st_size

            dry_run = self._run(db_path, out_dir)
            self.assertEqual(dry_run.returncode, 0, dry_run.stderr)
            self.assertIn("[DRY-RUN]", dry_run.stdout)
            self.assertIn("estimated", dry_run.stdout.lower())
            self.assertFalse(out_dir.exists())
            with sqlite3.connect(db_path) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM raw_events").fetchone()[0], 2)

            apply = self._run(db_path, out_dir, "--apply")
            self.assertEqual(apply.returncode, 0, apply.stdout + apply.stderr)
            self.assertLess(db_path.stat().st_size, size_before)
            self.assertIn("pages=", apply.stdout)
            self.assertIn("integrity_check=ok", apply.stdout)
            self.assertIn("foreign_key_check=ok", apply.stdout)
            archives = list(out_dir.glob("*.tar.gz"))
            self.assertEqual(len(archives), 1)
            with tarfile.open(archives[0], "r:gz") as archive:
                manifest_member = archive.extractfile("manifest.json")
                if manifest_member is None:
                    self.fail("manifest.json is missing from archive")
                manifest = json.load(manifest_member)
                self.assertEqual(manifest["retention_days"], 60)
                names = set(archive.getnames())
                self.assertIn("content_remediation_cases.jsonl", names)
                self.assertIn("dead_letter_queue.jsonl", names)
                dlq_member = archive.extractfile("dead_letter_queue.jsonl")
                if dlq_member is None:
                    self.fail("dead_letter_queue.jsonl is missing from archive")
                old_dlq = json.loads(dlq_member.readline())
                self.assertEqual(old_dlq["raw_event_id"], old_id)

            with sqlite3.connect(db_path) as conn:
                self.assertEqual(conn.execute("SELECT id FROM raw_events").fetchall(), [(recent_id,)])
                fact_counts = dict(
                    conn.execute(
                        """
SELECT 'analysis_packets', count(*) FROM analysis_packets UNION ALL
SELECT 'content_assessments', count(*) FROM content_assessments UNION ALL
SELECT 'content_completeness', count(*) FROM content_completeness UNION ALL
SELECT 'content_enrichments', count(*) FROM content_enrichments UNION ALL
SELECT 'content_remediation_cases', count(*) FROM content_remediation_cases UNION ALL
SELECT 'entity_extraction_state', count(*) FROM entity_extraction_state UNION ALL
SELECT 'event_members', count(*) FROM event_members UNION ALL
SELECT 'fact_signals', count(*) FROM fact_signals UNION ALL
SELECT 'normalized_posts', count(*) FROM normalized_posts UNION ALL
SELECT 'raw_feedback', count(*) FROM raw_feedback UNION ALL
SELECT 'signal_entities', count(*) FROM signal_entities
"""
                    ).fetchall()
                )
                self.assertEqual(fact_counts["event_members"], 1)
                for table in FACT_TABLES:
                    if table != "event_members":
                        self.assertEqual(fact_counts[table], 0, table)
                self.assertEqual(conn.execute("SELECT count(*) FROM events").fetchone()[0], 1)
                self.assertEqual(
                    conn.execute("SELECT representative_raw_event_id FROM events WHERE event_key='shared'").fetchone()[0],
                    recent_id,
                )
                self.assertEqual(
                    conn.execute("SELECT event_key FROM report_event_state ORDER BY event_key").fetchall(),
                    [("expired-only",), ("shared",)],
                )
                self.assertEqual(conn.execute("SELECT count(*) FROM source_cursors").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM report_watermarks").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM author_timeline_sync_state").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM ingestion_runs").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM pipeline_events").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM author_profiles").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM author_professionalism").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM finagent_research_queue").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT count(*) FROM feedback").fetchone()[0], 1)
                queue_rows = conn.execute(
                    "SELECT source_post_id,raw_event_id FROM dead_letter_queue ORDER BY source_post_id"
                ).fetchall()
                self.assertEqual(queue_rows, [("old", None), ("recent", recent_id)])
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])

            second_dry_run = self._run(db_path, out_dir)
            self.assertEqual(second_dry_run.returncode, 0, second_dry_run.stderr)
            self.assertIn("nothing older than cutoff", second_dry_run.stdout)
            self.assertEqual(len(list(out_dir.glob("*.tar.gz"))), 1)

    def test_delete_failure_rolls_back_fact_rows_and_dlq_schema_migration(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            db_path = root / "isolated.db"
            out_dir = root / "archives"
            old_id, _ = self._seed_database(db_path)
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "CREATE TRIGGER reject_fact_delete BEFORE DELETE ON fact_signals BEGIN SELECT RAISE(ABORT, 'blocked'); END"
                )

            result = self._run(db_path, out_dir, "--days", "60", "--apply")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("rolled back", (result.stdout + result.stderr).lower())
            with sqlite3.connect(db_path) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM raw_events").fetchone()[0], 2)
                self.assertEqual(conn.execute("SELECT count(*) FROM fact_signals").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT raw_event_id FROM dead_letter_queue WHERE source_post_id='old'").fetchone()[0], old_id)
                fk_action = conn.execute("PRAGMA foreign_key_list(dead_letter_queue)").fetchone()[6]
                self.assertEqual(fk_action.upper(), "CASCADE")


if __name__ == "__main__":
    unittest.main()
