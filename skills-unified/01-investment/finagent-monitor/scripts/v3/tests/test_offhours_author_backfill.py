from __future__ import annotations

import fcntl
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

V3_DIR = Path(__file__).resolve().parents[1]
SKILL_ROOT = V3_DIR.parents[1]
LAUNCHER = SKILL_ROOT / "scripts" / "ops" / "finagent-monitor-v3-ingest-only.sh"
RUNNER = SKILL_ROOT / "scripts" / "finagent-monitor-v3.py"
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _shanghai_epoch(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> float:
    return datetime(year, month, day, hour, minute, second, tzinfo=SHANGHAI).timestamp()


class OffHoursAuthorBackfillTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "data" / "finagent_monitor_v3.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_dir = self.root / "data" / "logs"
        self.state_dir = self.root / "state"
        self.invocations_file = self.root / "invocations.jsonl"
        self.fake_python = self.root / "fake_python"
        self.fake_python.write_text(
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "argv = sys.argv[1:]\n"
            "is_author = 'x-authors' in argv\n"
            "author = argv[argv.index('--x-priority-authors') + 1] if is_author else ''\n"
            "record = {\n"
            "    'kind': 'author' if is_author else 'list',\n"
            "    'author': author,\n"
            "    'argv': argv,\n"
            "    'env': {k: os.environ.get(k) for k in (\n"
            "        'FINAGENT_ENABLE_AUTHOR_SYNC', 'FINAGENT_ENABLE_LONGFORM',\n"
            "        'FINAGENT_X_CROSS_CHANNEL_DEDUP', 'FINAGENT_X_BACKEND')},\n"
            "}\n"
            "path = Path(os.environ['TEST_INVOCATIONS_FILE'])\n"
            "with path.open('a', encoding='utf-8') as handle:\n"
            "    handle.write(json.dumps(record) + '\\n')\n"
            "if not is_author:\n"
            "    print('✅ FinAgent v3 run completed')\n"
            "    sys.exit(0)\n"
            "fail_authors = [a for a in os.environ.get('TEST_FAIL_AUTHORS', '').split(',') if a]\n"
            "if author in fail_authors:\n"
            "    print('Current run summaries:')\n"
            "    print(f'- #9 source=x-authors:{author} status=failed fetched=0 inserted=0 signals=0')\n"
            "    print('Recent runs:')\n"
            "    print('- #8 source=x-authors:other status=success fetched=99 inserted=99 signals=99')\n"
            "    sys.exit(1)\n"
            "sleep_sec = float(os.environ.get('TEST_SLEEP_AUTHORS', '0') or 0)\n"
            "if sleep_sec > 0:\n"
            "    time.sleep(sleep_sec)\n"
            "fetched = int(os.environ.get('TEST_FETCHED', '2'))\n"
            "inserted = int(os.environ.get('TEST_INSERTED', '1'))\n"
            "print('Current run summaries:')\n"
            "print(f'- #1 source=x-authors:{author} status=success fetched={fetched} inserted={inserted} signals={inserted}')\n"
            "print('Recent runs:')\n"
            "print('- #0 source=x-authors:other status=failed fetched=88 inserted=77 signals=0')\n",
            encoding="utf-8",
        )
        self.fake_python.chmod(0o700)
        self._init_db()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _init_db(self, ended_at_iso: str | None = None) -> None:
        if self.db_path.exists():
            self.db_path.unlink()
        conn = sqlite3.connect(self.db_path)
        try:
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
            old_iso = ended_at_iso or (
                datetime(2026, 12, 1, tzinfo=UTC).isoformat()
            )
            conn.execute(
                "INSERT INTO ingestion_runs(source, started_at, ended_at, status) VALUES(?, ?, ?, ?)",
                ("bird", old_iso, old_iso, "success"),
            )
            conn.commit()
        finally:
            conn.close()

    def _log_text(self) -> str:
        path = self.log_dir / "finagent-monitor-v3-ingest.log"
        return path.read_text(encoding="utf-8") if path.is_file() else ""

    def _invocations(self) -> list[dict[str, Any]]:
        if not self.invocations_file.is_file():
            return []
        lines = self.invocations_file.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def _author_invocations(self) -> list[dict[str, Any]]:
        return [item for item in self._invocations() if item["kind"] == "author"]

    def _run_launcher(
        self,
        *,
        now_epoch: float,
        extra_env: dict[str, str] | None = None,
        state_dir: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "HOME": str(self.root),
            "TZ": "UTC",
            "FINAGENT_DATA_DIR": str(self.root / "data"),
            "FINAGENT_DB_PATH": str(self.db_path),
            "FINAGENT_LOG_DIR": str(self.log_dir),
            "FINAGENT_STATE_DIR": str(state_dir or self.state_dir),
            "FINAGENT_PYTHON_BIN": str(self.fake_python),
            "FINAGENT_GATE_PYTHON_BIN": sys.executable,
            "FINAGENT_NOW_EPOCH": str(now_epoch),
            "FINAGENT_SOURCES": "bird",
            "FINAGENT_X_BACKEND": "twittercli",
            "FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL": "1",
            "FINAGENT_AUTHOR_BACKFILL_LIST": "livermoerR,alpha,beta,gamma",
            "FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS": "2",
            "FINAGENT_AUTHOR_BACKFILL_PER_AUTHOR_LIMIT": "17",
            "TEST_INVOCATIONS_FILE": str(self.invocations_file),
        }
        env.pop("FINAGENT_INGEST_FORCE", None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            ["/bin/bash", str(LAUNCHER)],
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )

    def test_trading_windows_skip_author_backfill(self) -> None:
        skip_times = (
            (9, 0),
            (9, 15),
            (10, 30),
            (11, 35),
            (11, 36),
            (12, 55),
            (14, 0),
            (15, 5),
            (15, 30),
        )
        for index, (hour, minute) in enumerate(skip_times):
            with self.subTest(time=f"{hour:02d}:{minute:02d}"):
                self.invocations_file.unlink(missing_ok=True)
                state_dir = self.root / f"state_trading_{index}"
                res = self._run_launcher(
                    now_epoch=_shanghai_epoch(2026, 12, 28, hour, minute, 0),
                    state_dir=state_dir,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual([item["kind"] for item in self._invocations()], ["list"])
                self.assertIn("AUTHOR_BACKFILL_SKIP reason=trading_hours", self._log_text())

        self.invocations_file.unlink(missing_ok=True)
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 28, 15, 31, 0),
            state_dir=self.root / "state_trading_allowed",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self._author_invocations()), 2)

    def test_report_peak_skips_and_weekend_off_hours_runs(self) -> None:
        for label, now_epoch in (
            ("morning_report", _shanghai_epoch(2026, 12, 28, 7, 30, 0)),
            ("evening_report", _shanghai_epoch(2026, 12, 28, 20, 0, 0)),
        ):
            with self.subTest(case=label):
                self.invocations_file.unlink(missing_ok=True)
                res = self._run_launcher(
                    now_epoch=now_epoch,
                    state_dir=self.root / f"state_{label}",
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(self._author_invocations(), [])
                self.assertIn("AUTHOR_BACKFILL_SKIP reason=report_peak", self._log_text())

        self.invocations_file.unlink(missing_ok=True)
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 26, 10, 30, 0),
            state_dir=self.root / "state_weekend",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self._author_invocations()), 2)

    def test_cooldown_persists_across_restarts(self) -> None:
        first = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
            state_dir=self.root / "state_cooldown",
        )
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(len(self._author_invocations()), 2)

        self.invocations_file.unlink(missing_ok=True)
        second = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 30, 0),
            state_dir=self.root / "state_cooldown",
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=cooldown", self._log_text())

    def test_rotation_limits_and_isolation_flags(self) -> None:
        state_dir = self.root / "state_rotation"
        for hour, minute in ((10, 0), (11, 1), (12, 2)):
            res = self._run_launcher(
                now_epoch=_shanghai_epoch(2026, 12, 27, hour, minute, 0),
                state_dir=state_dir,
            )
            self.assertEqual(res.returncode, 0, res.stderr)

        authors = [item["author"] for item in self._author_invocations()]
        self.assertEqual(authors, ["livermoerr", "alpha", "beta", "gamma", "livermoerr", "alpha"])
        first = self._author_invocations()[0]
        argv = first["argv"]
        assert isinstance(argv, list)
        self.assertIn("--sources", argv)
        self.assertEqual(argv[argv.index("--sources") + 1], "x-authors")
        self.assertEqual(argv[argv.index("--x-priority-authors") + 1], "livermoerr")
        self.assertEqual(argv[argv.index("--x-author-limit") + 1], "17")
        self.assertIn("--disable-longform", argv)
        self.assertIn("--disable-link-fetch", argv)
        self.assertIn("--disable-image-ocr", argv)
        self.assertIn("--no-report", argv)
        self.assertIn("--existing-schema", argv)
        self.assertEqual(first["env"]["FINAGENT_ENABLE_AUTHOR_SYNC"], "false")
        self.assertEqual(first["env"]["FINAGENT_ENABLE_LONGFORM"], "false")
        self.assertEqual(first["env"]["FINAGENT_X_CROSS_CHANNEL_DEDUP"], "true")
        self.assertIn("AUTHOR_BACKFILL_DONE scanned=2 authors=livermoerr,alpha failed=0 fetched=4 inserted=2 dedup_skipped=2", self._log_text())

    def test_empty_allowlist_and_disabled_switch_skip_safely(self) -> None:
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
            extra_env={"FINAGENT_AUTHOR_BACKFILL_LIST": ""},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=empty_allowlist", self._log_text())

        self.invocations_file.unlink(missing_ok=True)
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
            extra_env={"FINAGENT_ENABLE_OFFHOURS_AUTHOR_BACKFILL": "0"},
            state_dir=self.root / "state_disabled",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=disabled", self._log_text())

    def test_kaze_backend_skips_author_backfill(self) -> None:
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
            extra_env={"FINAGENT_X_BACKEND": "kaze"},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=unsupported_backend", self._log_text())

    def test_lock_busy_skips_without_crashing(self) -> None:
        state_dir = self.root / "state_lock"
        state_dir.mkdir(parents=True, exist_ok=True)
        lock_path = state_dir / "finagent-author-backfill.lock"
        with open(lock_path, "a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            res = self._run_launcher(
                now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
                state_dir=state_dir,
            )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=lock_busy", self._log_text())

    def test_failure_does_not_break_main_and_circuit_opens(self) -> None:
        state_dir = self.root / "state_circuit"
        times = (
            _shanghai_epoch(2026, 12, 27, 10, 0, 0),
            _shanghai_epoch(2026, 12, 27, 11, 1, 0),
            _shanghai_epoch(2026, 12, 27, 12, 2, 0),
        )
        for now_epoch in times:
            res = self._run_launcher(
                now_epoch=now_epoch,
                extra_env={
                    "TEST_FAIL_AUTHORS": "livermoerr",
                    "FINAGENT_AUTHOR_BACKFILL_LIST": "livermoerR",
                    "FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS": "1",
                },
                state_dir=state_dir,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("INGEST_DONE", self._log_text())
            self.assertIn("AUTHOR_BACKFILL_AUTHOR_FAILED author=livermoerr", self._log_text())
        state = json.loads((state_dir / "finagent-author-backfill-state.json").read_text(encoding="utf-8"))
        self.assertEqual(state["consecutive_failures"], 3)
        self.assertGreater(state["circuit_open_until_epoch"], times[-1])

        self.invocations_file.unlink(missing_ok=True)
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 13, 3, 0),
            extra_env={
                "TEST_FAIL_AUTHORS": "livermoerr",
                "FINAGENT_AUTHOR_BACKFILL_LIST": "livermoerR",
                "FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS": "1",
            },
            state_dir=state_dir,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._author_invocations(), [])
        self.assertIn("AUTHOR_BACKFILL_SKIP reason=circuit_open", self._log_text())

    def test_author_timeout_is_bounded_and_non_fatal(self) -> None:
        res = self._run_launcher(
            now_epoch=_shanghai_epoch(2026, 12, 27, 10, 0, 0),
            extra_env={
                "FINAGENT_AUTHOR_BACKFILL_TIMEOUT_SEC": "1",
                "TEST_SLEEP_AUTHORS": "2",
                "FINAGENT_AUTHOR_BACKFILL_MAX_AUTHORS": "1",
            },
            state_dir=self.root / "state_timeout",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("INGEST_DONE", self._log_text())
        self.assertIn("AUTHOR_BACKFILL_AUTHOR_FAILED author=livermoerr error=timeout", self._log_text())
        self.assertIn("AUTHOR_BACKFILL_DONE scanned=1", self._log_text())

    def test_repeated_author_posts_are_idempotent_in_real_pipeline(self) -> None:
        fake_twitter = self.root / "fake_twitter"
        fake_twitter.write_text(
            f"#!{sys.executable}\n"
            "import json, sys\n"
            "from datetime import datetime, timezone\n"
            "row = {\n"
            "    'id': '990001',\n"
            "    'text': '半导体设备 订单更新 test post',\n"
            "    'createdAtISO': datetime.now(timezone.utc).isoformat(),\n"
            "    'author': {'id': '1', 'screenName': 'livermoerR', 'name': 'livermoer'},\n"
            "    'metrics': {'likes': 1},\n"
            "    'media': [], 'urls': [],\n"
            "}\n"
            "print(json.dumps({'ok': True, 'data': [row]}))\n",
            encoding="utf-8",
        )
        fake_twitter.chmod(0o700)
        db_path = self.root / "dedup.db"
        env = {
            **os.environ,
            "HOME": str(self.root),
            "FINAGENT_DB_PATH": str(db_path),
            "FINAGENT_REPORT_DIR": str(self.root / "reports"),
            "FINAGENT_FEEDBACK_WEIGHTS_PATH": str(self.root / "weights.json"),
            "FINAGENT_BACKEND_HEALTH_PATH": str(self.root / "health.json"),
            "FINAGENT_TWITTERCLI_BIN": str(fake_twitter),
            "FINAGENT_ENABLE_AUTHOR_SYNC": "false",
            "FINAGENT_ENABLE_LONGFORM": "false",
            "FINAGENT_ENABLE_ENTITY_EXTRACTION": "false",
        }
        cmd = [
            sys.executable,
            str(RUNNER),
            "--sources",
            "x-authors",
            "--x-priority-authors",
            "livermoerR",
            "--x-backend",
            "twittercli",
            "--mode",
            "intraday",
            "--no-report",
            "--disable-longform",
            "--disable-link-fetch",
            "--disable-image-ocr",
            "--disable-feedback-calibration",
        ]
        first = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=30, check=False)
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        self.assertIn("fetched=1 inserted=1", first.stdout)
        second = subprocess.run(
            [*cmd, "--existing-schema"],
            env=env,
            text=True,
            capture_output=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        self.assertIn("fetched=1 inserted=0", second.stdout)
        with sqlite3.connect(db_path) as conn:
            count = conn.execute("SELECT COUNT(*) FROM raw_events").fetchone()[0]
            inserted = [
                row[0]
                for row in conn.execute(
                    "SELECT inserted_raw_count FROM ingestion_runs ORDER BY id"
                ).fetchall()
            ]
        self.assertEqual(count, 1)
        self.assertEqual(inserted, [1, 0])


if __name__ == "__main__":
    unittest.main()
