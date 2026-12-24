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

    def _write_synthetic_cache(
        self,
        year: int,
        dates_iso: list[str],
        *,
        fetched_at: str | None = None,
        rolling_dates_iso: list[str] | None = None,
        include_rolling: bool = True,
    ) -> Path:
        path = self.runtime_dir / f"calendar_{year}.json"
        rolling = rolling_dates_iso if rolling_dates_iso is not None else list(dates_iso)
        payload: dict[str, object] = {
            "schema_version": 2 if include_rolling else 1,
            "year": year,
            "fetched_at": fetched_at or f"{year}-12-26T08:00:00+08:00",
            "source": "synthetic",
            "dates_iso": dates_iso,
            "dates_compact": [d.replace("-", "") for d in dates_iso],
            "count": len(dates_iso),
        }
        if include_rolling:
            payload["rolling_dates_iso"] = rolling
            payload["rolling_dates_compact"] = [d.replace("-", "") for d in rolling]
            payload["rolling_count"] = len(rolling)
        rc.atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return path

    def test_zero_network_precheck_trading_and_non_trading_day(self) -> None:
        cache_path = self._write_synthetic_cache(
            2026,
            ["2026-12-22", "2026-12-23", "2026-12-24"],
            fetched_at="2026-12-26T08:00:00+08:00",
        )
        self.assertEqual(stat.S_IMODE(self.runtime_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(cache_path.stat().st_mode), 0o600)

        def fail_if_called(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            raise AssertionError(f"network should not be called when cache hits: {argv}")

        code_hit, res_hit = rc.check_trading_day(
            "2026-12-24", runtime_dir=self.runtime_dir, runner=fail_if_called
        )
        self.assertEqual(code_hit, 0)
        self.assertTrue(res_hit["is_trading_day"])
        self.assertFalse(res_hit["refreshed"])
        self.assertEqual(res_hit["prev_trade_date"], "2026-12-23")
        self.assertEqual(res_hit["prev2_trade_date"], "2026-12-22")

        code_off, res_off = rc.check_trading_day(
            "2026-12-26", runtime_dir=self.runtime_dir, runner=fail_if_called
        )
        self.assertEqual(code_off, 1)
        self.assertFalse(res_off["is_trading_day"])
        self.assertEqual(res_off["status"], "non_trading_day")
        self.assertFalse(res_off["refreshed"])
        self.assertEqual(res_off["prev_trade_date"], "2026-12-24")
        self.assertEqual(res_off["prev2_trade_date"], "2026-12-23")

    def test_stale_cache_auto_refreshes_for_next_trading_day(self) -> None:
        """Lagging cache (max=2026-12-23, fetched_at=2026-12-23) must refresh when checking 2026-12-24."""
        self._write_synthetic_cache(
            2026,
            ["2026-12-22", "2026-12-23"],
            fetched_at="2026-12-23T21:00:00+08:00",
        )
        calls = 0

        def ok_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            nonlocal calls
            calls += 1
            payload = {
                "ok": True,
                "data": {
                    "item": [
                        {"date": "20261222"},
                        {"date": "20261223"},
                        {"date": "20261224"},
                    ]
                },
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        code, res = rc.check_trading_day(
            "2026-12-24",
            runtime_dir=self.runtime_dir,
            runner=ok_runner,
            now=dt.datetime(2026, 12, 24, 7, 15, tzinfo=rc.SHANGHAI),
        )
        self.assertEqual(calls, 1)
        self.assertEqual(code, 0)
        self.assertTrue(res["is_trading_day"])
        self.assertTrue(res["refreshed"])
        self.assertEqual(res["prev_trade_date"], "2026-12-23")
        self.assertEqual(res["prev2_trade_date"], "2026-12-22")

    def test_cross_year_first_week_without_new_year_dates_does_not_fail(self) -> None:
        """Checking 2027-01-02 before any 2027 trading day must not raise and must resolve Dec 2026 prev dates."""
        def ok_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            payload = {
                "ok": True,
                "data": {
                    "item": [
                        {"date": "20261229"},
                        {"date": "20261230"},
                        {"date": "20261231"},
                    ]
                },
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        code, res = rc.check_trading_day(
            "2027-01-02",
            runtime_dir=self.runtime_dir,
            runner=ok_runner,
            now=dt.datetime(2027, 1, 2, 8, 0, tzinfo=rc.SHANGHAI),
        )
        self.assertEqual(code, 1)
        self.assertFalse(res["is_trading_day"])
        self.assertEqual(res["status"], "non_trading_day")
        self.assertTrue(res["refreshed"])
        self.assertEqual(res["prev_trade_date"], "2026-12-31")
        self.assertEqual(res["prev2_trade_date"], "2026-12-30")

        saved = json.loads((self.runtime_dir / "calendar_2027.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["dates_iso"], [])
        self.assertEqual(saved["count"], 0)
        self.assertEqual(saved["rolling_dates_iso"], ["2026-12-29", "2026-12-30", "2026-12-31"])

        # Subsequent check on the same day must hit cache with zero network calls.
        def fail_if_called(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            raise AssertionError("same-day cross-year check should hit fresh cache")

        code2, res2 = rc.check_trading_day(
            "2027-01-02",
            runtime_dir=self.runtime_dir,
            runner=fail_if_called,
            now=dt.datetime(2027, 1, 2, 9, 0, tzinfo=rc.SHANGHAI),
        )
        self.assertEqual(code2, 1)
        self.assertFalse(res2["refreshed"])
        self.assertEqual(res2["prev_trade_date"], "2026-12-31")
        self.assertEqual(res2["prev2_trade_date"], "2026-12-30")

    def test_no_refresh_flag_keeps_offline_behavior(self) -> None:
        def fail_if_called(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            raise AssertionError("network must not be called when allow_refresh=False")

        # Missing cache + allow_refresh=False -> exit 2
        code_missing, res_missing = rc.check_trading_day(
            "2026-12-24",
            runtime_dir=self.runtime_dir,
            runner=fail_if_called,
            allow_refresh=False,
        )
        self.assertEqual(code_missing, 2)
        self.assertEqual(res_missing["status"], "calendar_unavailable")
        self.assertFalse(res_missing["refreshed"])

        # Stale cache + allow_refresh=False -> uses existing cache without network call
        self._write_synthetic_cache(
            2026,
            ["2026-12-22", "2026-12-23"],
            fetched_at="2026-12-23T21:00:00+08:00",
        )
        code_stale, res_stale = rc.check_trading_day(
            "2026-12-24",
            runtime_dir=self.runtime_dir,
            runner=fail_if_called,
            allow_refresh=False,
        )
        self.assertEqual(code_stale, 1)
        self.assertFalse(res_stale["is_trading_day"])
        self.assertFalse(res_stale["refreshed"])
        self.assertEqual(res_stale["prev_trade_date"], "2026-12-23")
        self.assertEqual(res_stale["prev2_trade_date"], "2026-12-22")

    def test_legacy_cache_missing_rolling_dates_auto_refreshes(self) -> None:
        """Legacy v1 cache without rolling_dates_iso must auto-refresh when allow_refresh=True."""
        self._write_synthetic_cache(
            2026,
            ["2026-12-22", "2026-12-23", "2026-12-24"],
            fetched_at="2026-12-24T08:00:00+08:00",
            include_rolling=False,
        )
        calls = 0

        def ok_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            nonlocal calls
            calls += 1
            payload = {
                "ok": True,
                "data": {
                    "item": [
                        {"date": "20251231"},
                        {"date": "20261222"},
                        {"date": "20261223"},
                        {"date": "20261224"},
                    ]
                },
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        code, res = rc.check_trading_day(
            "2026-12-24",
            runtime_dir=self.runtime_dir,
            runner=ok_runner,
            now=dt.datetime(2026, 12, 24, 9, 0, tzinfo=rc.SHANGHAI),
        )
        self.assertEqual(calls, 1)
        self.assertEqual(code, 0)
        self.assertTrue(res["is_trading_day"])
        self.assertTrue(res["refreshed"])
        saved = json.loads((self.runtime_dir / "calendar_2026.json").read_text(encoding="utf-8"))
        self.assertEqual(
            saved["rolling_dates_iso"],
            ["2025-12-31", "2026-12-22", "2026-12-23", "2026-12-24"],
        )
        self.assertEqual(saved["dates_iso"], ["2026-12-22", "2026-12-23", "2026-12-24"])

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
                "data": {"item": [{"date": "20251231"}, {"date": "20261223"}, {"date": "20261224"}]},
            }
            return subprocess.CompletedProcess(argv, 0, json.dumps(payload), "")

        code, res = rc.check_trading_day(
            dt.date(2026, 12, 23),
            runtime_dir=self.runtime_dir,
            runner=ok_runner,
        )
        self.assertEqual(code, 0)
        self.assertTrue(res["refreshed"])
        self.assertEqual(res["prev_trade_date"], "2025-12-31")
        self.assertIsNone(res["prev2_trade_date"])
        cache_file = self.runtime_dir / "calendar_2026.json"
        self.assertTrue(cache_file.is_file())
        self.assertEqual(stat.S_IMODE(cache_file.stat().st_mode), 0o600)
        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["rolling_dates_iso"], ["2025-12-31", "2026-12-23", "2026-12-24"])
        self.assertEqual(saved["dates_iso"], ["2026-12-23", "2026-12-24"])
        self.assertEqual(saved["dates_compact"], ["20261223", "20261224"])

    def test_refuses_runtime_dir_inside_git_repository(self) -> None:
        with self.assertRaises(ValueError):
            rc.resolve_runtime_dir(SKILL_DIR / "user-data")


if __name__ == "__main__":
    unittest.main()
