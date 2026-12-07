from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.adapters.kaze import CollectorError, classify_error  # noqa: E402
from finagent_monitor_v3.adapters.x_twitter import XListAdapter  # noqa: E402
from finagent_monitor_v3.analysis.extractors import extract_links  # noqa: E402
from finagent_monitor_v3.utils.text import normalize_text  # noqa: E402

RUNNER = V3_DIR.parent / "finagent-monitor-v3.py"
LAUNCHER = V3_DIR.parent / "ops" / "finagent-monitor-v3-ingest-only.sh"


class KazeIngestTest(unittest.TestCase):
    def test_chinese_punctuation_does_not_break_link_extraction(self) -> None:
        text = "波司登（http://3998.HK）：继续保持高质量增长"
        self.assertEqual(extract_links({}, text), ["http://3998.HK"])
        self.assertIn("继续保持高质量增长", normalize_text(text))
        self.assertEqual(extract_links({"url": "https://bad.example：foo"}, ""), [])

    def test_error_classification(self) -> None:
        for message, expected in (("401 unauthorized", "authentication"),
                                  ("unknown tool not found", "adapter_missing"),
                                  ("HTTP 429 rate limit", "rate_limit"),
                                  ("HTTP 0 upstream", "network")):
            with self.subTest(message=message):
                self.assertEqual(classify_error(message), expected)

    def test_explicit_backend_selection(self) -> None:
        adapter = XListAdapter(list_id="123", backend="opencli")
        with (patch.object(XListAdapter, "_fetch_opencli", return_value=[{"id": "7", "createdAt": "2026-11-26T10:00:00+00:00"}]) as fallback,
              patch("finagent_monitor_v3.adapters.x_twitter.fetch_list") as kaze):
            self.assertEqual(adapter.fetch(None, 10).posts[0]["id"], "7")
            fallback.assert_called_once()
            kaze.assert_not_called()
        with (patch("finagent_monitor_v3.adapters.x_twitter.fetch_list", side_effect=RuntimeError("HTTP 429")),
              self.assertRaisesRegex(CollectorError, "rate_limit")):
            XListAdapter(list_id="123", backend="kaze").fetch(None, 10)
        with (patch("finagent_monitor_v3.adapters.x_twitter.fetch_list", return_value=[]),
              patch("finagent_monitor_v3.adapters.x_twitter.backend_health.note_success") as success):
            batch = XListAdapter(list_id="123", backend="kaze").fetch(None, 10)
            self.assertEqual(batch.posts, [])
            success.assert_called_once_with("kaze")
        with (patch("finagent_monitor_v3.adapters.x_twitter.tc.fetch_list", return_value=[]),
              patch("finagent_monitor_v3.adapters.x_twitter.backend_health.note_success") as success):
            batch = XListAdapter(list_id="123", backend="twittercli").fetch(None, 10)
            self.assertEqual(batch.posts, [])
            success.assert_called_once_with("twittercli")

    def test_launcher_default_and_explicit_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            fake = root / "python"
            fake.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n")
            fake.chmod(0o700)
            env = {**os.environ, "HOME": temp, "FINAGENT_PYTHON_BIN": str(fake),
                   "FINAGENT_SOURCES": "bird"}
            env.pop("FINAGENT_X_BACKEND", None)
            result = subprocess.run(["bash", str(LAUNCHER)], env=env, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            log = root / ".finagent/logs/finagent-monitor-v3-ingest.log"
            self.assertIn("backend=twittercli", log.read_text())
            result = subprocess.run(["bash", str(LAUNCHER)],
                                    env={**env, "FINAGENT_X_BACKEND": "opencli",
                                         "FINAGENT_FALLBACK_REASON": "kaze_unavailable"},
                                    text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("FALLBACK backend=opencli reason=kaze_unavailable", log.read_text())

    def test_cli_duplicate_and_empty_success(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            server = root / "fake-mcp"
            server.write_text(
                "#!" + sys.executable + "\n"
                "import json,os,sys\n"
                "for line in sys.stdin:\n"
                " m=json.loads(line)\n"
                " if 'id' not in m: continue\n"
                " if m['method']=='initialize': r={}\n"
                " else:\n"
                "  assert m['params']['name']=='site_run' and m['params']['arguments']['command']=='list-tweets'\n"
                "  rows=[] if os.environ.get('FAKE_EMPTY') else [{\"id\":\"123456789\",\"text\":\"fixture\",\"created_at\":\"2026-11-26T10:00:00+00:00\",\"author\":\"fixture\"}]\n"
                "  data={'ok':False,'error':{'message':'HTTP 429'}} if os.environ.get('FAKE_ERROR') else {'ok':True,'rows':rows}\n"
                "  r={'content':[{'type':'text','text':json.dumps(data)}], 'isError':bool(os.environ.get('FAKE_ERROR'))}\n"
                " print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n"
            )
            server.chmod(0o700)
            env = {**os.environ, "FINAGENT_KAZE_MCP": str(server),
                   "FINAGENT_ENABLE_AUTHOR_SYNC": "false", "FINAGENT_ENABLE_ENTITY_EXTRACTION": "false"}
            cmd = [sys.executable, str(RUNNER), "--sources", "bird", "--x-backend", "kaze",
                   "--db-path", str(root / "db.sqlite"), "--report-dir", str(root / "reports"),
                   "--no-report", "--disable-longform", "--disable-link-fetch", "--disable-image-ocr",
                   "--disable-feedback-calibration"]
            first = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=30)
            self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
            self.assertIn("fetched=1 inserted=1", first.stdout)
            with sqlite3.connect(root / "db.sqlite") as conn:
                schema_before = conn.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall()
            cmd.append("--existing-schema")
            second = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=30)
            self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
            self.assertIn("fetched=1 inserted=0", second.stdout)
            with sqlite3.connect(root / "db.sqlite") as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0], 1)
                self.assertEqual(conn.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall(), schema_before)
            empty = subprocess.run(cmd, env={**env, "FAKE_EMPTY": "1"}, text=True, capture_output=True, timeout=30)
            self.assertEqual(empty.returncode, 0, empty.stderr + empty.stdout)
            self.assertIn("fetched=0 inserted=0", empty.stdout)
            self.assertIn("✅ FinAgent v3 run completed", empty.stdout)
            failure = subprocess.run(cmd, env={**env, "FAKE_ERROR": "1"}, text=True, capture_output=True, timeout=30)
            self.assertNotEqual(failure.returncode, 0)
            self.assertIn("rate_limit: kaze collection failed", failure.stdout)


if __name__ == "__main__":
    unittest.main()
