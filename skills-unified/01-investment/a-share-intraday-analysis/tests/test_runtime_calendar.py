"""Offline unit tests for runtime_calendar.py."""
from __future__ import annotations

import datetime as dt
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_calendar as rc  # noqa: E402


class RuntimeCalendarTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime_dir = Path(self._tmp.name) / "modebot-intraday"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write_synthetic_cache(self, year: int, dates_iso: list[str]) -> Path:
        path = self.runtime_dir / f"calendar_{year}.json"
        payload = {
            "schema_version": 1,
            "year": year,
            "fetched_at": f"{year}-01-02T08:00:00+08:00",
            "source": "synthetic",
            "dates_iso": dates_iso,
            "dates_compact": [d.replace("-", "") for d in dates_iso],
            "count": len(dates_iso),
        }
        rc.atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return path

    def test_zero_network_precheck_trading_and_non_trading_day(self) -> None:
        cache_path = self._write_synthetic_cache(2026, ["2026-12-23", "2026-12-24"])
        self.assertEqual(stat.S_IMODE(self.runtime_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(cache_path.stat().st_mode), 0o600)

        def fail_if_called(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            raise AssertionError(f"network should not be called when cache hits: {argv}")

        code_hit, res_hit = rc.check_trading_day(
            "2026-12-23", runtime_dir=self.runtime_dir, runner=fail_if_called
        )
        self.assertEqual(code_hit, 0)
        self.assertTrue(res_hit["is_trading_day"])
        self.assertFalse(res_hit["refreshed"])

        code_off, res_off = rc.check_trading_day(
            "2026-12-26", runtime_dir=self.runtime_dir, runner=fail_if_called
        )
        self.assertEqual(code_off, 1)
        self.assertFalse(res_off["is_trading_day"])
        self.assertEqual(res_off["status"], "non_trading_day")

    def test_missing_cache_offline_returns_exit_code_2(self) -> None:
        calls = 0

        def offline_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            nonlocal calls
            calls += 1
            return subprocess.CompletedProcess(argv, 1, "", '{"ok": false, "error": "network down"}')

        code, res = rc.check_trading_day(
            "2026-12-23", runtime_dir=self.runtime_dir, runner=offline_runner
        )
        self.assertEqual(code, 2)
        self.assertEqual(res["status"], "calendar_unavailable")
        self.assertIsNone(res["is_trading_day"])
        self.assertEqual(calls, 1, "should attempt exactly one network refresh before failing with 2")

    def test_missing_cache_refreshes_once_and_persists_atomically(self) -> None:
        def ok_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            payload = {
                "ok": True,
                "data": {"item": [{"date": "20261223"}, {"date": "20261224"}]},
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        code, res = rc.check_trading_day(
            dt.date(2026, 12, 23),
            runtime_dir=self.runtime_dir,
            runner=ok_runner,
        )
        self.assertEqual(code, 0)
        self.assertTrue(res["refreshed"])
        cache_file = self.runtime_dir / "calendar_2026.json"
        self.assertTrue(cache_file.is_file())
        self.assertEqual(stat.S_IMODE(cache_file.stat().st_mode), 0o600)
        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["dates_iso"], ["2026-12-23", "2026-12-24"])
        self.assertEqual(saved["dates_compact"], ["20261223", "20261224"])

    def test_refuses_runtime_dir_inside_git_repository(self) -> None:
        with self.assertRaises(ValueError):
            rc.resolve_runtime_dir(SKILL_DIR / "user-data")


if __name__ == "__main__":
    unittest.main()
