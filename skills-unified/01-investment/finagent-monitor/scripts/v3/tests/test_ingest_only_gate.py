from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

V3_DIR = Path(__file__).resolve().parents[1]
SKILL_ROOT = V3_DIR.parents[1]
LAUNCHER = SKILL_ROOT / "scripts" / "ops" / "finagent-monitor-v3-ingest-only.sh"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _shanghai_epoch(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> float:
    return datetime(year, month, day, hour, minute, second, tzinfo=SHANGHAI).timestamp()


class IngestOnlyGateTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "data" / "finagent_monitor_v3.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_dir = self.root / "data" / "logs"
        self.invoked_file = self.root / "invoked.json"
        self.fake_python = self.root / "fake_python"
        self.fake_python.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys\n"
            "Path = __import__('pathlib').Path\n"
            "Path(os.environ['TEST_INVOKED_FILE']).write_text(json.dumps({\n"
            "    'argv': sys.argv[1:],\n"
            "    'author_sync': os.environ.get('FINAGENT_ENABLE_AUTHOR_SYNC'),\n"
            "    'longform': os.environ.get('FINAGENT_ENABLE_LONGFORM'),\n"
            "}))\n",
            encoding="utf-8",
        )
        self.fake_python.chmod(0o700)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _init_db(self, ended_at_iso: str | None = None, *, wal: bool = False) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            if wal:
                conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ingestion_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    status TEXT NOT NULL
                )
                """
            )
            if ended_at_iso is not None:
                conn.execute(
                    "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES(?, ?, ?, ?)",
                    ("bird", ended_at_iso, ended_at_iso, "success"),
                )
            conn.commit()
        finally:
            conn.close()

    def _run_launcher(
        self,
        *,
        now_epoch: float,
        extra_env: dict[str, str] | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        if self.invoked_file.exists():
            self.invoked_file.unlink()
        env = {
            **os.environ,
            "HOME": str(self.root),
            "FINAGENT_DATA_DIR": str(self.root / "data"),
            "FINAGENT_DB_PATH": str(self.db_path),
            "FINAGENT_LOG_DIR": str(self.log_dir),
            "FINAGENT_PYTHON_BIN": str(self.fake_python),
            "FINAGENT_GATE_PYTHON_BIN": sys.executable,
            "FINAGENT_NOW_EPOCH": str(now_epoch),
            "FINAGENT_SOURCES": "bird",
            "TEST_INVOKED_FILE": str(self.invoked_file),
        }
        env.pop("FINAGENT_INGEST_FORCE", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["/bin/bash", str(LAUNCHER)],
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )

    def test_trading_hours_always_allows_regardless_of_host_timezone(self) -> None:
        # Monday 2026-12-28 10:30:00 Asia/Shanghai; last success only 5 minutes ago.
        now_ep = _shanghai_epoch(2026, 12, 28, 10, 30, 0)
        recent_iso = datetime.fromtimestamp(now_ep - 300, tz=timezone.utc).isoformat()
        self._init_db(recent_iso)

        for host_tz in ("UTC", "America/Los_Angeles", "Asia/Shanghai"):
            with self.subTest(host_tz=host_tz):
                res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": host_tz})
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue(self.invoked_file.exists())
                captured = json.loads(self.invoked_file.read_text(encoding="utf-8"))
                self.assertEqual(captured["author_sync"], "false")
                self.assertEqual(captured["longform"], "false")
                self.assertIn("--disable-longform", captured["argv"])
                self.assertIn("--no-report", captured["argv"])
                self.assertIn("bird", captured["argv"])
                self.assertNotIn("x-authors", captured["argv"])

        # Boundary checks: 09:00:00 and 15:30:00 on weekday are in trading window.
        for hh, mm in ((9, 0), (15, 30)):
            ep = _shanghai_epoch(2026, 12, 28, hh, mm, 0)
            self._init_db(datetime.fromtimestamp(ep - 300, tz=timezone.utc).isoformat())
            res = self._run_launcher(now_epoch=ep, extra_env={"TZ": "UTC"})
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(self.invoked_file.exists(), f"{hh:02d}:{mm:02d} should allow")

    def test_off_hours_skips_when_last_success_within_25_minutes(self) -> None:
        cases = (
            ("weekday_before_open", _shanghai_epoch(2026, 12, 28, 8, 59, 59)),
            ("weekday_after_close", _shanghai_epoch(2026, 12, 28, 15, 30, 1)),
            ("weekday_evening", _shanghai_epoch(2026, 12, 28, 20, 0, 0)),
            ("weekend_morning", _shanghai_epoch(2026, 12, 27, 10, 30, 0)),
        )
        for label, now_ep in cases:
            with self.subTest(case=label):
                recent_iso = datetime.fromtimestamp(now_ep - 10 * 60, tz=timezone.utc).isoformat()
                if self.db_path.exists():
                    self.db_path.unlink()
                self._init_db(recent_iso)
                res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": "UTC"})
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertFalse(self.invoked_file.exists())
                log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
                self.assertIn("INGEST_SKIP reason=off_hours_cooldown", log_text)

    def test_off_hours_allows_when_last_success_at_or_over_25_minutes(self) -> None:
        now_ep = _shanghai_epoch(2026, 12, 28, 20, 0, 0)
        old_iso = datetime.fromtimestamp(now_ep - 25 * 60, tz=timezone.utc).isoformat()
        self._init_db(old_iso)

        res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": "UTC"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.invoked_file.exists())
        log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
        self.assertIn("gate=off_hours_due", log_text)

    def test_force_env_overrides_off_hours_cooldown(self) -> None:
        now_ep = _shanghai_epoch(2026, 12, 27, 20, 0, 0)
        recent_iso = datetime.fromtimestamp(now_ep - 120, tz=timezone.utc).isoformat()
        self._init_db(recent_iso)

        res = self._run_launcher(
            now_epoch=now_ep,
            extra_env={"FINAGENT_INGEST_FORCE": "1", "TZ": "UTC"},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.invoked_file.exists())
        log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
        self.assertIn("gate=force", log_text)

    def test_missing_db_warns_and_allows_conservatively(self) -> None:
        now_ep = _shanghai_epoch(2026, 12, 27, 20, 0, 0)
        res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": "UTC"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.invoked_file.exists())
        log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
        self.assertIn("INGEST_GATE_WARN reason=db_missing", log_text)
        self.assertIn("fallback=allow", log_text)

    def test_uncheckpointed_wal_write_is_visible_to_readonly_gate(self) -> None:
        now_ep = _shanghai_epoch(2026, 12, 28, 21, 0, 0)
        old_iso = (datetime.fromtimestamp(now_ep, tz=timezone.utc) - timedelta(hours=2)).isoformat()
        recent_iso = (datetime.fromtimestamp(now_ep, tz=timezone.utc) - timedelta(minutes=5)).isoformat()
        self._init_db(old_iso, wal=True)

        # Keep a reader open + disable autocheckpoint so the new success write stays in -wal only.
        reader = sqlite3.connect(self.db_path)
        writer = sqlite3.connect(self.db_path)
        try:
            reader.execute("BEGIN")
            reader.execute("SELECT COUNT(*) FROM ingestion_runs").fetchone()

            writer.execute("PRAGMA wal_autocheckpoint=0;")
            writer.execute(
                "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES(?, ?, ?, ?)",
                ("bird", recent_iso, recent_iso, "success"),
            )
            writer.commit()

            wal_file = Path(f"{self.db_path}-wal")
            self.assertTrue(wal_file.is_file() and wal_file.stat().st_size > 0)

            res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": "UTC"})
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(
                self.invoked_file.exists(),
                "Read-only ?mode=ro gate must see committed WAL frame (immutable=1 would miss it)",
            )
            log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
            self.assertIn("INGEST_SKIP reason=off_hours_cooldown", log_text)
        finally:
            writer.close()
            reader.close()

    def test_author_backfill_success_does_not_reset_list_off_hours_cooldown(self) -> None:
        now_ep = _shanghai_epoch(2026, 12, 28, 21, 0, 0)
        old_iso = datetime.fromtimestamp(now_ep - 2 * 3600, tz=UTC).isoformat()
        self._init_db(old_iso)
        conn = sqlite3.connect(self.db_path)
        try:
            recent_iso = datetime.fromtimestamp(now_ep - 300, tz=UTC).isoformat()
            conn.execute(
                "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES(?, ?, ?, ?)",
                ("x-authors:livermoerR", recent_iso, recent_iso, "success"),
            )
            conn.commit()
        finally:
            conn.close()

        res = self._run_launcher(now_epoch=now_ep, extra_env={"TZ": "UTC"})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.invoked_file.exists())
        log_text = (self.log_dir / "finagent-monitor-v3-ingest.log").read_text(encoding="utf-8")
        self.assertIn("gate=off_hours_due", log_text)

    def test_launcher_and_dashboard_are_independent_of_working_directory(self) -> None:
        unrelated_cwd = self.root / "simulated_finagent_home"
        unrelated_cwd.mkdir()
        now_ep = _shanghai_epoch(2026, 12, 28, 10, 0, 0)
        self._init_db(datetime.fromtimestamp(now_ep - 600, tz=timezone.utc).isoformat())
        res = self._run_launcher(now_epoch=now_ep, cwd=unrelated_cwd)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue(self.invoked_file.exists())

        # Verify dashboard app initializes and serves from an unrelated cwd.
        code = (
            "import os, sys\n"
            f"os.chdir({str(unrelated_cwd)!r})\n"
            f"sys.path.insert(0, {str(SKILL_ROOT)!r})\n"
            "from dashboard.app import DashboardApp\n"
            f"app = DashboardApp({str(self.db_path)!r}, {str(self.root / 'reports')!r})\n"
            "status, _, body = app.handle_json('/api/health')\n"
            "assert status == '200 OK', status\n"
            "assert len(app.index_html) > 100\n"
        )
        dash_res = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(unrelated_cwd),
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(dash_res.returncode, 0, dash_res.stderr)


if __name__ == "__main__":
    unittest.main()
