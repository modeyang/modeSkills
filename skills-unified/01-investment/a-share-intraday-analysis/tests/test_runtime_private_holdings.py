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

    def test_tencent_quote_parser_extracts_real_limit_prices_and_handles_bj_fallback(self) -> None:
        def _make_qt_line(sym: str, mkt: str, code6: str, name: str, cur: str, prev: str, f44: str, f47: str, f48: str) -> str:
            fields = [""] * 55
            fields[0] = mkt
            fields[1] = name
            fields[2] = code6
            fields[3] = cur
            fields[4] = prev
            fields[5] = prev
            fields[30] = "20261227103000"
            fields[32] = "1.00"
            fields[33] = cur
            fields[34] = prev
            fields[38] = "2.50"
            fields[44] = f44
            fields[47] = f47
            fields[48] = f48
            return f'v_{sym}="' + "~".join(fields) + '";'

        raw = "\n".join([
            _make_qt_line("sz000001", "51", "000001", "合成主板", "12.06", "12.06", "2340.33", "13.27", "10.85"),
            _make_qt_line("sz300001", "51", "300001", "合成双创", "26.88", "27.52", "180.50", "33.02", "22.02"),
            _make_qt_line("bj430001", "62", "430001", "合成北交", "8.17", "8.17", "12.00", "-1", "-1"),
        ])
        parsed = rph.parse_tencent_stock_quotes(raw)
        self.assertEqual(parsed["000001.SZ"]["limit_up_price"], 13.27)
        self.assertEqual(parsed["000001.SZ"]["limit_down_price"], 10.85)
        self.assertEqual(parsed["000001.SZ"]["float_mkt_cap_yi"], 2340.33)
        self.assertEqual(parsed["000001.SZ"]["limit_price_source"], "tencent_qt_f47_f48")

        self.assertEqual(parsed["300001.SZ"]["limit_up_price"], 33.02)
        self.assertEqual(parsed["300001.SZ"]["limit_down_price"], 22.02)

        # BJ -1 must fall back to None, never fabricate limit price
        self.assertIsNone(parsed["430001.BJ"]["limit_up_price"])
        self.assertIsNone(parsed["430001.BJ"]["limit_down_price"])
        self.assertEqual(parsed["430001.BJ"]["limit_price_source"], "unavailable")

    def test_override_cli_actions_expiry_and_portfolio_sqlite_immutability(self) -> None:
        self._seed_db(complete=True)
        db_before = self.db_path.read_bytes()
        ov_path = self.runtime_dir / "intraday_position_overrides.json"
        t_day1 = dt.datetime(2026, 12, 23, 10, 10, tzinfo=rph.SHANGHAI)

        # 1) add + mock failing ma_refresher records gap without crashing
        add_res = rph.manage_position_override(
            action="add",
            code="000001.SZ",
            qty=500,
            cost=12.5,
            trade_date="2026-12-23",
            overrides_path=ov_path,
            now=t_day1,
            ma_refresher=lambda code, d: {"status": "failed", "gap": f"duckdb_unavailable:{code}"},
        )
        self.assertEqual(add_res["thscode"], "000001.SZ")
        self.assertEqual(add_res["count"], 1)
        self.assertTrue(any("duckdb_unavailable" in g for g in add_res["gaps"]))
        self.assertEqual(stat.S_IMODE(ov_path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(ov_path.parent.stat().st_mode), 0o700)

        # 2) update existing position & clear another
        rph.manage_position_override(
            action="update",
            code="600519",
            qty=200,
            cost=96.0,
            trade_date="2026-12-23",
            overrides_path=ov_path,
            now=t_day1,
        )
        rph.manage_position_override(
            action="clear",
            code="300750.SZ",
            trade_date="2026-12-23",
            overrides_path=ov_path,
            now=t_day1,
        )
        listed = rph.manage_position_override(
            action="list",
            trade_date="2026-12-23",
            overrides_path=ov_path,
            now=t_day1,
        )
        self.assertEqual(listed["count"], 3)
        self.assertFalse(listed["expired_ignored"])

        # 3) View on same day reflects clear/add/update & marks override_applied=True
        def mock_quotes(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            return {
                "600519.SH": {"name": "样本龙头A", "cur": 100.0, "prev": 100.0, "open": 100.0, "high": 100.5, "low": 99.5, "pct": 0.0, "turn": 1.0},
                "000001.SZ": {"name": "样本新增C", "cur": 13.0, "prev": 12.5, "open": 12.6, "high": 13.1, "low": 12.5, "pct": 4.0, "turn": 2.0},
            }

        view_day1 = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            overrides_path=ov_path,
            quote_fetcher=mock_quotes,
            now=t_day1,
        )
        by_code = {p["thscode"]: p for p in view_day1["positions"]}
        self.assertNotIn("300750.SZ", by_code)
        self.assertIn("000001.SZ", by_code)
        self.assertTrue(by_code["000001.SZ"]["override_applied"])
        self.assertEqual(by_code["000001.SZ"]["quantity"], 500)
        self.assertEqual(by_code["000001.SZ"]["t1_cost"], 12.5)
        self.assertTrue(by_code["600519.SH"]["override_applied"])
        self.assertEqual(by_code["600519.SH"]["quantity"], 200)
        self.assertEqual(by_code["600519.SH"]["t1_cost"], 96.0)

        # 4) Next trading day: overrides auto-expire
        listed_next = rph.manage_position_override(
            action="list",
            trade_date="2026-12-24",
            overrides_path=ov_path,
            now=dt.datetime(2026, 12, 24, 9, 40, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(listed_next["count"], 0)
        self.assertTrue(listed_next["expired_ignored"])

        # 5) portfolio.sqlite bytes remain bit-for-bit untouched
        self.assertEqual(self.db_path.read_bytes(), db_before)

    def test_ex_dividend_gap_marks_cost_unadjusted_and_suppresses_below_cost_alert(self) -> None:
        self._seed_db(complete=True)

        def mock_quotes(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            return {
                # 600519 T-1 price=100, cost=95; ex-dividend 10-for-10 drops exchange prev to 50, cur=51
                "600519.SH": {"name": "XR样本龙头A", "cur": 51.0, "prev": 50.0, "open": 50.5, "high": 51.5, "low": 50.0, "pct": 2.0, "turn": 1.2},
                # 300750 normal day below cost (cost=52, prev=50, cur=49)
                "300750.SZ": {"name": "样本成长B", "cur": 49.0, "prev": 50.0, "open": 50.0, "high": 50.2, "low": 48.8, "pct": -2.0, "turn": 2.1},
            }

        res = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            quote_fetcher=mock_quotes,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        by_code = {p["thscode"]: p for p in res["positions"]}
        self.assertTrue(by_code["600519.SH"]["cost_unadjusted_ex_dividend"])
        self.assertTrue(by_code["600519.SH"]["flags"]["cost_unadjusted_ex_dividend"])
        self.assertFalse(by_code["600519.SH"]["flags"]["below_cost_alert"])

        self.assertFalse(by_code["300750.SZ"]["cost_unadjusted_ex_dividend"])
        self.assertTrue(by_code["300750.SZ"]["flags"]["below_cost_alert"])

    def test_opportunity_cost_summary_filters_sealed_boards_and_degrades_gracefully(self) -> None:
        """Hard Red-Light #7: opportunity_cost_summary compares holdings vs HS300 vs top-3 non-sealed industries and degrades safely on :18975 failure."""
        self._seed_db(complete=True)
        seen_tx_symbols: list[list[str]] = []

        def mock_quotes(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            seen_tx_symbols.append(list(tx_symbols))
            return {
                "600519.SH": {"name": "样本龙头A", "cur": 98.0, "prev": 100.0, "open": 99.5, "high": 100.0, "low": 97.5, "pct": -2.0, "turn": 1.5},
                "300750.SZ": {"name": "样本成长B", "cur": 51.0, "prev": 50.0, "open": 50.2, "high": 51.2, "low": 50.0, "pct": 2.0, "turn": 2.0},
                "000300.SH": {"name": "沪深300", "cur": 4040.0, "prev": 4000.0, "pct": 1.0},
            }

        def mock_boards_ok() -> dict[str, Any]:
            return {
                "stale": False,
                "rows": [
                    {"code": "881100.TI", "name": "一字封死概念", "change_pct": 9.98, "sealed_limit_up": True},
                    {"code": "881101.TI", "name": "半导体", "change_pct": 4.2},
                    {"code": "881102.TI", "name": "算力", "change_pct": 3.5},
                    {"code": "881103.TI", "name": "机器人", "change_pct": 2.8},
                    {"code": "881104.TI", "name": "电力", "change_pct": 1.1},
                ],
            }

        # 1) Normal path with :18975 ok
        res = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            with_opportunity_cost=True,
            quote_fetcher=mock_quotes,
            boards_fetcher=mock_boards_ok,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(res["status"], "ok")
        self.assertIn("sh000300", seen_tx_symbols[0])
        opp = res["opportunity_cost_summary"]
        self.assertEqual(opp["status"], "ok")
        self.assertEqual(opp["weight_basis"], "holdings_mv_only")
        # Prev MV: 600519=100*100=10000 (-2%), 300750=50*100=5000 (+2%) -> weighted = (-200+100)/15000 = -0.6667%
        self.assertAlmostEqual(opp["portfolio_day_pct"], -0.6667, places=3)
        self.assertAlmostEqual(opp["hs300_pct"], 1.0)
        self.assertAlmostEqual(opp["alpha_vs_hs300_pp"], -1.6667, places=3)
        self.assertEqual(opp["excluded_sealed_count"], 1)
        self.assertEqual([b["name"] for b in opp["top_leading_industries"]], ["半导体", "算力", "机器人"])
        self.assertIn("仅供机会成本对照，红灯/未脱红前禁追高", opp["disclaimer"])

        # 2) :18975 unreachable/timeout -> graceful degradation with unavailable boards & gap (no exception!)
        def mock_boards_timeout() -> dict[str, Any]:
            raise TimeoutError("connection timed out to 127.0.0.1:18975")

        res_deg = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            with_opportunity_cost=True,
            quote_fetcher=mock_quotes,
            boards_fetcher=mock_boards_timeout,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        self.assertEqual(res_deg["status"], "ok")
        opp_deg = res_deg["opportunity_cost_summary"]
        self.assertEqual(opp_deg["status"], "partial")
        self.assertEqual(opp_deg["boards_status"], "unavailable")
        self.assertEqual(opp_deg["top_leading_industries"], [])
        self.assertTrue(any("opportunity_cost_boards_unavailable" in g for g in opp_deg["gaps"]))
        self.assertTrue(any("opportunity_cost_boards_unavailable" in g for g in res_deg["gaps"]))

        # 2b) Stale / HTTP error / warming / prior-day observed_at :18975 payload degrades safely to boards_status=unavailable
        for bad_label, bad_payload in (
            ("stale_bool", {"stale": True, "rows": [{"code": "881101.TI", "name": "半导体", "change_pct": 4.2}]}),
            ("http_503", {"http_status": 503, "rows": []}),
            ("warming", {"stale": False, "collection_state": "warming", "rows": [{"code": "881101.TI", "name": "半导体", "change_pct": 4.2}]}),
            ("prior_day_observed_at", {"stale": False, "observed_at": "2026-12-22T15:00:00+08:00", "rows": [{"code": "881101.TI", "name": "半导体", "change_pct": 4.2}]}),
        ):
            with self.subTest(bad_boards=bad_label):
                res_bad = rph.build_private_holdings_view(
                    db_path=self.db_path,
                    runtime_dir=self.runtime_dir,
                    with_opportunity_cost=True,
                    quote_fetcher=mock_quotes,
                    boards_fetcher=lambda _p=bad_payload: _p,
                    now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
                )
                self.assertEqual(res_bad["status"], "ok")
                self.assertEqual(res_bad["opportunity_cost_summary"]["boards_status"], "unavailable")
                self.assertEqual(res_bad["opportunity_cost_summary"]["top_leading_industries"], [])

        # 3) Backward compatibility: default with_opportunity_cost=False omits key and does not fetch sh000300
        seen_compat: list[list[str]] = []

        def mock_quotes_compat(tx_symbols: list[str]) -> dict[str, dict[str, Any]]:
            seen_compat.append(list(tx_symbols))
            return {
                "600519.SH": {"name": "样本龙头A", "cur": 98.0, "prev": 100.0, "pct": -2.0, "turn": 1.5},
                "300750.SZ": {"name": "样本成长B", "cur": 51.0, "prev": 50.0, "pct": 2.0, "turn": 2.0},
            }

        res_compat = rph.build_private_holdings_view(
            db_path=self.db_path,
            runtime_dir=self.runtime_dir,
            quote_fetcher=mock_quotes_compat,
            now=dt.datetime(2026, 12, 23, 10, 30, tzinfo=rph.SHANGHAI),
        )
        self.assertNotIn("opportunity_cost_summary", res_compat)
        self.assertEqual(seen_compat[0], ["sh600519", "sz300750"])


if __name__ == "__main__":
    unittest.main()
