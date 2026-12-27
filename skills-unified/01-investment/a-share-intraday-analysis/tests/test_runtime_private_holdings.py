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

    def test_red_light_4_intraday_silent_and_prepost_targeted_alerts(self) -> None:
        """Hard red-light #4: intraday emits zero quadrant/style noise; prepost targets high-beta & deterioration."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots ("
                "run_id INTEGER PRIMARY KEY, account TEXT, date TEXT, source_time TEXT, payload TEXT)"
            )
            payload = {
                "account_id": "synth_acct_b1",
                "date": "2026-12-25",
                "source_time": "2026-12-25T15:05:00+08:00",
                "provenance": "observed",
                "date_confirmed": True,
                "completeness": "complete",
                "positions": [
                    {"code": "300750", "name": "样本双创A", "quantity": "100", "price": "200.0", "cost": "190.0", "value": "20000.0"},
                    {"code": "600519", "name": "样本大盘B", "quantity": "100", "price": "150.0", "cost": "148.0", "value": "15000.0"},
                    {"code": "601398", "name": "样本活跃主板C", "quantity": "1000", "price": "10.0", "cost": "9.8", "value": "10000.0"},
                    {"code": "688981", "name": "样本科创D", "quantity": "100", "price": "80.0", "cost": "82.0", "value": "8000.0"},
                ],
            }
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (1, 'synth_acct_b1', '2026-12-25', '2026-12-25T15:05:00+08:00', ?)",
                (json.dumps(payload),),
            )
            conn.commit()

        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        regime_file = self.runtime_dir / "regime_context_2026-12-25.json"
        regime_file.write_text(
            json.dumps({
                "schema_version": 1,
                "applicable_session": "close_only",
                "as_of_trade_date": "2026-12-25",
                "style_regime": {"personal_style_fit": "headwind"},
                "market_tags": {"microcap_stampede_risk": True},
            }),
            encoding="utf-8",
        )

        def mock_quotes(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            return {
                "300750.SZ": {"name": "样本双创A", "cur": 198.0, "prev": 200.0, "open": 200.0, "high": 201.0, "low": 197.0, "pct": -1.0, "turn": 2.2},
                "600519.SH": {"name": "样本大盘B", "cur": 151.0, "prev": 150.0, "open": 150.0, "high": 151.5, "low": 149.8, "pct": 0.67, "turn": 1.4},
                "601398.SH": {"name": "样本活跃主板C", "cur": 10.1, "prev": 10.0, "open": 10.0, "high": 10.2, "low": 9.9, "pct": 1.0, "turn": 7.5},
                "688981.SH": {"name": "样本科创D", "cur": 79.0, "prev": 80.0, "open": 80.0, "high": 80.5, "low": 78.8, "pct": -1.25, "turn": 3.0},
            }

        # 1) Intraday mode must stay completely silent on quadrant / regime overlays.
        def _must_not_call(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("intraday mode must not invoke stock-boards or quadrant")

        res_intraday = rph.build_private_holdings_view(
            mode="intraday",
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            quote_fetcher=mock_quotes,
            stock_boards_fetcher=_must_not_call,
            quadrant_fetcher=_must_not_call,
            now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=rph.SHANGHAI),
        )
        raw_intraday = json.dumps(res_intraday, ensure_ascii=False).lower()
        self.assertNotIn("quadrant", raw_intraday)
        self.assertNotIn("style_headwind_alert", raw_intraday)
        self.assertNotIn("regime_context_summary", raw_intraday)
        self.assertEqual(res_intraday["snapshot_status"], "previous_known")
        self.assertTrue(res_intraday["cash_unavailable"])

        # 2) Prepost mode performs targeted alerts and strict unverified gating.
        sent_codes: list[str] = []

        def mock_stock_boards(code: str) -> dict[str, Any]:
            sent_codes.append(code)
            if code == "300750.SZ":
                return {
                    "partial": False,
                    "membership_refreshing": False,
                    "industry": [
                        {"code": "881281.TI", "name": "电池"},
                        {"code": "884309.TI", "name": "锂电池"},
                    ],
                }
            if code == "600519.SH":
                return {
                    "partial": False,
                    "industry": [{"code": "881173.TI", "name": "白酒"}],
                }
            if code == "601398.SH":
                return {
                    "partial": True,
                    "industry": [{"code": "881155.TI", "name": "银行"}],
                }
            if code == "688981.SH":
                return {
                    "partial": False,
                    "industry": [{"code": "881121.TI", "name": "半导体"}],
                }
            return {"error_category": "membership_cache_warming", "http_status": 503}

        def mock_quadrant() -> dict[str, Any]:
            return {
                "as_of": "2026-12-25",
                "rows": [
                    {
                        "code": "881281.TI",
                        "name": "电池",
                        "points": [
                            {"date": "2026-12-24", "quadrant": "strong_improving"},
                            {"date": "2026-12-25", "quadrant": "strong_weakening"},
                        ],
                    },
                    {
                        "code": "881173.TI",
                        "name": "白酒",
                        "points": [
                            {"date": "2026-12-24", "quadrant": "strong_improving"},
                            {"date": "2026-12-25", "quadrant": "strong_improving"},
                        ],
                    },
                    {
                        "code": "881121.TI",
                        "name": "半导体",
                        "points": [
                            {"date": "2026-12-24", "quadrant": "strong_improving"},
                            {"date": "2026-12-25", "quadrant": None},
                        ],
                    },
                ],
            }

        res_prepost = rph.build_private_holdings_view(
            mode="prepost",
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            quote_fetcher=mock_quotes,
            stock_boards_fetcher=mock_stock_boards,
            quadrant_fetcher=mock_quadrant,
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(sent_codes, ["300750.SZ", "600519.SH", "601398.SH", "688981.SH"])
        self.assertEqual(res_prepost["snapshot_status"], "previous_known")
        self.assertTrue(res_prepost["cash_unavailable"])
        self.assertNotIn("account_id", json.dumps(res_prepost, ensure_ascii=False))
        self.assertNotIn('"vwap"', json.dumps(res_prepost, ensure_ascii=False).lower())

        by_code = {p["thscode"]: p for p in res_prepost["positions"]}
        # 300750.SZ: high-beta + strong_improving -> strong_weakening => both alerts True
        self.assertTrue(by_code["300750.SZ"]["style_headwind_alert"])
        self.assertTrue(by_code["300750.SZ"]["sector_quadrant_deterioration_alert"])
        self.assertEqual(by_code["300750.SZ"]["sector_quadrant_status"], "verified")
        self.assertEqual(by_code["300750.SZ"]["sector_quadrant"]["primary_industry"]["code"], "881281.TI")
        self.assertEqual(by_code["300750.SZ"]["sector_quadrant"]["sub_industries"][0]["code"], "884309.TI")

        # 600519.SH: main-board large-cap defensive trend track => zero false positive
        self.assertFalse(by_code["600519.SH"]["style_headwind_alert"])
        self.assertFalse(by_code["600519.SH"]["sector_quadrant_deterioration_alert"])
        self.assertEqual(by_code["600519.SH"]["sector_quadrant_status"], "verified")

        # 601398.SH: active turnover track triggers style_headwind_alert; partial membership => unverified
        self.assertTrue(by_code["601398.SH"]["style_headwind_alert"])
        self.assertFalse(by_code["601398.SH"]["sector_quadrant_deterioration_alert"])
        self.assertEqual(by_code["601398.SH"]["sector_quadrant_status"], "unverified")

        # 688981.SH: STAR board triggers style_headwind_alert; null quadrant point => unverified
        self.assertTrue(by_code["688981.SH"]["style_headwind_alert"])
        self.assertFalse(by_code["688981.SH"]["sector_quadrant_deterioration_alert"])
        self.assertEqual(by_code["688981.SH"]["sector_quadrant_status"], "unverified")

        # Global warming quadrant marks all positions unverified without raising
        res_warming = rph.build_private_holdings_view(
            mode="prepost",
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            quote_fetcher=mock_quotes,
            stock_boards_fetcher=mock_stock_boards,
            quadrant_fetcher=lambda: {"error_category": "warming", "http_status": 503},
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rph.SHANGHAI),
        )
        for pos in res_warming["positions"]:
            self.assertEqual(pos["sector_quadrant_status"], "unverified")
            self.assertFalse(pos["sector_quadrant_deterioration_alert"])

        # EGM regressions: membership_stale=True, quadrant stale=True, HTTP 500, and stale regime_context all fail closed.
        stale_rt = self.root / "stale_rt"
        stale_rt.mkdir()
        (stale_rt / "regime_context_2026-12-20.json").write_text(
            json.dumps({
                "schema_version": 1,
                "applicable_session": "close_only",
                "as_of_trade_date": "2026-12-20",
                "style_regime": {"personal_style_fit": "headwind"},
                "market_tags": {"microcap_stampede_risk": True},
            }),
            encoding="utf-8",
        )
        res_stale = rph.build_private_holdings_view(
            mode="prepost",
            db_path=self.db_path,
            runtime_dir=stale_rt,
            quote_fetcher=mock_quotes,
            stock_boards_fetcher=lambda code: (
                {"http_status": 500, "error_category": "internal_error"}
                if code == "300750.SZ"
                else {"membership_stale": True, "industry": [{"code": "881173.TI", "name": "白酒"}]}
            ),
            quadrant_fetcher=lambda: {"stale": True, "rows": []},
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(res_stale["regime_context_summary"]["regime_context_status"], "loaded_stale")
        for pos in res_stale["positions"]:
            self.assertEqual(pos["style_headwind_status"], "unverified")
            self.assertFalse(pos["style_headwind_alert"])
            self.assertEqual(pos["sector_quadrant_status"], "unverified")
            self.assertFalse(pos["sector_quadrant_deterioration_alert"])
        self.assertTrue(any("stock_boards_http_error" in g for g in res_stale["gaps"]))
        self.assertTrue(any("quadrant_stale" in g for g in res_stale["gaps"]))


if __name__ == "__main__":
    unittest.main()
