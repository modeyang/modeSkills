"""Offline unit tests for runtime_private_holdings.py (pure synthetic data)."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_private_holdings as rph  # noqa: E402


class RuntimePrivateHoldingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.db_path = self.root / "synth_portfolio.sqlite"
        self.runtime_dir = self.root / "runtime"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _seed_db(self, *, complete: bool = True) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots ("
                "run_id INTEGER PRIMARY KEY, account TEXT, date TEXT, source_time TEXT, payload TEXT)"
            )
            payload = {
                "account_id": "synth_acct_99",
                "date": "2026-12-22",
                "source_time": "2026-12-22T15:05:00+08:00",
                "provenance": "observed",
                "date_confirmed": complete,
                "completeness": "complete" if complete else "partial",
                "positions": [
                    {"code": "600519", "name": "样本龙头A", "quantity": "100", "price": "100.0", "cost": "95.0", "value": "10000.0"},
                    {"code": "300750", "name": "样本成长B", "quantity": "100", "price": "50.0", "cost": "52.0", "value": "5000.0"},
                ],
            }
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (1, 'synth_acct_99', '2026-12-22', '2026-12-22T15:05:00+08:00', ?)",
                (json.dumps(payload),),
            )
            conn.commit()

    def test_private_view_computes_alerts_omits_vwap_and_forces_limitations(self) -> None:
        self._seed_db(complete=True)

        def mock_quotes(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            self.assertEqual(tx_symbols, ["sh600519", "sz300750"])
            return {
                "600519.SH": {
                    "name": "样本龙头A",
                    "cur": 103.5,
                    "prev": 100.0,
                    "open": 101.0,
                    "high": 107.0,
                    "low": 100.5,
                    "pct": 3.5,
                    "turn": 6.2,
                },
                "300750.SZ": {
                    "name": "样本成长B",
                    "cur": 49.0,
                    "prev": 50.0,
                    "open": 50.0,
                    "high": 50.2,
                    "low": 48.8,
                    "pct": -2.0,
                    "turn": 2.1,
                },
            }

        def mock_history(thscode: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
            return [{"date_ms": i, "close_price": 100.0 + i} for i in range(25)]

        res = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            refresh_ma=True,
            quote_fetcher=mock_quotes,
            history_fetcher=mock_history,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["snapshot_status"], "previous_known")
        self.assertTrue(res["cash_unavailable"])
        self.assertEqual(res["limitations"], rph.FORCED_LIMITATIONS)
        self.assertNotIn("account_id", json.dumps(res, ensure_ascii=False))
        self.assertNotIn('"vwap"', json.dumps(res, ensure_ascii=False).lower())

        p0 = res["positions"][0]
        self.assertEqual(p0["thscode"], "600519.SH")
        self.assertTrue(p0["flags"]["concentration_alert"])
        self.assertEqual(p0["turnover_track"], "active")
        self.assertTrue(p0["flags"]["drawdown_alert"])
        self.assertTrue(p0["flags"]["pct_move_alert"])
        self.assertAlmostEqual(p0["t1_cost_est_pnl"], 850.0)
        self.assertIsNotNone(p0["ma"]["ma20"])

        p1 = res["positions"][1]
        self.assertEqual(p1["turnover_track"], "trend")
        self.assertFalse(p1["flags"]["concentration_alert"])

        ma_file = self.runtime_dir / "ma_cache_2026-12-23.json"
        self.assertTrue(ma_file.is_file())
        self.assertEqual(stat.S_IMODE(ma_file.stat().st_mode), 0o600)

    def test_unverified_holdings_reports_gap_never_empty_portfolio_ok(self) -> None:
        self._seed_db(complete=False)
        res = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(res["status"], "unverified")
        self.assertEqual(res["snapshot_status"], "previous_known")
        self.assertTrue(res["cash_unavailable"])
        self.assertTrue(any("holdings_unverified_or_unavailable" in g for g in res["gaps"]))


if __name__ == "__main__":
    unittest.main()
