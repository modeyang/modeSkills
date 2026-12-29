"""Offline unit tests for build_sector_panel.py date guards, sync hints, and panel assembly."""

from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build_sector_panel.py"
SPEC = importlib.util.spec_from_file_location("build_sector_panel", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
bsp = importlib.util.module_from_spec(SPEC)
sys.modules["build_sector_panel"] = bsp
SPEC.loader.exec_module(bsp)


def _sh(year: int, month: int, day: int, hour: int = 16, minute: int = 0) -> dt.datetime:
    return dt.datetime(year, month, day, hour, minute, tzinfo=bsp.SH)


class BuildSectorPanelTests(unittest.TestCase):
    def test_stale_local_qfq_fails_hard_with_actionable_data_sync_guidance(self) -> None:
        """Regression for issue #215: stale v_daily_qfq must fail closed and cite `data sync`."""
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                bsp,
                "_run_hithink",
                return_value={"ok": True, "data": [{"latest_date": "2026-11-13"}]},
            ) as mocked:
                with self.assertRaises(RuntimeError) as ctx:
                    bsp._stock_history(dt.date(2026, 12, 25), Path(tmp))

        message = str(ctx.exception)
        self.assertIn("local qfq bars end at 2026-11-13; expected 2026-12-25 before scanning", message)
        self.assertIn("hithink-finance data sync --format json", message)
        self.assertIn("not `db sync`", message)
        self.assertIn("SELECT MAX(date) AS latest_date", message)
        self.assertIn("com.mode.market-sync", message)
        # Must not export stale bars when MAX(date) lags as_of.
        self.assertEqual(mocked.call_count, 1)

    def test_null_or_empty_local_qfq_reports_unknown_with_sync_guidance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                bsp,
                "_run_hithink",
                return_value={"ok": True, "data": [{"latest_date": None}]},
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    bsp._stock_history(dt.date(2026, 12, 25), Path(tmp))

        message = str(ctx.exception)
        self.assertIn("local qfq bars end at unknown; expected 2026-12-25 before scanning", message)
        self.assertIn("hithink-finance data sync --format json", message)

    def test_local_qfq_ahead_of_as_of_also_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                bsp,
                "_run_hithink",
                return_value={"ok": True, "data": [{"latest_date": "2026-12-28"}]},
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    bsp._stock_history(dt.date(2026, 12, 25), Path(tmp))

        message = str(ctx.exception)
        self.assertIn("local qfq bars end at 2026-12-28; expected 2026-12-25 before scanning", message)
        self.assertIn("--as-of 2026-12-28", message)

    def test_validate_as_of_allows_weekend_latest_completed_session_and_blocks_older_or_future_dates(self) -> None:
        calendar_payload = {
            "ok": True,
            "data": {
                "item": [
                    {"date": "20261223"},
                    {"date": "20261224"},
                    {"date": "20261225"},
                    {"date": "20261228"},
                ]
            },
        }
        sunday = _sh(2026, 12, 27, 2, 10)
        monday_pre_close = _sh(2026, 12, 28, 10, 30)
        monday_post_close = _sh(2026, 12, 28, 15, 30)

        with mock.patch.object(bsp, "_run_hithink", return_value=calendar_payload) as mocked:
            # Same-day trading session check does not even need a calendar round-trip.
            bsp._validate_as_of(dt.date(2026, 12, 25), _sh(2026, 12, 25, 16, 0))
            self.assertEqual(mocked.call_count, 0)

            # Weekend post-market review of Friday's close is allowed.
            bsp._validate_as_of(dt.date(2026, 12, 25), sunday)
            # Pre-close on Monday still treats Friday as the latest completed session.
            bsp._validate_as_of(dt.date(2026, 12, 25), monday_pre_close)

            # Older historical session on Sunday is rejected (no survivorship-biased backtest).
            with self.assertRaises(RuntimeError) as old_ctx:
                bsp._validate_as_of(dt.date(2026, 12, 24), sunday)
            self.assertIn("latest completed session (2026-12-25)", str(old_ctx.exception))

            # Once Monday closes, Friday becomes historical and is rejected.
            with self.assertRaises(RuntimeError) as monday_ctx:
                bsp._validate_as_of(dt.date(2026, 12, 25), monday_post_close)
            self.assertIn("latest completed session (2026-12-28)", str(monday_ctx.exception))

            # Future date is rejected immediately.
            with self.assertRaises(RuntimeError) as future_ctx:
                bsp._validate_as_of(dt.date(2026, 12, 28), sunday)
            self.assertIn("cannot be in the future", str(future_ctx.exception))

    def test_build_on_weekend_writes_panel_and_reuses_same_day_caches(self) -> None:
        as_of = dt.date(2026, 12, 25)
        sunday_now = _sh(2026, 12, 27, 9, 0)
        bar_ms = bsp._ms(as_of)
        calls: list[tuple[str, ...]] = []

        def fake_hithink(*args: str) -> dict[str, Any]:
            calls.append(args)
            if args[:2] == ("market", "calendar"):
                return {"ok": True, "data": {"item": [{"date": "20261224"}, {"date": "20261225"}]}}
            if args[:2] == ("index", "catalog"):
                tag = args[3]
                code = "881101.TI" if tag == "industry" else "885001.TI"
                return {"ok": True, "data": {"item": [{"thscode": code, "name": f"测试{tag}"}]}}
            if args[:2] == ("index", "constituents"):
                return {"ok": True, "data": {"item": [{"thscode": "000001.SZ", "name": "测试股"}]}}
            if args[:2] == ("index", "history"):
                return {"ok": True, "data": {"item": [{"date_ms": bar_ms, "close_price": 1234.5}]}}
            if args[:2] == ("db", "query"):
                return {"ok": True, "data": [{"latest_date": "2026-12-25"}]}
            if args[:2] == ("db", "export"):
                out_idx = args.index("--output") + 1
                Path(args[out_idx]).write_text("thscode,date,close\n000001.SZ,2026-12-25,12.34\n", encoding="utf-8")
                return {"ok": True, "data": {"rows": 1}}
            raise AssertionError(f"unexpected hithink call: {args}")

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            out_first = Path(tmp) / "panel1.json"
            out_second = Path(tmp) / "panel2.json"
            with mock.patch.object(bsp, "_now", return_value=sunday_now), mock.patch.object(
                bsp, "_run_hithink", side_effect=fake_hithink
            ):
                prov1 = bsp.build(as_of, out_first, cache_dir, refresh=False, workers=2)
                prov2 = bsp.build(as_of, out_second, cache_dir, refresh=False, workers=2)

            payload = json.loads(out_first.read_text(encoding="utf-8"))
            self.assertEqual(payload["as_of"], "2026-12-25")
            self.assertEqual(payload["ma20_scope"], "ths_industry_l2_90")
            self.assertEqual(payload["provenance"]["ma20_scope"], "ths_industry_l2_90")
            self.assertEqual(payload["provenance"]["industry_catalog"]["ma20_scope"], "ths_industry_l2_90")
            self.assertEqual(payload["sectors"][0]["members"][0]["bars"], [{"date": "2026-12-25", "close": 12.34}])
            self.assertFalse(prov1["industry_catalog"]["cache_hit"])
            self.assertEqual(prov1["membership"]["cache_hits"], 0)
            # Second run on the same Sunday must hit both catalog and constituent caches.
            self.assertTrue(prov2["industry_catalog"]["cache_hit"])
            self.assertEqual(prov2["membership"]["cache_hits"], 1)

    def test_duckdb_lock_granularity_only_locks_db_and_data_subcommands(self) -> None:
        self.assertTrue(bsp._needs_duckdb_lock(("db", "query", "--sql", "SELECT 1")))
        self.assertTrue(bsp._needs_duckdb_lock(("db", "export", "--sql", "SELECT 1")))
        self.assertTrue(bsp._needs_duckdb_lock(("data", "sync")))
        self.assertFalse(bsp._needs_duckdb_lock(("index", "catalog", "--tag", "industry")))
        self.assertFalse(bsp._needs_duckdb_lock(("index", "constituents", "--thscode", "881101.TI")))
        self.assertFalse(bsp._needs_duckdb_lock(("index", "history", "--thscode", "883957.TI")))
        self.assertFalse(bsp._needs_duckdb_lock(("market", "calendar")))
        self.assertFalse(bsp._needs_duckdb_lock(("special", "limit-up-pool")))

    def test_cli_exit_code_2_and_stderr_message_when_qfq_lags(self) -> None:
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "panel.json"
            with (
                mock.patch.object(bsp, "_now", return_value=_sh(2026, 12, 25, 16, 0)),
                mock.patch.object(
                    bsp,
                    "_run_hithink",
                    side_effect=[
                        {"ok": True, "data": {"item": [{"thscode": "881101.TI", "name": "测试行业"}]}},
                        {"ok": True, "data": {"item": [{"thscode": "885001.TI", "name": "测试概念"}]}},
                        {"ok": True, "data": {"item": [{"thscode": "000001.SZ", "name": "测试股"}]}},
                        {"ok": True, "data": {"item": [{"date_ms": bsp._ms(dt.date(2026, 12, 25)), "close_price": 100.0}]}},
                        {"ok": True, "data": {"item": [{"date_ms": bsp._ms(dt.date(2026, 12, 25)), "close_price": 90.0}]}},
                        {"ok": True, "data": [{"latest_date": "2026-11-13"}]},
                    ],
                ),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "build_sector_panel.py",
                        "--as-of",
                        "2026-12-25",
                        "--output",
                        str(out_path),
                        "--cache-dir",
                        str(Path(tmp) / "cache"),
                        "--workers",
                        "1",
                    ],
                ),
                contextlib.redirect_stderr(stderr),
            ):
                rc = bsp.main()

        self.assertEqual(rc, 2)
        err_text = stderr.getvalue()
        self.assertIn("sector panel build failed: local qfq bars end at 2026-11-13; expected 2026-12-25 before scanning", err_text)
        self.assertIn("hithink-finance data sync --format json", err_text)
        self.assertIn('"sync_attempted": false', err_text)
        self.assertIn('"local_latest_date": "2026-11-13"', err_text)
        self.assertIn('"expected_as_of": "2026-12-25"', err_text)

    def test_auto_sync_refreshes_stale_qfq_and_still_fails_when_sync_cannot_catch_up(self) -> None:
        as_of = dt.date(2026, 12, 25)
        phase = {"latest": "2026-11-13"}
        calls: list[str] = []

        def fake_hithink(*args: str) -> dict[str, Any]:
            if args[:2] == ("db", "query"):
                return {"ok": True, "data": [{"latest_date": phase["latest"]}]}
            if args[:2] == ("db", "export"):
                Path(args[args.index("--output") + 1]).write_text(
                    "thscode,date,close\n000001.SZ,2026-12-25,10.0\n",
                    encoding="utf-8",
                )
                return {"ok": True, "data": {"rows": 1}}
            raise AssertionError(args)

        def runner(cmd: str) -> int:
            calls.append(cmd)
            phase["latest"] = "2026-12-25"
            return 0

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(bsp, "_run_hithink", side_effect=fake_hithink), mock.patch.object(
                bsp, "_duckdb_file_lock", side_effect=lambda: contextlib.nullcontext(Path(tmp) / "lock")
            ):
                history, count = bsp._stock_history(
                    as_of,
                    Path(tmp),
                    auto_sync=True,
                    sync_cmd="hithink-finance data sync --format json",
                    sync_runner=runner,
                )
        self.assertEqual(calls, ["hithink-finance data sync --format json"])
        self.assertEqual(count, 1)
        self.assertEqual(history["000001.SZ"][0]["date"], "2026-12-25")

        phase["latest"] = "2026-11-13"
        calls.clear()

        def stuck(cmd: str) -> int:
            calls.append(cmd)
            return 0

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(bsp, "_run_hithink", side_effect=fake_hithink), mock.patch.object(
                bsp, "_duckdb_file_lock", side_effect=lambda: contextlib.nullcontext(Path(tmp) / "lock")
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    bsp._stock_history(
                        as_of,
                        Path(tmp),
                        auto_sync=True,
                        sync_runner=stuck,
                    )
        self.assertTrue(calls)
        self.assertIn('"sync_attempted": true', str(ctx.exception))
        self.assertIn("local qfq bars end at 2026-11-13", str(ctx.exception))

        def should_not_run(cmd: str) -> int:
            raise AssertionError(cmd)

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                bsp, "_run_hithink", return_value={"ok": True, "data": [{"latest_date": "2026-12-28"}]}
            ), mock.patch.object(bsp, "_duckdb_file_lock", side_effect=should_not_run):
                with self.assertRaises(RuntimeError) as ahead:
                    bsp._stock_history(as_of, Path(tmp), auto_sync=True, sync_runner=should_not_run)
        self.assertIn("local qfq bars end at 2026-12-28", str(ahead.exception))
        self.assertNotIn("sync_attempted", str(ahead.exception))


if __name__ == "__main__":
    unittest.main()
