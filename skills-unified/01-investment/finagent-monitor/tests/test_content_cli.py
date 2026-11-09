from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ContentCLIContract(unittest.TestCase):
    def test_default_is_read_only_and_apply_only_persists_fact_store_cache(self):
        with TemporaryDirectory() as folder:
            db = Path(folder) / 'sample.db'
            conn = sqlite3.connect(db)
            conn.executescript('''CREATE TABLE raw_events(id INTEGER PRIMARY KEY,source TEXT,source_post_id TEXT,created_at TEXT,raw_json TEXT);
                CREATE TABLE normalized_posts(raw_event_id INTEGER,canonical_text TEXT);
                CREATE TABLE content_enrichments(raw_event_id INTEGER,video_meta_json TEXT,link_meta_json TEXT);''')
            conn.execute('INSERT INTO raw_events VALUES(1,\'x-list\',\'1\',?,\'{}\')', (datetime.now(timezone.utc).isoformat(),))
            conn.execute("INSERT INTO normalized_posts VALUES(1,'半导体公司新增订单观点，需要后续核验')")
            conn.commit(); conn.close()
            env = {key: value for key, value in os.environ.items() if not key.endswith('API_KEY')}
            env['FINAGENT_LLM_ENV_FILE'] = str(Path(folder) / 'absent.env')
            command = [sys.executable, str(ROOT / 'scripts/finagent-content-review.py'), '--db-path', str(db), '--limit', '1']
            before = db.read_bytes()
            result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(db.read_bytes(), before)
            result = subprocess.run(command + ['--apply'], env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            conn = sqlite3.connect(db)
            try:
                self.assertEqual(conn.execute('SELECT count(*) FROM content_assessments').fetchone()[0], 1)
                self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='finagent_research_queue'").fetchone())
            finally:
                conn.close()

    def test_missing_database_is_not_created(self):
        with TemporaryDirectory() as folder:
            missing = Path(folder) / 'missing.db'
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/finagent-content-review.py'), '--db-path', str(missing)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(missing.exists())


if __name__ == '__main__':
    unittest.main()
