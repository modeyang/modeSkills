from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT_DIR = Path(__file__).resolve().parents[3]
RUNNER = ROOT_DIR / "scripts" / "finagent-monitor-v3.py"


class CliNoReportTest(unittest.TestCase):
    def test_no_report_ingests_without_creating_markdown(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            input_path = root / "posts.json"
            db_path = root / "monitor.db"
            report_dir = root / "reports"
            weights_path = root / "weights.json"
            input_path.write_text(
                json.dumps(
                    {
                        "posts": [
                            {
                                "id": "post-1",
                                "text": "AI semiconductor capex surprise",
                                "createdAt": "2026-07-26T02:00:00Z",
                                "author": {"username": "alpha", "name": "Alpha"},
                                "entities": {"urls": [], "media": []},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER),
                    "--sources",
                    "json-file",
                    "--json-input",
                    str(input_path),
                    "--db-path",
                    str(db_path),
                    "--report-dir",
                    str(report_dir),
                    "--feedback-weights-path",
                    str(weights_path),
                    "--disable-feedback-calibration",
                    "--disable-link-fetch",
                    "--disable-image-ocr",
                    "--no-report",
                    "--mode",
                    "intraday",
                ],
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("- report:", result.stdout)
            self.assertEqual(list(report_dir.glob("*.md")), [])
            with sqlite3.connect(db_path) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM report_watermarks").fetchone()[0], 0)

    def test_env_database_and_report_paths_are_honored(self) -> None:
        with TemporaryDirectory() as td:
            root = Path(td)
            input_path = root / "posts.json"
            db_path = root / "env-monitor.db"
            report_dir = root / "env-reports"
            weights_path = root / "env-weights.json"
            input_path.write_text(
                json.dumps(
                    {
                        "posts": [
                            {
                                "id": "post-env-1",
                                "text": "isolated environment path test",
                                "createdAt": "2026-07-26T02:00:00Z",
                                "author": {"username": "alpha", "name": "Alpha"},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "FINAGENT_DB_PATH": str(db_path),
                "FINAGENT_REPORT_DIR": str(report_dir),
                "FINAGENT_ENABLE_FEEDBACK_CALIBRATION": "false",
                "FINAGENT_FEEDBACK_WEIGHTS_PATH": str(weights_path),
            }
            result = subprocess.run(
                [
                    sys.executable,
                    str(RUNNER),
                    "--sources",
                    "json-file",
                    "--json-input",
                    str(input_path),
                    "--disable-link-fetch",
                    "--disable-image-ocr",
                    "--no-report",
                    "--mode",
                    "intraday",
                ],
                text=True,
                capture_output=True,
                check=False,
                env=env,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(db_path.exists())
            with sqlite3.connect(db_path) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0], 1)
            self.assertFalse(weights_path.exists())


if __name__ == "__main__":
    unittest.main()
