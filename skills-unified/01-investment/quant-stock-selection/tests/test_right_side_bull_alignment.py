"""Offline unit tests for right_side_bull_alignment.py and shared _duckdb_lock.py."""

from __future__ import annotations

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

SCRIPT_PATH = SCRIPTS_DIR / "right_side_bull_alignment.py"
SPEC = importlib.util.spec_from_file_location("right_side_bull_alignment", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
rsba = importlib.util.module_from_spec(SPEC)
sys.modules["right_side_bull_alignment"] = rsba
SPEC.loader.exec_module(rsba)

import _duckdb_lock as dlock  # noqa: E402


def _bars_from_closes(
    closes: list[float],
    *,
    start: dt.date = dt.date(2026, 1, 1),
    volumes: list[float] | None = None,
    include_amount: bool = True,
) -> list[dict[str, Any]]:
    bars: list[dict[str, Any]] = []
    for idx, close in enumerate(closes):
        vol = volumes[idx] if volumes is not None else 1_000_000.0
        open_ = close * 0.995
        high = close * 1.006
        low = open_ * 0.994
        bar: dict[str, Any] = {
            "date": (start + dt.timedelta(days=idx)).isoformat(),
            "open": round(open_, 4),
            "high": round(high, 4),
            "low": round(low, 4),
            "close": round(close, 4),
            "volume": vol,
        }
        if include_amount:
            bar["amount"] = round(close * vol, 2)
        bars.append(bar)
    return bars


def _uptrend_bars(
    count: int = 70,
    *,
    step: float = 0.008,
    thrust_offset: int = 0,
    thrust_mult: float = 1.8,
    include_amount: bool = True,
) -> list[dict[str, Any]]:
    closes: list[float] = []
    price = 10.0
    for _ in range(count):
        price *= 1.0 + step
        closes.append(price)
    vols = [1_000_000.0] * count
    if thrust_offset >= 0:
        vols[count - 1 - thrust_offset] = 1_000_000.0 * thrust_mult
    return _bars_from_closes(closes, volumes=vols, include_amount=include_amount)


def _payload(
    bars: list[dict[str, Any]],
    *,
    code: str = "002268.SZ",
    name: str = "合成样本",
    as_of: str | None = None,
    adjust: str = "forward",
) -> dict[str, Any]:
    return {
        "code": code,
        "name": name,
        "as_of": as_of if as_of is not None else bars[-1]["date"],
        "adjust": adjust,
        "bars": bars,
    }


class RightSideBullAlignmentTests(unittest.TestCase):
    def test_positive_full_bull_early_stage_and_optional_amount(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=1, thrust_mult=1.8, include_amount=False)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["report_type"], "StrategyReport")
        self.assertEqual(res["status"], "eligible")
        self.assertTrue(res["strict_match"])
        self.assertFalse(res["near_match"])
        self.assertEqual(res["technical_score"], 100)
        self.assertEqual(res["metrics"]["stage_tag"], "early_stage")
        self.assertTrue(res["metrics"]["strict_non_chasing"])
        self.assertEqual(res["metrics"]["ma60_status"], "full_bull_rising")
        self.assertTrue(res["metrics"]["ma60_aligned_info"]["full_ma60_aligned"])
        self.assertIsNone(res["metrics"]["turnover_yuan_t"])
        self.assertEqual(res["metrics"]["up_candles_10d"], 10)
        self.assertGreater(res["metrics"]["pos20"], 0.9)
        self.assertEqual(len(res["candidates"]), 1)
        # Strategy-specific fields live cleanly under metrics rather than duplicated at top level.
        self.assertNotIn("ma60_aligned_info", res)
        self.assertNotIn("ma60_aligned_info", res["candidates"][0])

    def test_positive_exact_40_bars_marks_ma60_insufficient_history(self) -> None:
        bars = _uptrend_bars(40, step=0.009, thrust_offset=0, thrust_mult=1.6)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "eligible")
        self.assertEqual(res["coverage"]["bars_used"], 40)
        self.assertEqual(res["metrics"]["ma60_status"], "insufficient_history")
        self.assertFalse(res["metrics"]["ma60_aligned_info"]["available"])
        self.assertIsNone(res["metrics"]["ma60_aligned_info"]["ma60"])
        self.assertIsNone(res["metrics"]["ma60_aligned_info"]["full_ma60_aligned"])

    def test_ma60_status_62_bars_aligned_slope_unknown_and_above_rising_ma60_consistency(self) -> None:
        # 62 bars: MA60 exists, MA60_(T-5) does not -> aligned_slope_unknown.
        bars_62 = _uptrend_bars(62, step=0.008, thrust_offset=0, thrust_mult=1.8)
        res_62 = rsba.evaluate(_payload(bars_62))
        self.assertEqual(res_62["status"], "eligible")
        self.assertEqual(res_62["metrics"]["ma60_status"], "aligned_slope_unknown")
        self.assertIsNone(res_62["metrics"]["ma60_aligned_info"]["ma60_slope_up_5d"])

        # 70 bars where MA30>MA60 and MA60 rises, but T closes below MA5 so short_mid_bull_alignment=False:
        # ma60_status must NOT claim full_bull_rising when full_ma60_aligned is False.
        bars_70 = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        ma5_est = sum(b["close"] for b in bars_70[-5:]) / 5
        bars_70[-1]["close"] = round(ma5_est * 0.99, 4)
        bars_70[-1]["low"] = min(bars_70[-1]["low"], bars_70[-1]["close"])
        res_70 = rsba.evaluate(_payload(bars_70))
        self.assertFalse(res_70["conditions"]["short_mid_bull_alignment"])
        self.assertFalse(res_70["metrics"]["ma60_aligned_info"]["full_ma60_aligned"])
        self.assertEqual(res_70["metrics"]["ma60_status"], "above_rising_ma60")

    def test_ma60_not_turned_yet_but_short_mid_bull_still_eligible(self) -> None:
        """Analogous to 688155.SH / 301662.SZ: bottom reversal with C>MA5>MA10>MA20>MA30 while MA30<MA60 & MA60 falling."""
        closes: list[float] = []
        p = 110.0
        for _ in range(44):
            p *= 0.978
            closes.append(p)
        for _ in range(26):
            p *= 1.016
            closes.append(p)
        vols = [1_000_000.0] * len(closes)
        vols[-1] = 2_100_000.0
        bars = _bars_from_closes(closes, volumes=vols)

        res = rsba.evaluate(_payload(bars, code="688155.SH", name="底部拐头模拟"))
        self.assertEqual(res["status"], "eligible")
        self.assertTrue(res["conditions"]["short_mid_bull_alignment"])
        self.assertEqual(res["metrics"]["ma60_status"], "reclaimed_turning")
        self.assertTrue(res["metrics"]["ma60_aligned_info"]["close_above_ma60"])
        self.assertFalse(res["metrics"]["ma60_aligned_info"]["ma30_above_ma60"])
        self.assertFalse(res["metrics"]["ma60_aligned_info"]["ma60_slope_up_5d"])
        self.assertFalse(res["metrics"]["ma60_aligned_info"]["full_ma60_aligned"])

    def test_ma10_flat_or_dipping_boundary_rejected_as_no_match(self) -> None:
        """Analogous to 603232.SH: aligned MAs & rising MA20, but MA10_T <= MA10_(T-3)."""
        closes: list[float] = []
        p = 10.0
        for _ in range(52):
            p *= 1.006
            closes.append(p)
        base = closes[-1]
        tail = [
            base * 1.15, base * 1.38, base * 1.42, base * 1.40,
            base * 1.24, base * 1.20, base * 1.18, base * 1.21,
            base * 1.23, base * 1.24, base * 1.25, base * 1.27,
            base * 1.30, base * 1.36,
        ]
        closes.extend(tail)
        vols = [1_000_000.0] * len(closes)
        vols[-1] = 1_800_000.0
        bars = _bars_from_closes(closes, volumes=vols)

        res = rsba.evaluate(_payload(bars, code="603232.SH", name="MA10走平边界模拟"))
        self.assertTrue(res["conditions"]["short_mid_bull_alignment"])
        self.assertTrue(res["conditions"]["ma20_slope_up"])
        self.assertFalse(res["conditions"]["ma10_slope_up"])
        self.assertEqual(res["status"], "no_match")
        self.assertEqual(res["candidates"], [])

    def test_bearish_alignment_negative_returns_no_match_not_invalidated(self) -> None:
        """Analogous to 688519.SH / 301251.SZ: bearish stack must be no_match, not invalidated."""
        closes: list[float] = []
        p = 100.0
        for _ in range(70):
            p *= 0.992
            closes.append(p)
        bars = _bars_from_closes(closes)
        res = rsba.evaluate(_payload(bars, code="688519.SH", name="空头排列模拟"))
        self.assertEqual(res["status"], "no_match")
        self.assertEqual(res["metrics"]["ma60_status"], "below_ma60")
        self.assertFalse(res["conditions"]["short_mid_bull_alignment"])
        self.assertFalse(res["invalidation"]["detected"])
        self.assertEqual(res["candidates"], [])

    def test_quiet_grind_up_without_volume_thrust_rejected(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=-1)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "no_match")
        self.assertFalse(res["conditions"]["volume_thrust_5d"])
        self.assertTrue(res["conditions"]["short_mid_bull_alignment"])
        self.assertAlmostEqual(res["metrics"]["max_vol_ratio_5d"], 1.0, places=4)

    def test_volume_baseline_strictly_excludes_current_day(self) -> None:
        """At 1.51x prior 20-day mean, excluding day i passes (>=1.50) whereas including day i would fail (~1.47x)."""
        bars = _uptrend_bars(60, step=0.008, thrust_offset=0, thrust_mult=1.51)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "eligible")
        self.assertTrue(res["conditions"]["volume_thrust_5d"])
        self.assertAlmostEqual(res["metrics"]["max_vol_ratio_5d"], 1.51, places=4)

    def test_lower_10d_low_rejected(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        l10_prev = min(b["low"] for b in bars[-20:-10])
        bars[-3]["low"] = round(l10_prev * 0.98, 4)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "no_match")
        self.assertFalse(res["conditions"]["higher_10d_low"])

    def test_close_above_ma20_fewer_than_8_days_rejected(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        for idx in (-10, -9, -8):
            ma20_est = sum(b["close"] for b in bars[idx - 19 : idx + 1]) / 20
            low_c = round(ma20_est * 0.985, 4)
            bars[idx]["close"] = low_c
            bars[idx]["open"] = low_c
            bars[idx]["low"] = round(low_c * 0.995, 4)
            bars[idx]["high"] = round(low_c * 1.005, 4)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "no_match")
        self.assertFalse(res["conditions"]["close_above_ma20_10d"])
        self.assertLess(res["metrics"]["above_ma20_days_10d"], 8)

    def test_invalidation_all_three_independent_branches(self) -> None:
        # Branch 1: prior bull breaks MA20 on T.
        bars1 = _uptrend_bars(70, step=0.008, thrust_offset=1, thrust_mult=1.8)
        ma20_prev = sum(b["close"] for b in bars1[-21:-1]) / 20
        bars1[-1].update({
            "open": bars1[-2]["close"],
            "high": bars1[-2]["close"],
            "low": round(ma20_prev * 0.90, 4),
            "close": round(ma20_prev * 0.92, 4),
            "volume": 1_200_000.0,
        })
        inv1 = rsba.evaluate(_payload(bars1))
        self.assertEqual(inv1["status"], "invalidated")
        self.assertTrue(any("跌破MA20" in r for r in inv1["invalidation"]["reasons"]))

        # Branch 2: prior bull stays above MA20 but plunges >=5% on >=2x volume below MA10.
        bars2 = _uptrend_bars(70, step=0.015, thrust_offset=2, thrust_mult=1.8)
        prev_c = bars2[-2]["close"]
        drop_c = round(prev_c * 0.94, 4)  # -6%, below MA10 while still above MA20
        bars2[-1].update({
            "open": round(prev_c * 1.005, 4),
            "high": round(prev_c * 1.01, 4),
            "low": round(drop_c * 0.995, 4),
            "close": drop_c,
            "volume": 2_400_000.0,
        })
        inv2 = rsba.evaluate(_payload(bars2))
        self.assertEqual(inv2["status"], "invalidated")
        self.assertGreater(inv2["metrics"]["close"], inv2["metrics"]["ma20"])
        self.assertTrue(any("放量长阴" in r for r in inv2["invalidation"]["reasons"]))

        # Branch 3: prior bull breaks L10_prev on signal day.
        bars3 = _uptrend_bars(70, step=0.008, thrust_offset=2, thrust_mult=1.8)
        l10_prev = min(b["low"] for b in bars3[-20:-10])
        break_c = round(l10_prev - 0.05, 4)
        bars3[-1].update({
            "open": bars3[-2]["close"],
            "high": bars3[-2]["close"],
            "low": round(break_c * 0.99, 4),
            "close": break_c,
            "volume": 1_000_000.0,
        })
        inv3 = rsba.evaluate(_payload(bars3))
        self.assertEqual(inv3["status"], "invalidated")
        self.assertTrue(any("前10日低点" in r for r in inv3["invalidation"]["reasons"]))

    def test_ma5_bias_tiers_strict_non_chasing_and_post_filter(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        prev_c = bars[-2]["close"]
        surge_c = round(prev_c * 1.15, 4)
        bars[-1].update({
            "open": round(prev_c * 1.01, 4),
            "low": round(prev_c * 1.005, 4),
            "close": surge_c,
            "high": round(surge_c * 1.01, 4),
        })
        # Core evaluate() keeps stock in primary pool and flags strict_non_chasing=False.
        default_res = rsba.evaluate(_payload(bars))
        self.assertEqual(default_res["status"], "eligible")
        self.assertGreater(default_res["metrics"]["ma5_bias_pct"], 8.0)
        self.assertFalse(default_res["metrics"]["strict_non_chasing"])

        # Post-filter layer enforces explicit --max-ma5-bias 8.0.
        strict_res = rsba.apply_ma5_bias_filter(rsba.evaluate(_payload(bars)), 8.0)
        self.assertEqual(strict_res["status"], "no_match")
        self.assertTrue(strict_res["metrics"]["excluded_by_max_ma5_bias"])
        self.assertEqual(strict_res["candidates"], [])

        # Generous cap preserves eligible.
        loose_res = rsba.apply_ma5_bias_filter(rsba.evaluate(_payload(bars)), 20.0)
        self.assertEqual(loose_res["status"], "eligible")
        self.assertFalse(loose_res["metrics"]["excluded_by_max_ma5_bias"])

        with self.assertRaises(ValueError):
            rsba.apply_ma5_bias_filter(rsba.evaluate(_payload(bars)), -1.0)

    def test_flat_20d_range_sets_pos20_none(self) -> None:
        start = dt.date(2026, 1, 1)
        bars = [
            {
                "date": (start + dt.timedelta(days=i)).isoformat(),
                "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "volume": 1_000_000.0,
            }
            for i in range(45)
        ]
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "no_match")
        self.assertIsNone(res["metrics"]["pos20"])

    def test_stage_tag_accelerating_above_35_pct(self) -> None:
        bars = _uptrend_bars(70, step=0.02, thrust_offset=0, thrust_mult=1.8)
        res = rsba.evaluate(_payload(bars))
        self.assertEqual(res["status"], "eligible")
        self.assertGreater(res["metrics"]["ret_20d_pct"], 35.0)
        self.assertEqual(res["metrics"]["stage_tag"], "accelerating")

    def test_anti_lookahead_excludes_future_bars_without_altering_result(self) -> None:
        bars = _uptrend_bars(65, step=0.008, thrust_offset=1, thrust_mult=1.7)
        as_of = bars[-1]["date"]
        base = rsba.evaluate(_payload(bars, as_of=as_of))

        future_bars = [
            {
                "date": (dt.date.fromisoformat(as_of) + dt.timedelta(days=k)).isoformat(),
                "open": 999.0, "high": 1200.0, "low": 500.0, "close": 1100.0, "volume": 9e9,
            }
            for k in (1, 2, 3)
        ]
        with_future = rsba.evaluate(_payload([*bars, *future_bars], as_of=as_of))
        self.assertEqual(with_future["coverage"]["future_bars_excluded"], 3)
        self.assertEqual(with_future["status"], base["status"])
        self.assertEqual(with_future["conditions"], base["conditions"])
        base_m = {k: v for k, v in base["metrics"].items() if k != "future_bars_excluded"}
        fut_m = {k: v for k, v in with_future["metrics"].items() if k != "future_bars_excluded"}
        self.assertEqual(fut_m, base_m)

    def test_insufficient_data_and_invalid_input_guards(self) -> None:
        bars = _uptrend_bars(45, step=0.008, thrust_offset=0, thrust_mult=1.8)

        self.assertEqual(rsba.evaluate(_payload(bars[-39:]))["status"], "insufficient_data")

        next_day = (dt.date.fromisoformat(bars[-1]["date"]) + dt.timedelta(days=1)).isoformat()
        self.assertEqual(rsba.evaluate(_payload(bars, as_of=next_day))["status"], "insufficient_data")

        zero_vol_bars = [{**b, "volume": 0.0} for b in bars]
        self.assertEqual(rsba.evaluate(_payload(zero_vol_bars))["status"], "insufficient_data")

        self.assertEqual(rsba.evaluate(_payload(bars, adjust="none"))["status"], "invalid_input")
        self.assertEqual(rsba.evaluate(_payload(bars, adjust="backward"))["status"], "invalid_input")

        dup_bars = [*bars, dict(bars[-1])]
        self.assertEqual(rsba.evaluate(_payload(dup_bars))["status"], "invalid_input")

        # Forged data_cutoff earlier than as_of or null rejected.
        earlier = (dt.date.fromisoformat(bars[-1]["date"]) - dt.timedelta(days=1)).isoformat()
        self.assertEqual(rsba.evaluate({**_payload(bars), "data_cutoff": earlier})["status"], "invalid_input")
        self.assertEqual(rsba.evaluate({**_payload(bars), "data_cutoff": None})["status"], "invalid_input")

        # Invalid non-null amount type rejected consistently with negative amount.
        bad_amt_bars = [dict(b) for b in bars]
        bad_amt_bars[-1]["amount"] = "not-a-number"
        self.assertEqual(rsba.evaluate(_payload(bad_amt_bars))["status"], "invalid_input")

    def test_st_name_pattern_handles_ex_dividend_fullwidth_spaces_and_tcl(self) -> None:
        for st_name in ("*ST美丽", "ST海王", "S*ST样本", "SST样本", "XD*ST样本", "DRST样本", "XR*ST样本", "* ST样本", "＊ＳＴ样本", "退市样本", "样本退", "样本退-U", "样本退-W"):
            self.assertTrue(rsba._is_st_name(st_name), st_name)
        for normal in ("TCL科技", "TCL中环", "XD正常股", "电科网安", "STINGray"[:0]):
            self.assertFalse(rsba._is_st_name(normal), normal)

    def test_batch_duckdb_scan_preserves_bad_rows_handles_suspended_and_codes_transparency(self) -> None:
        bars_a = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_st = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_bad_mid = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_suspended = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)[:-1]
        bars_missing_amt = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_missing_amt[-1]["amount"] = None
        as_of = bars_a[-1]["date"]

        def fake_db(*args: str, lock_path: Path | None = None) -> dict[str, Any]:
            if args[:2] == ("db", "query") and "MAX(date)" in args[3]:
                return {"ok": True, "data": [{"latest_date": as_of, "as_of_rows": 4}]}
            if args[:2] == ("db", "query") and "v_symbol" in args[3]:
                raise RuntimeError("v_symbol query simulated failure")
            if args[:2] == ("db", "export"):
                out_path = Path(args[args.index("--output") + 1])
                lines = ["thscode,date,open,high,low,close,volume,amount"]
                for b in bars_a:
                    lines.append(f"000001.SZ,{b['date']},{b['open']},{b['high']},{b['low']},{b['close']},{b['volume']},80000000")
                for b in bars_st:
                    lines.append(f"000002.SZ,{b['date']},{b['open']},{b['high']},{b['low']},{b['close']},{b['volume']},80000000")
                for idx, b in enumerate(bars_bad_mid):
                    close_cell = "" if idx == 40 else str(b["close"])
                    lines.append(f"000003.SZ,{b['date']},{b['open']},{b['high']},{b['low']},{close_cell},{b['volume']},80000000")
                for b in bars_suspended:
                    lines.append(f"000004.SZ,{b['date']},{b['open']},{b['high']},{b['low']},{b['close']},{b['volume']},80000000")
                for b in bars_missing_amt:
                    amt_cell = "" if b["amount"] is None else str(b["amount"])
                    lines.append(f"000005.SZ,{b['date']},{b['open']},{b['high']},{b['low']},{b['close']},{b['volume']},{amt_cell}")
                out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return {"ok": True, "data": {"count": len(lines) - 1}}
            raise AssertionError(f"unexpected db call: {args}")

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "sector-cache"
            cache_dir.mkdir()
            (cache_dir / "constituents_881101_TI.json").write_text(
                json.dumps({
                    "fetched_at": "2026-12-24T20:00:00+08:00",
                    "items": [
                        {"code": "000001.SZ", "name": "正常龙头"},
                        {"code": "000002.SZ", "name": "XD*ST风险"},
                    ],
                }),
                encoding="utf-8",
            )
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=fake_db):
                report = rsba.scan_duckdb(
                    as_of,
                    exclude_st=True,
                    min_turnover_yuan=50_000_000.0,
                    codes=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ", "999999.SZ"],
                    lock_path=Path(tmp) / "test.lock",
                    cache_dir=cache_dir,
                )

        self.assertEqual(report["report_type"], "BatchScanReport")
        summary = report["summary"]
        self.assertEqual(summary["total_scanned"], 5)
        self.assertEqual(summary["excluded_st_count"], 1)
        self.assertEqual(summary["excluded_missing_turnover_count"], 1)  # only 000005.SZ, NOT suspended 000004.SZ
        # Both bad-row 000003.SZ (not silently dropped!) and suspended 000004.SZ must land in insufficient_data.
        self.assertEqual(summary["status_counts"]["insufficient_data"], 2)
        self.assertEqual(summary["eligible_count"], 1)
        self.assertEqual([c["code"] for c in report["candidates"]], ["000001.SZ"])
        self.assertEqual(report["coverage"]["missing_codes"], ["999999.SZ"])
        self.assertFalse(report["coverage"]["sufficient"])
        self.assertEqual(report["coverage"]["name_cache_fetched_dates"], ["2026-12-24"])
        # v_symbol failure & Point-in-Time warning must be surfaced in uncertainties.
        self.assertTrue(any("v_symbol 名称查询失败" in u for u in report["uncertainties"]))
        self.assertTrue(any("Point-in-Time" in u for u in report["uncertainties"]))
        # All 6 requested codes must appear in evaluations without silent drops.
        eval_by_code = {item["code"]: item["status"] for item in report["evaluations"]}
        self.assertEqual(eval_by_code, {
            "000001.SZ": "eligible",
            "000002.SZ": "excluded_st",
            "000003.SZ": "insufficient_data",
            "000004.SZ": "insufficient_data",
            "000005.SZ": "excluded_missing_turnover",
            "999999.SZ": "missing_in_duckdb",
        })

    def test_batch_duckdb_scan_empty_codes_and_zero_scanned_status(self) -> None:
        with self.assertRaises(ValueError):
            rsba.scan_duckdb("2026-12-25", codes=[])
        with self.assertRaises(ValueError):
            rsba._parse_codes("BADCODE")

        def fake_empty_db(*args: str, lock_path: Path | None = None) -> dict[str, Any]:
            if args[:2] == ("db", "query") and "MAX(date)" in args[3]:
                return {"ok": True, "data": [{"latest_date": "2026-12-25", "as_of_rows": 5585}]}
            if args[:2] == ("db", "query") and "v_symbol" in args[3]:
                return {"ok": True, "data": []}
            if args[:2] == ("db", "export"):
                Path(args[args.index("--output") + 1]).write_text("thscode,date,open,high,low,close,volume,amount\n", encoding="utf-8")
                return {"ok": True, "data": {"count": 0}}
            raise AssertionError(f"unexpected db call: {args}")

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=fake_empty_db):
                report = rsba.scan_duckdb(
                    "2026-12-25",
                    codes=["999999.SZ"],
                    lock_path=Path(tmp) / "test.lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual(report["status"], "insufficient_data")
        self.assertFalse(report["coverage"]["sufficient"])
        self.assertEqual(report["coverage"]["missing_codes"], ["999999.SZ"])

    def test_batch_duckdb_scan_fails_closed_when_as_of_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                rsba,
                "_run_hithink_db",
                return_value={"ok": True, "data": [{"latest_date": "2026-11-13", "as_of_rows": 0}]},
            ):
                with self.assertRaises(RuntimeError) as ctx:
                    rsba.scan_duckdb("2026-12-25", lock_path=Path(tmp) / "test.lock")
        self.assertIn("hithink-finance data sync --format json", str(ctx.exception))

    def test_cluster_summary_groups_early_hits_and_degrades_without_metadata(self) -> None:
        empty = rsba.summarize_clusters([
            {"code": "000001.SZ", "status": "eligible", "stage_tag": "early_stage"},
        ])
        self.assertFalse(empty["cluster_meta_available"])
        self.assertEqual(empty["cluster_summary"], {"industries": [], "concepts": []})

        rows = []
        for idx in range(16):
            rows.append({
                "code": f"{idx:06d}.SZ",
                "status": "eligible",
                "stage_tag": "early_stage" if idx < 3 else "accelerating",
                "industry": f"行业{idx:02d}",
                "concepts": ["机器人"] if idx < 4 else ["半导体"],
            })
        rows.append({
            "code": "600000.SH",
            "status": "no_match",
            "stage_tag": None,
            "industry": "行业00",
            "concepts": ["机器人"],
        })
        summary = rsba.summarize_clusters(rows)
        self.assertTrue(summary["cluster_meta_available"])
        industries = summary["cluster_summary"]["industries"]
        self.assertEqual(len(industries), 15)
        self.assertEqual(industries[0]["name"], "行业00")
        self.assertEqual(industries[0]["eligible_count"], 1)
        self.assertEqual(industries[0]["sample_count"], 2)
        self.assertEqual(industries[0]["eligible_share"], 0.5)
        self.assertEqual(industries[0]["early_stage_count"], 1)
        concepts = summary["cluster_summary"]["concepts"]
        robot = next(item for item in concepts if item["name"] == "机器人")
        self.assertEqual(robot["eligible_count"], 4)
        self.assertEqual(robot["sample_count"], 5)
        self.assertEqual(robot["early_stage_count"], 3)
        self.assertGreater(robot["eligible_count"], concepts[1]["eligible_count"] if concepts[0]["name"] == "机器人" else robot["eligible_count"] - 1)

    def test_batch_scan_cluster_fields_follow_sector_map_and_stay_empty_without_it(self) -> None:
        bars = _uptrend_bars(65, step=0.008, thrust_offset=0, thrust_mult=1.8)
        as_of = bars[-1]["date"]

        def fake_db(*args: str, lock_path: Path | None = None) -> dict[str, Any]:
            if args[:2] == ("db", "query") and "MAX(date)" in args[3]:
                return {"ok": True, "data": [{"latest_date": as_of, "as_of_rows": 1}]}
            if args[:2] == ("db", "query") and "v_symbol" in args[3]:
                return {"ok": True, "data": [{"thscode": "000001.SZ", "name": "合成龙头"}]}
            if args[:2] == ("db", "export"):
                out_path = Path(args[args.index("--output") + 1])
                lines = ["thscode,date,open,high,low,close,volume,amount"]
                for bar in bars:
                    lines.append(
                        f"000001.SZ,{bar['date']},{bar['open']},{bar['high']},{bar['low']},{bar['close']},{bar['volume']},80000000"
                    )
                out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return {"ok": True, "data": {"count": 1}}
            raise AssertionError(args)

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_dir.mkdir()
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=fake_db):
                bare = rsba.scan_duckdb(
                    as_of,
                    codes=["000001.SZ"],
                    lock_path=Path(tmp) / "lock",
                    cache_dir=cache_dir,
                )
                mapped = rsba.scan_duckdb(
                    as_of,
                    codes=["000001.SZ"],
                    lock_path=Path(tmp) / "lock",
                    cache_dir=cache_dir,
                    sector_meta={"000001.SZ": {"industry": "元件", "concepts": ["商业航天"]}},
                )
        self.assertFalse(bare["cluster_meta_available"])
        self.assertEqual(bare["cluster_summary"]["industries"], [])
        self.assertTrue(mapped["cluster_meta_available"])
        self.assertEqual(mapped["cluster_summary"]["industries"][0]["name"], "元件")
        self.assertEqual(mapped["cluster_summary"]["industries"][0]["eligible_count"], 1)
        self.assertEqual(mapped["cluster_summary"]["concepts"][0]["early_stage_count"], mapped["summary"]["early_stage_count"])
        self.assertIn("status", mapped)
        self.assertIn("candidates", mapped)

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            cache_dir.mkdir()
            (cache_dir / "catalog_industry.json").write_text(json.dumps({
                "items": [{"thscode": "881001.TI", "name": "元件"}],
            }), encoding="utf-8")
            (cache_dir / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [{"thscode": "885001.TI", "name": "商业航天"}],
            }), encoding="utf-8")
            (cache_dir / "constituents_881001_TI.json").write_text(json.dumps({
                "index_code": "881001.TI",
                "items": [{"code": "000001.SZ", "name": "合成龙头"}],
            }), encoding="utf-8")
            (cache_dir / "constituents_885001_TI.json").write_text(json.dumps({
                "index_code": "885001.TI",
                "items": [{"code": "000001.sz", "name": "合成龙头"}],
            }), encoding="utf-8")
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=fake_db):
                from_cache = rsba.scan_duckdb(
                    as_of,
                    codes=["000001.SZ"],
                    lock_path=Path(tmp) / "lock",
                    cache_dir=cache_dir,
                )
        self.assertTrue(from_cache["cluster_meta_available"])
        self.assertEqual(from_cache["cluster_summary"]["industries"][0]["name"], "元件")
        self.assertEqual(from_cache["cluster_summary"]["concepts"][0]["name"], "商业航天")
        dropped = rsba.summarize_clusters([
            {"code": "000001.SZ", "status": "no_match", "industry": "空行业", "concepts": ["空概念"]},
            {"code": "000002.SZ", "status": "insufficient_data", "industry": "元件", "concepts": ["商业航天"]},
            {"code": "000003.SZ", "status": "excluded_st", "industry": "元件", "concepts": ["商业航天"]},
            {"code": "000004.SZ", "status": "eligible", "stage_tag": "early_stage", "industry": "元件", "concepts": ["商业航天"]},
        ])
        self.assertEqual([item["name"] for item in dropped["cluster_summary"]["industries"]], ["元件"])
        self.assertEqual(dropped["cluster_summary"]["industries"][0]["sample_count"], 1)
        self.assertEqual(dropped["cluster_summary"]["concepts"][0]["sample_count"], 1)

    def test_sector_overlay_merges_fields_and_invalid_input_leaves_sample(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_industry.json").write_text(json.dumps({
                "items": [{"thscode": "881001.TI", "name": "元件"}],
            }), encoding="utf-8")
            (cache / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [{"thscode": "885001.TI", "name": "商业航天"}],
            }), encoding="utf-8")
            (cache / "constituents_881001_TI.json").write_text(json.dumps({
                "index_code": "881001.TI",
                "items": [
                    {"code": "000001.SZ", "name": "合成龙头"},
                    {"code": "000004.SZ", "name": "合成覆盖"},
                ],
            }), encoding="utf-8")
            (cache / "constituents_885001_TI.json").write_text(json.dumps({
                "index_code": "885001.TI",
                "items": [
                    {"code": "000001.SZ", "name": "合成龙头"},
                    {"code": "000004.SZ", "name": "合成覆盖"},
                ],
            }), encoding="utf-8")
            (cache / "code_sector_map.json").write_text(json.dumps({
                "000001.SZ": {"concepts": ["量子科技"]},
            }), encoding="utf-8")
            merged = rsba._load_sector_meta(cache, {
                "000001.SZ": {"industry": "  ", "concept": "数据安全"},
                "000002.SZ": {"industry": "覆盖行业", "concepts": ["信创"]},
                "000004.SZ": {"industry": "新行业", "concepts": ["量子科技"]},
            })
        self.assertEqual(merged["000001.SZ"]["industry"], "元件")
        self.assertEqual(merged["000001.SZ"]["concepts"], ["商业航天", "量子科技", "数据安全"])
        self.assertEqual(merged["000002.SZ"], {"industry": "覆盖行业", "concepts": ["信创"]})
        self.assertEqual(merged["000004.SZ"]["industry"], "新行业")
        self.assertEqual(merged["000004.SZ"]["concepts"], ["商业航天", "量子科技"])
        summary = rsba.summarize_clusters([
            {"code": "000001.SZ", "status": "invalid_input", "industry": "元件", "concepts": ["商业航天"]},
            {"code": "000002.SZ", "status": "eligible", "stage_tag": "early_stage", "industry": "元件", "concepts": ["商业航天"]},
        ])
        self.assertEqual(summary["cluster_summary"]["industries"][0]["sample_count"], 1)
        self.assertEqual(summary["cluster_summary"]["concepts"][0]["sample_count"], 1)
        only_invalid = rsba.summarize_clusters([
            {"code": "000003.SZ", "status": "invalid_input", "industry": "元件", "concepts": ["商业航天"]},
        ])
        self.assertFalse(only_invalid["cluster_meta_available"])

    def test_large_or_noise_concept_bucket_skips_tag_but_keeps_names_and_industry(self) -> None:
        self.assertEqual(rsba.MAX_CONCEPT_CONSTITUENTS, 600)
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "catalog_industry.json").write_text(json.dumps({
                "items": [{"thscode": "881001.TI", "name": "大行业"}],
            }), encoding="utf-8")
            (cache / "catalog_cn_concept.json").write_text(json.dumps({
                "items": [
                    {"thscode": "885010.TI", "name": "超级概念"},
                    {"thscode": "885011.TI", "name": "国企改革"},
                    {"thscode": "885012.TI", "name": "共封装光学(CPO)"},
                    {"thscode": "885013.TI", "name": "中型概念"},
                ],
            }), encoding="utf-8")
            mid_items = [{"code": f"{i:06d}.SZ", "name": f"中合成{i}"} for i in range(1, 508)]
            big_items = [{"code": f"{i:06d}.SZ", "name": f"合成{i}"} for i in range(1, 771)]
            (cache / "constituents_881001_TI.json").write_text(json.dumps({
                "index_code": "881001.TI",
                "items": big_items,
            }), encoding="utf-8")
            (cache / "constituents_885010_TI.json").write_text(json.dumps({
                "index_code": "885010.TI",
                "items": [{"code": "300001.SZ", "name": "大桶专属简称"}, *big_items],
            }), encoding="utf-8")
            (cache / "constituents_885011_TI.json").write_text(json.dumps({
                "index_code": "885011.TI",
                "items": [{"code": "300002.SZ", "name": "噪声简称"}],
            }), encoding="utf-8")
            (cache / "constituents_885012_TI.json").write_text(json.dumps({
                "index_code": "885012.TI",
                "items": [{"code": "300001.SZ", "name": "大桶专属简称"}],
            }), encoding="utf-8")
            (cache / "constituents_885013_TI.json").write_text(json.dumps({
                "index_code": "885013.TI",
                "items": mid_items,
            }), encoding="utf-8")
            names, meta, _dates, _added = rsba._scan_sector_cache(cache)
            wrapped_merged = rsba._load_sector_meta(
                cache,
                {"codes": {"300001.SZ": {"concepts": ["自定义大题材"]}}},
                catalog_meta=meta,
            )
        self.assertEqual(names["300001.SZ"], "大桶专属简称")
        self.assertEqual(names["300002.SZ"], "噪声简称")
        self.assertEqual(meta["000001.SZ"]["industry"], "大行业")
        self.assertEqual(meta["000001.SZ"]["concepts"], ["中型概念"])
        self.assertEqual(meta["300001.SZ"]["concepts"], ["共封装光学(CPO)"])
        self.assertEqual(meta["300002.SZ"]["concepts"], [])
        self.assertEqual(wrapped_merged["300001.SZ"]["concepts"], ["共封装光学(CPO)", "自定义大题材"])

    def test_concept_cluster_ranks_by_enrichment_while_industry_keeps_count_order(self) -> None:
        rows: list[dict[str, Any]] = []
        # 大桶概念/行业: 10 样本, 4 命中 (0.40)
        for i in range(10):
            rows.append({
                "code": f"0001{i:02d}.SZ",
                "status": "eligible" if i < 4 else "no_match",
                "stage_tag": "early_stage" if i < 4 else None,
                "industry": "大行业",
                "concepts": ["大桶概念"],
            })
        # 聚焦概念/行业: 4 样本, 3 命中 (0.75) -> 概念榜排第一, 行业榜排第二
        for i in range(4):
            rows.append({
                "code": f"0002{i:02d}.SZ",
                "status": "eligible" if i < 3 else "no_match",
                "stage_tag": "early_stage" if i < 3 else None,
                "industry": "聚焦行业",
                "concepts": ["聚焦概念"],
            })
        # 小样本高占比: 2 样本, 2 命中 (1.00, eligible < 3) -> 概念榜排在 >=3 之后
        for i in range(2):
            rows.append({
                "code": f"0003{i:02d}.SZ",
                "status": "eligible",
                "stage_tag": "early_stage",
                "industry": "小行业",
                "concepts": ["小样本概念"],
            })
        result = rsba.summarize_clusters(rows)
        self.assertEqual(
            [item["name"] for item in result["cluster_summary"]["concepts"]],
            ["聚焦概念", "大桶概念", "小样本概念"],
        )
        self.assertEqual(result["cluster_summary"]["concepts"][0]["eligible_share"], 0.75)
        self.assertEqual(
            [item["name"] for item in result["cluster_summary"]["industries"]],
            ["大行业", "聚焦行业", "小行业"],
        )

    def test_self_test_rejects_sector_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sector_map = Path(tmp) / "map.json"
            sector_map.write_text("{}", encoding="utf-8")
            with mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--self-test", "--sector-map", str(sector_map)]):
                with self.assertRaises(SystemExit):
                    rsba.main()

    def test_shared_duckdb_lock_permissions_reentrancy_retries_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_file = Path(tmp) / "sub" / "db.lock"
            with mock.patch.dict(os.environ, {dlock.ENV_DUCKDB_LOCK_PATH: str(lock_file)}):
                self.assertEqual(dlock.resolve_duckdb_lock_path(), lock_file.resolve())
                # Nested re-entry in same thread must not deadlock.
                with dlock.duckdb_file_lock() as p1:
                    with dlock.duckdb_file_lock() as p2:
                        self.assertEqual(p1, p2)
                mode = stat.S_IMODE(lock_file.stat().st_mode)
                self.assertEqual(mode, 0o600)

            # Transient DuckDB lock error retries and succeeds.
            sleeps: list[float] = []
            responses = [
                subprocess.CompletedProcess(["bash"], 1, stdout="", stderr="IO Error: Could not set lock on file"),
                subprocess.CompletedProcess(["bash"], 0, stdout='{"ok": true, "data": []}', stderr=""),
            ]
            with mock.patch.object(subprocess, "run", side_effect=responses) as run_mock:
                res = dlock.run_hithink_cmd("db", "query", "--sql", "SELECT 1", lock_path=lock_file, sleep_fn=sleeps.append)
            self.assertTrue(res["ok"])
            self.assertEqual(run_mock.call_count, 2)
            self.assertEqual(len(sleeps), 1)

            # TimeoutExpired is wrapped into RuntimeError (no raw traceback in CLI).
            with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired(["bash"], 1)):
                with self.assertRaises(RuntimeError) as ctx:
                    dlock.run_hithink_cmd("db", "query", "--sql", "SELECT 1", lock_path=lock_file)
            self.assertIn("execution failed", str(ctx.exception))

            # Non-ok JSON response raises RuntimeError.
            with mock.patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["bash"], 0, stdout='{"ok": false}', stderr=""),
            ):
                with self.assertRaises(RuntimeError):
                    dlock.run_hithink_cmd("db", "query", "--sql", "SELECT 1", lock_path=lock_file)

    def test_cli_self_test_input_file_and_mutually_exclusive_batch_flags(self) -> None:
        stdout = io.StringIO()
        with mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--self-test"]), contextlib.redirect_stdout(stdout):
            self.assertEqual(rsba.main(), 0)
        self.assertIn("self-test: ok", stdout.getvalue())

        bars = _uptrend_bars(50, step=0.008, thrust_offset=0, thrust_mult=1.7)
        with tempfile.TemporaryDirectory() as tmp:
            in_file = Path(tmp) / "stock.json"
            in_file.write_text(json.dumps(_payload(bars)), encoding="utf-8")
            stdout2 = io.StringIO()
            with mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--input", str(in_file)]), contextlib.redirect_stdout(stdout2):
                self.assertEqual(rsba.main(), 0)
            parsed = json.loads(stdout2.getvalue())
            self.assertEqual(parsed["status"], "eligible")

            # Passing batch-only flags with --input must fail fast (exit code 2), not silently ignore.
            stderr = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--input", str(in_file), "--exclude-st"]),
                contextlib.redirect_stderr(stderr),
            ):
                with self.assertRaises(SystemExit) as exit_ctx:
                    rsba.main()
            self.assertEqual(exit_ctx.exception.code, 2)
            self.assertIn("only valid with --as-of", stderr.getvalue())

    def _sector_panel_bars(
        self,
        dates: list[str],
        rate: float,
        *,
        include_ohlcv: bool = True,
    ) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        prior = 100.0
        for idx, day in enumerate(dates):
            close = 100.0 * ((1.0 + rate) ** idx)
            item: dict[str, Any] = {"date": day, "close": round(close, 6)}
            if include_ohlcv:
                item.update({
                    "open": round(prior, 6),
                    "high": round(max(prior, close) * 1.001, 6),
                    "low": round(min(prior, close) * 0.999, 6),
                    "volume": 1_000_000.0,
                    "amount": round(close * 1_000_000.0, 2),
                })
            result.append(item)
            prior = close
        return result

    def _make_sector_panel(
        self,
        as_of: str,
        *,
        count_days: int = 65,
        strong_member_codes: list[str] | None = None,
        middle_member_codes: list[str] | None = None,
        weak_member_codes: list[str] | None = None,
        ma20_scope: str | None = "ths_industry_l2_90",
        num_sectors: int = 3,
    ) -> dict[str, Any]:
        end_date = dt.date.fromisoformat(as_of)
        dates = [(end_date - dt.timedelta(days=count_days - 1 - i)).isoformat() for i in range(count_days)]

        def _members(prefix: str, rates: list[float], override_codes: list[str] | None) -> list[dict[str, Any]]:
            members = []
            for idx, rate in enumerate(rates):
                code = override_codes[idx] if (override_codes and idx < len(override_codes)) else f"{prefix}{idx:02d}.SZ"
                members.append({
                    "code": code,
                    "name": f"成员{code}",
                    "bars": self._sector_panel_bars(dates, rate, include_ohlcv=True),
                })
            return members

        strong_rates = [0.009, 0.008, 0.007] + [0.0015] * 9
        middle_rates = [0.0016] * 12
        weak_rates = [0.0004] * 12
        sectors = [
            {
                "code": "881001.TI",
                "name": "强势行业",
                "bars": self._sector_panel_bars(dates, 0.003, include_ohlcv=False),
                "members": _members("6001", strong_rates, strong_member_codes),
            },
            {
                "code": "881002.TI",
                "name": "中性行业",
                "bars": self._sector_panel_bars(dates, 0.0015, include_ohlcv=False),
                "members": _members("6002", middle_rates, middle_member_codes),
            },
            {
                "code": "881003.TI",
                "name": "弱势行业",
                "bars": self._sector_panel_bars(dates, 0.0005, include_ohlcv=False),
                "members": _members("6003", weak_rates, weak_member_codes),
            },
        ][:num_sectors]
        panel: dict[str, Any] = {
            "as_of": as_of,
            "benchmark": {
                "code": "883957.TI",
                "bars": self._sector_panel_bars(dates, 0.001, include_ohlcv=False),
            },
            "sectors": sectors,
        }
        if ma20_scope is not None:
            panel["ma20_scope"] = ma20_scope
        return panel

    def _fake_db_from_series(
        self,
        series: dict[str, list[dict[str, Any]]],
        as_of: str,
        *,
        market_dates_override: list[str] | None = None,
    ) -> Any:
        def fake_db(*args: str, lock_path: Path | None = None) -> dict[str, Any]:
            if args[:2] == ("db", "query") and "MAX(date)" in args[3]:
                return {"ok": True, "data": [{"latest_date": as_of, "as_of_rows": len(series)}]}
            if args[:2] == ("db", "query") and "SELECT DISTINCT date" in args[3]:
                self.assertNotIn("thscode IN", args[3])
                dates = (
                    market_dates_override
                    if market_dates_override is not None
                    else sorted({b["date"] for bars in series.values() for b in bars if b["date"] <= as_of})
                )
                return {"ok": True, "data": [{"date": d} for d in dates]}
            if args[:2] == ("db", "query") and "v_symbol" in args[3]:
                return {"ok": True, "data": [{"thscode": c, "name": f"合成{c[:6]}"} for c in series]}
            if args[:2] == ("db", "export"):
                out_path = Path(args[args.index("--output") + 1])
                lines = ["thscode,date,open,high,low,close,volume,amount"]
                for code in sorted(series):
                    for b in series[code]:
                        amt = b.get("amount", "")
                        lines.append(f"{code},{b['date']},{b['open']},{b['high']},{b['low']},{b['close']},{b['volume']},{amt}")
                out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
                return {"ok": True, "data": {"count": len(lines) - 1}}
            raise AssertionError(f"unexpected db call: {args}")

        return fake_db

    def test_quiet_days_consecutive_repeat_suspension_and_bias_alignment(self) -> None:
        # Repeat stock: thrust 3 days ago -> eligible on T-3, T-2, T-1, and T.
        bars_repeat = _uptrend_bars(70, step=0.008, thrust_offset=3, thrust_mult=1.8)
        # Fresh stock: thrust strictly on T -> eligible only on T.
        bars_fresh = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        as_of = bars_fresh[-1]["date"]

        # Suspended stock: triggers 6 market days before as_of, then halts 5 market sessions and resumes on as_of.
        bars_susp_ok = [dict(b) for b in _uptrend_bars(70, step=0.008, thrust_offset=6, thrust_mult=1.8)]
        # Keep index 63 (T-6) as the last pre-halt day with volume thrust; remove indices 64..68 (5 market sessions).
        # Make index 69 (as_of) have its own thrust so as_of is eligible while T-6 is outside prior 5 market sessions.
        bars_susp_ok[-1]["volume"] = 1_800_000.0
        bars_susp_ok = [*bars_susp_ok[:64], bars_susp_ok[-1]]

        # Suspended stock triggering 5 market days before as_of (index 64), halted 4 sessions (65..68), resumes on as_of.
        bars_susp_hit = [dict(b) for b in _uptrend_bars(70, step=0.008, thrust_offset=5, thrust_mult=1.8)]
        bars_susp_hit[-1]["volume"] = 1_800_000.0
        bars_susp_hit = [*bars_susp_hit[:65], bars_susp_hit[-1]]

        series = {
            "000001.SZ": bars_repeat,
            "000002.SZ": bars_fresh,
            "000003.SZ": bars_susp_ok,
            "000004.SZ": bars_susp_hit,
        }
        sector_meta = {
            "000001.SZ": {"industry": "主线行业", "concepts": ["主线概念"]},
            "000002.SZ": {"industry": "主线行业", "concepts": ["主线概念"]},
            "000003.SZ": {"industry": "主线行业", "concepts": ["主线概念"]},
            "000004.SZ": {"industry": "主线行业", "concepts": ["主线概念"]},
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(series, as_of)):
                report = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(series),
                    quiet_days=5,
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                    sector_meta=sector_meta,
                )
        self.assertEqual(report["filters"]["quiet_days"], 5)
        self.assertEqual(report["coverage"]["lookback_calendar_days"], 150)
        self.assertEqual(report["summary"]["raw_eligible_count"], 4)
        self.assertEqual(report["summary"]["excluded_repeat_count"], 2)
        self.assertEqual(report["summary"]["eligible_count"], 2)
        self.assertEqual(sorted(c["code"] for c in report["candidates"]), ["000002.SZ", "000003.SZ"])

        evals = {row["code"]: row for row in report["evaluations"]}
        self.assertEqual(evals["000001.SZ"]["status"], "excluded_repeat")
        self.assertEqual(evals["000001.SZ"]["prior_eligible_dates"], [b["date"] for b in bars_repeat[-4:-1]])
        self.assertEqual(evals["000004.SZ"]["status"], "excluded_repeat")
        self.assertEqual(evals["000004.SZ"]["prior_eligible_dates"], [bars_susp_hit[-2]["date"]])
        self.assertEqual(evals["000003.SZ"]["status"], "eligible")

        # cluster_summary retains structural eligible_count (4) while fresh_eligible_count tracks non-repeat hits (2).
        ind = report["cluster_summary"]["industries"][0]
        self.assertEqual(ind["eligible_count"], 4)
        self.assertEqual(ind["fresh_eligible_count"], 2)
        self.assertEqual(ind["sample_count"], 4)

        # Same-basis --max-ma5-bias alignment: T-1 surges past 8% bias (filtered out), T pulls back into <=8% bias -> NOT repeat.
        bars_bias = _uptrend_bars(70, step=0.008, thrust_offset=1, thrust_mult=1.8)
        prev_c = bars_bias[-3]["close"]
        surge_c = round(prev_c * 1.16, 4)
        bars_bias[-2].update({
            "open": round(prev_c * 1.01, 4),
            "low": round(prev_c * 1.005, 4),
            "close": surge_c,
            "high": round(surge_c * 1.01, 4),
        })
        t_close = round(prev_c * 1.06, 4)
        bars_bias[-1].update({
            "open": round(prev_c * 1.04, 4),
            "low": round(prev_c * 1.03, 4),
            "close": t_close,
            "high": round(t_close * 1.01, 4),
        })
        # Confirm T-1 raw evaluate() is eligible, yet filtered out by max_ma5_bias=8.0.
        raw_prev = rsba.evaluate(_payload(bars_bias[:-1]))
        self.assertEqual(raw_prev["status"], "eligible")
        self.assertGreater(raw_prev["metrics"]["ma5_bias_pct"], 8.0)
        self.assertEqual(rsba.apply_ma5_bias_filter(raw_prev, 8.0)["status"], "no_match")
        # Confirm T is eligible under max_ma5_bias=8.0.
        self.assertEqual(rsba.apply_ma5_bias_filter(rsba.evaluate(_payload(bars_bias)), 8.0)["status"], "eligible")
        is_quiet_raw, dates_raw = rsba.check_prior_quiet_window(_payload(bars_bias), 5)
        self.assertFalse(is_quiet_raw)
        self.assertIn(bars_bias[-2]["date"], dates_raw)
        is_quiet_biased, dates_biased = rsba.check_prior_quiet_window(_payload(bars_bias), 5, max_ma5_bias=8.0)
        self.assertTrue(is_quiet_biased)
        self.assertEqual(dates_biased, [])

    def test_quiet_days_validation_and_cli_input_overlay(self) -> None:
        bars = _uptrend_bars(70, step=0.008, thrust_offset=2, thrust_mult=1.8)
        payload = _payload(bars)
        for bad in (0, -1, 61, True, False):
            with self.assertRaises(ValueError):
                rsba.check_prior_quiet_window(payload, bad)  # type: ignore[arg-type]
            with self.assertRaises(ValueError):
                rsba.scan_duckdb(bars[-1]["date"], quiet_days=bad)  # type: ignore[arg-type]

        # Direct evaluate() contract remains unchanged.
        core = rsba.evaluate(payload)
        self.assertNotIn("repeat_trigger", core)
        self.assertNotIn("quiet_window_days", core)
        self.assertNotIn("prior_eligible_dates", core)

        # CLI --input --quiet-days 5 annotates repeat_trigger without mutating evaluate() itself.
        with tempfile.TemporaryDirectory() as tmp:
            rep_file = Path(tmp) / "repeat.json"
            rep_file.write_text(json.dumps(payload), encoding="utf-8")
            stdout_rep = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--input", str(rep_file), "--quiet-days", "5"]),
                contextlib.redirect_stdout(stdout_rep),
            ):
                self.assertEqual(rsba.main(), 0)
            parsed_rep = json.loads(stdout_rep.getvalue())
            self.assertEqual(parsed_rep["status"], "eligible")
            self.assertEqual(parsed_rep["quiet_window_days"], 5)
            self.assertTrue(parsed_rep["repeat_trigger"])
            self.assertEqual(parsed_rep["prior_eligible_dates"], [bars[-3]["date"], bars[-2]["date"]])

            fresh_file = Path(tmp) / "fresh.json"
            fresh_file.write_text(json.dumps(_payload(_uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8))), encoding="utf-8")
            stdout_fresh = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--input", str(fresh_file), "--quiet-days", "5"]),
                contextlib.redirect_stdout(stdout_fresh),
            ):
                self.assertEqual(rsba.main(), 0)
            parsed_fresh = json.loads(stdout_fresh.getvalue())
            self.assertFalse(parsed_fresh["repeat_trigger"])
            self.assertEqual(parsed_fresh["prior_eligible_dates"], [])

            # Invalid CLI --quiet-days exits 2.
            stderr_bad = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--input", str(fresh_file), "--quiet-days", "0"]),
                contextlib.redirect_stderr(stderr_bad),
            ):
                self.assertEqual(rsba.main(), 2)

            # --self-test rejects --quiet-days.
            with mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--self-test", "--quiet-days", "5"]):
                with self.assertRaises(SystemExit) as exit_ctx:
                    rsba.main()
            self.assertEqual(exit_ctx.exception.code, 2)

    def test_sector_gate_tag_filter_unmapped_multi_sector_and_defaults(self) -> None:
        bars_s = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_m = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_u = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_multi = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        # Slightly higher bias on strong stock to prove sector_passed=True beats lower bias unmapped/non-passed stock.
        bars_s[-1]["close"] = round(bars_s[-1]["close"] * 1.02, 4)
        bars_s[-1]["high"] = round(bars_s[-1]["close"] * 1.005, 4)
        as_of = bars_s[-1]["date"]

        # 000001.SZ is in STRONG (rank 1 RS leader) AND WEAK (verifies multi-sector picks sector_passed=True).
        # 000002.SZ is only in MIDDLE (not passed).
        # 000003.SZ is unmapped.
        # 000004.SZ is in STRONG (non-leader, index 5) AND MIDDLE.
        panel = self._make_sector_panel(
            as_of,
            strong_member_codes=["000001.SZ", "600101.SZ", "600102.SZ", "600103.SZ", "600104.SZ", "000004.SZ"],
            middle_member_codes=["000002.SZ", "000004.SZ"],
            weak_member_codes=["000001.SZ"],
            ma20_scope="custom_scope_v1",
        )
        series = {
            "000001.SZ": bars_s,
            "000002.SZ": bars_m,
            "000003.SZ": bars_u,
            "000004.SZ": bars_multi,
        }
        sector_meta = {
            "000001.SZ": {"industry": "强势行业"},
            "000002.SZ": {"industry": "中性行业"},
            "000003.SZ": {"industry": "未映射行业"},
            "000004.SZ": {"industry": "强势行业"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(series, as_of)):
                bare = rsba.scan_duckdb(as_of, codes=sorted(series), lock_path=Path(tmp) / "lock", cache_dir=Path(tmp) / "empty")
                tagged = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(series),
                    sector_panel=panel,
                    sector_gate_mode="tag",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                    sector_meta=sector_meta,
                )
                filtered = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(series),
                    sector_panel=panel,
                    sector_gate_mode="filter",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                    sector_meta=sector_meta,
                )

        # Backwards compatibility when new flags are omitted.
        self.assertFalse(bare["sector_gate"]["enabled"])
        self.assertEqual(bare["sector_gate"]["status"], "disabled")
        self.assertIsNone(bare["filters"]["quiet_days"])
        self.assertIsNone(bare["filters"]["sector_panel_as_of"])
        self.assertIsNone(bare["filters"]["sector_gate_mode"])
        self.assertEqual(bare["coverage"]["lookback_calendar_days"], 140)
        self.assertTrue(all("sector_context" not in c for c in bare["candidates"]))

        # tag mode keeps all 4 candidates, puts sector_passed=True first, mapped-not-passed second, unmapped last.
        self.assertEqual(tagged["sector_gate"]["enabled"], True)
        self.assertEqual(tagged["sector_gate"]["mode"], "tag")
        self.assertEqual(tagged["sector_gate"]["ma20_scope"], "custom_scope_v1")
        self.assertEqual(tagged["sector_gate"]["qualified_sector_count"], 1)
        self.assertEqual(tagged["sector_gate"]["sectors_total"], 3)
        self.assertEqual([c["code"] for c in tagged["candidates"]], ["000004.SZ", "000001.SZ", "000002.SZ", "000003.SZ"])
        by_code = {c["code"]: c for c in tagged["candidates"]}
        self.assertTrue(by_code["000001.SZ"]["sector_context"]["sector_passed"])
        self.assertEqual(by_code["000001.SZ"]["sector_context"]["sector_code"], "881001.TI")
        self.assertTrue(by_code["000001.SZ"]["sector_context"]["sector_is_rs_leader"])
        self.assertEqual(by_code["000001.SZ"]["sector_context"]["ma20_scope"], "custom_scope_v1")
        self.assertFalse(by_code["000004.SZ"]["sector_context"]["sector_is_rs_leader"])
        self.assertFalse(by_code["000003.SZ"]["sector_context"]["mapped"])
        self.assertEqual(tagged["summary"]["excluded_sector_gate_count"], 0)
        self.assertEqual(tagged["summary"]["excluded_sector_unmapped_count"], 0)
        self.assertEqual(tagged["summary"]["sector_unmapped_count"], 1)
        self.assertTrue(any("仅作盘后前瞻研究过滤" in u for u in tagged["uncertainties"]))

        # filter mode retains only sector_passed=True and splits excluded_sector_gate vs excluded_sector_unmapped.
        self.assertEqual(filtered["status"], "eligible")
        self.assertEqual(sorted(c["code"] for c in filtered["candidates"]), ["000001.SZ", "000004.SZ"])
        self.assertEqual(filtered["summary"]["raw_eligible_count"], 4)
        self.assertEqual(filtered["summary"]["eligible_count"], 2)
        self.assertEqual(filtered["summary"]["excluded_sector_gate_count"], 1)
        self.assertEqual(filtered["summary"]["excluded_sector_unmapped_count"], 1)
        self.assertEqual(filtered["summary"]["sector_unmapped_count"], 1)
        self.assertEqual(filtered["summary"]["status_counts"]["excluded_sector_gate"], 1)
        self.assertEqual(filtered["summary"]["status_counts"]["excluded_sector_unmapped"], 1)
        self.assertEqual(filtered["sector_gate"]["candidates_in_qualified_sectors"], 2)
        self.assertEqual(filtered["sector_gate"]["candidates_outside_qualified_sectors"], 1)
        self.assertEqual(filtered["sector_gate"]["unmapped_candidates"], 1)
        f_evals = {r["code"]: r for r in filtered["evaluations"]}
        self.assertEqual(f_evals["000002.SZ"]["status"], "excluded_sector_gate")
        self.assertEqual(f_evals["000003.SZ"]["status"], "excluded_sector_unmapped")
        self.assertFalse(f_evals["000003.SZ"]["sector_context"]["mapped"])
        # Cluster summary keeps structural hits (including excluded_sector_gate).
        mid_ind = next(x for x in filtered["cluster_summary"]["industries"] if x["name"] == "中性行业")
        self.assertEqual(mid_ind["eligible_count"], 1)
        self.assertEqual(mid_ind["fresh_eligible_count"], 1)

    def test_sector_gate_cross_day_insufficient_multi_passed_tiebreak_and_combo(self) -> None:
        bars_fresh_strong = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_fresh_mid = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_repeat_strong = _uptrend_bars(70, step=0.008, thrust_offset=2, thrust_mult=1.8)
        bars_unmapped = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        as_of = bars_fresh_strong[-1]["date"]
        series = {
            "000001.SZ": bars_fresh_strong,
            "000002.SZ": bars_fresh_mid,
            "000003.SZ": bars_repeat_strong,
            "000004.SZ": bars_unmapped,
        }

        # 1. Cross-day mismatch must raise ValueError before touching DuckDB.
        wrong_day_panel = self._make_sector_panel("2026-01-01")
        with mock.patch.object(rsba, "_run_hithink_db") as db_mock:
            with self.assertRaises(ValueError):
                rsba.scan_duckdb(as_of, sector_panel=wrong_day_panel)
        db_mock.assert_not_called()

        # 2. Fewer than 3 valid sectors -> insufficient_data fail-closed clears candidates in filter mode.
        small_panel = self._make_sector_panel(as_of, num_sectors=2, strong_member_codes=["000001.SZ"])
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(series, as_of)):
                insuff_report = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(series),
                    sector_panel=small_panel,
                    sector_gate_mode="filter",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual(insuff_report["sector_gate"]["status"], "insufficient_data")
        self.assertEqual(insuff_report["status"], "insufficient_data")
        self.assertEqual(insuff_report["candidates"], [])
        self.assertTrue(any("insufficient_data" in u for u in insuff_report["uncertainties"]))

        # 3. Deterministic tiebreak across two passed sectors: higher momentum_score wins.
        fake_srs = {
            "status": "eligible",
            "summary": {"sectors_total": 3},
            "sectors": [
                {
                    "code": "881010.TI", "name": "通过较低分", "sector_filter_passed": True,
                    "metrics": {"momentum_score": 75.0}, "sector_momentum_rank": 2,
                    "breadth": {"percentage": 60.0}, "selected_leaders": [],
                },
                {
                    "code": "881020.TI", "name": "通过较高分", "sector_filter_passed": True,
                    "metrics": {"momentum_score": 90.0}, "sector_momentum_rank": 1,
                    "breadth": {"percentage": 80.0}, "selected_leaders": [{"code": "000001.SZ"}],
                },
                {
                    "code": "881030.TI", "name": "未通过最高分", "sector_filter_passed": False,
                    "metrics": {"momentum_score": 99.0}, "sector_momentum_rank": 1,
                    "breadth": {"percentage": 40.0}, "selected_leaders": [],
                },
            ],
        }
        tie_panel = {
            "as_of": as_of,
            "sectors": [
                {"code": "881010.TI", "name": "通过较低分", "members": [{"code": "000001.SZ", "name": "甲"}]},
                {"code": "881020.TI", "name": "通过较高分", "members": [{"code": "000001.SZ", "name": "甲"}]},
                {"code": "881030.TI", "name": "未通过最高分", "members": [{"code": "000001.SZ", "name": "甲"}]},
            ],
        }
        with mock.patch.object(rsba.sector_relative_strength, "evaluate", return_value=fake_srs):
            state = rsba._build_sector_gate_state(tie_panel, as_of)
        chosen = state["stock_sector_context"]["000001.SZ"]
        self.assertEqual(chosen["sector_code"], "881020.TI")
        self.assertTrue(chosen["sector_passed"])
        self.assertTrue(chosen["sector_is_rs_leader"])
        self.assertIsNone(chosen["ma20_scope"])

        # 4. Combo: quiet_days=5 + sector_panel + sector_gate_mode="filter".
        combo_panel = self._make_sector_panel(
            as_of,
            strong_member_codes=["000001.SZ", "000003.SZ"],
            middle_member_codes=["000002.SZ"],
        )
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(series, as_of)):
                combo = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(series),
                    quiet_days=5,
                    sector_panel=combo_panel,
                    sector_gate_mode="filter",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual([c["code"] for c in combo["candidates"]], ["000001.SZ"])
        self.assertEqual(combo["summary"]["raw_eligible_count"], 4)
        self.assertEqual(combo["summary"]["excluded_repeat_count"], 1)
        self.assertEqual(combo["summary"]["excluded_sector_gate_count"], 1)
        self.assertEqual(combo["summary"]["excluded_sector_unmapped_count"], 1)
        self.assertEqual(combo["summary"]["sector_unmapped_count"], 1)
        self.assertEqual(combo["summary"]["eligible_count"], 1)
        self.assertEqual(combo["sector_gate"]["candidates_before_gate"], 3)
        self.assertEqual(combo["sector_gate"]["candidates_after_gate"], 1)

        # 5. CLI guards: --sector-gate-mode without --sector-panel must fail with exit code 2.
        for bad_args in (
            ["right_side_bull_alignment.py", "--as-of", as_of, "--sector-gate-mode", "filter"],
            ["right_side_bull_alignment.py", "--as-of", as_of, "--sector-gate-mode", "tag"],
            ["right_side_bull_alignment.py", "--self-test", "--sector-gate-mode", "tag"],
        ):
            stderr = io.StringIO()
            with mock.patch.object(sys, "argv", bad_args), contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as exit_ctx:
                    rsba.main()
            self.assertEqual(exit_ctx.exception.code, 2)

        with tempfile.TemporaryDirectory() as tmp:
            panel_file = Path(tmp) / "panel.json"
            panel_file.write_text(json.dumps(combo_panel), encoding="utf-8")
            stdout_ok = io.StringIO()
            with (
                mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(series, as_of)),
                mock.patch.object(
                    sys,
                    "argv",
                    ["right_side_bull_alignment.py", "--as-of", as_of, "--quiet-days", "5", "--sector-panel", str(panel_file), "--sector-gate-mode", "filter"],
                ),
                contextlib.redirect_stdout(stdout_ok),
            ):
                self.assertEqual(rsba.main(), 0)
            cli_parsed = json.loads(stdout_ok.getvalue())
            self.assertEqual([c["code"] for c in cli_parsed["candidates"]], ["000001.SZ"])

            # Cross-day CLI run exits 2.
            bad_panel_file = Path(tmp) / "bad_panel.json"
            bad_panel_file.write_text(json.dumps(wrong_day_panel), encoding="utf-8")
            stderr_cross = io.StringIO()
            with (
                mock.patch.object(
                    sys,
                    "argv",
                    ["right_side_bull_alignment.py", "--as-of", as_of, "--sector-panel", str(bad_panel_file)],
                ),
                contextlib.redirect_stderr(stderr_cross),
            ):
                self.assertEqual(rsba.main(), 2)

    def test_egm_blind_review_regressions(self) -> None:
        # 1. Single suspended stock with --codes must still use full-market dates from SQL DISTINCT.
        full_bars = _uptrend_bars(70, step=0.008, thrust_offset=6, thrust_mult=1.8)
        full_dates = [b["date"] for b in full_bars]
        as_of = full_dates[-1]
        bars_susp = [dict(b) for b in full_bars]
        bars_susp[-1]["volume"] = 1_800_000.0
        bars_susp = [*bars_susp[:64], bars_susp[-1]]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(
                rsba,
                "_run_hithink_db",
                side_effect=self._fake_db_from_series(
                    {"000003.SZ": bars_susp},
                    as_of,
                    market_dates_override=full_dates,
                ),
            ):
                single_res = rsba.scan_duckdb(
                    as_of,
                    codes=["000003.SZ"],
                    quiet_days=5,
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual([c["code"] for c in single_res["candidates"]], ["000003.SZ"])
        self.assertEqual(single_res["summary"]["excluded_repeat_count"], 0)

        # 2. Invalid payload / empty market_dates raise ValueError rather than silently returning (True, []).
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window("not-a-dict", 5)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window(_payload(full_bars), 5, market_dates=[])
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window(_payload(full_bars, adjust="none"), 5)

        # Short 41-bar history with quiet_days=5 emits incomplete-window uncertainty.
        short_41 = _uptrend_bars(41, step=0.009, thrust_offset=0, thrust_mult=1.8)
        short_rep = rsba.apply_quiet_window_overlay(_payload(short_41), rsba.evaluate(_payload(short_41)), 5)
        self.assertTrue(any("静默窗口校验不完整" in u for u in short_rep["uncertainties"]))
        # invalid_input gets repeat_trigger=None, and negative max_ma5_bias raises ValueError even when not eligible.
        inv_rep = rsba.apply_quiet_window_overlay({}, {"status": "invalid_input"}, 5)
        self.assertIsNone(inv_rep["repeat_trigger"])
        with self.assertRaises(ValueError):
            rsba.apply_quiet_window_overlay({}, {"status": "no_match"}, 5, max_ma5_bias=-1.0)

        # 3. Benchmark < 61 bars -> _empty_report with sectors=[]: keep sectors_total, mapped=True, sector_passed=None, errors surfaced, no unmapped inflation.
        short_bm_panel = self._make_sector_panel(as_of, strong_member_codes=["000001.SZ"])
        short_bm_panel["benchmark"]["bars"] = short_bm_panel["benchmark"]["bars"][-50:]
        fresh_series = {"000001.SZ": _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)}
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(fresh_series, as_of)):
                bm_fail = rsba.scan_duckdb(
                    as_of,
                    codes=["000001.SZ"],
                    sector_panel=short_bm_panel,
                    sector_gate_mode="filter",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual(bm_fail["status"], "insufficient_data")
        self.assertEqual(bm_fail["sector_gate"]["sectors_total"], 3)
        self.assertTrue(bm_fail["sector_gate"]["errors"])
        self.assertEqual(bm_fail["summary"]["sector_unmapped_count"], 0)
        self.assertEqual(bm_fail["summary"]["excluded_sector_gate_count"], 1)
        self.assertTrue(bm_fail["evaluations"][0]["sector_context"]["mapped"])
        self.assertIsNone(bm_fail["evaluations"][0]["sector_context"]["sector_passed"])

        # 4. Reordered srs_sectors still align by normalized sector_code; raw unrounded score breaks ties; malformed members exits 2.
        fake_reordered_srs = {
            "status": "eligible",
            "summary": {"sectors_total": 2},
            "sectors": [
                {
                    "code": "881002.ti", "name": "高原始分", "status": "eligible", "sector_filter_passed": True,
                    "metrics": {"momentum_score": 80.12344}, "sector_momentum_rank": 1,
                    "breadth": {"percentage": 70.0}, "selected_leaders": [{"code": "000001.sz"}],
                },
                {
                    "code": "881001.TI", "name": "低原始分", "status": "eligible", "sector_filter_passed": True,
                    "metrics": {"momentum_score": 80.12341}, "sector_momentum_rank": 2,
                    "breadth": {"percentage": 60.0}, "selected_leaders": [],
                },
            ],
        }
        reordered_panel = {
            "as_of": as_of,
            "sectors": [
                {"code": "881001.TI", "name": "低原始分", "members": [{"code": "000001.SZ", "name": "甲"}]},
                {"code": "881002.TI", "name": "高原始分", "members": [{"code": "000001.sz", "name": "甲"}]},
            ],
        }
        with mock.patch.object(rsba.sector_relative_strength, "evaluate", return_value=fake_reordered_srs):
            reordered_state = rsba._build_sector_gate_state(reordered_panel, as_of)
        self.assertEqual(reordered_state["stock_sector_context"]["000001.SZ"]["sector_code"], "881002.TI")
        self.assertTrue(reordered_state["stock_sector_context"]["000001.SZ"]["sector_is_rs_leader"])
        self.assertIsNone(reordered_state["ma20_scope"])

        malformed_panel = {"as_of": as_of, "sectors": [{"code": "881001.TI", "name": "坏", "members": 123}]}
        with self.assertRaises(ValueError):
            rsba._build_sector_gate_state(malformed_panel, as_of)

        # 5. End-to-end scan_duckdb with quiet_days=60 verifies lookback=260; partial panel surfaces snapshot_dates.
        partial_panel = self._make_sector_panel(as_of, strong_member_codes=["000001.SZ"])
        partial_panel["provenance"] = {"membership": {"snapshot_dates": ["2026-01-01"]}}
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(fresh_series, as_of)):
                q60 = rsba.scan_duckdb(
                    as_of,
                    codes=["000001.SZ"],
                    quiet_days=60,
                    sector_panel=partial_panel,
                    sector_gate_mode="tag",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual(q60["coverage"]["lookback_calendar_days"], 260)
        self.assertEqual(q60["sector_gate"]["status"], "partial")
        self.assertTrue(any("2026-01-01" in u for u in q60["uncertainties"]))

        # 6. CLI malformed members JSON exits 2 cleanly (no raw TypeError).
        with tempfile.TemporaryDirectory() as tmp:
            bad_members = Path(tmp) / "bad_members.json"
            bad_members.write_text(json.dumps(malformed_panel), encoding="utf-8")
            stderr_m = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--as-of", as_of, "--sector-panel", str(bad_members)]),
                contextlib.redirect_stderr(stderr_m),
            ):
                self.assertEqual(rsba.main(), 2)

    def test_coordinator_egm_p0_p1_regressions(self) -> None:
        bars_repeat = _uptrend_bars(70, step=0.008, thrust_offset=2, thrust_mult=1.8)
        as_of = bars_repeat[-1]["date"]

        # P0-1: Malformed provenance/membership/snapshot_dates fail BEFORE calling sector_relative_strength.evaluate().
        malformed_panels = [
            {"as_of": as_of, "sectors": [], "provenance": {"membership": {"snapshot_dates": None}}},
            {"as_of": as_of, "sectors": [], "provenance": {"membership": {"snapshot_dates": 123}}},
            {"as_of": as_of, "sectors": [], "provenance": {"membership": {"snapshot_dates": "2026-03-11"}}},
            {"as_of": as_of, "sectors": [], "provenance": {"membership": {"snapshot_dates": [""]}}},
            {"as_of": as_of, "sectors": [], "provenance": {"membership": "bad"}},
            {"as_of": as_of, "sectors": [], "provenance": []},
        ]
        with mock.patch.object(rsba.sector_relative_strength, "evaluate") as eval_mock:
            for bad_panel in malformed_panels:
                with self.assertRaises(ValueError):
                    rsba._build_sector_gate_state(bad_panel, as_of)
            eval_mock.assert_not_called()

        with tempfile.TemporaryDirectory() as tmp:
            bad_snap = Path(tmp) / "bad_snap.json"
            bad_snap.write_text(json.dumps(malformed_panels[0]), encoding="utf-8")
            stderr = io.StringIO()
            with (
                mock.patch.object(sys, "argv", ["right_side_bull_alignment.py", "--as-of", as_of, "--sector-panel", str(bad_snap)]),
                contextlib.redirect_stderr(stderr),
            ):
                self.assertEqual(rsba.main(), 2)

        # P0-2: check_prior_quiet_window rejects None quiet_days and market_dates=[as_of]; supports min_turnover_yuan and stop_on_first.
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window(_payload(bars_repeat), None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window(_payload(bars_repeat), 5, market_dates=[as_of])
        with self.assertRaises(ValueError):
            rsba.check_prior_quiet_window(_payload(bars_repeat), 5, min_turnover_yuan=-1.0)

        # stop_on_first=True walks newest->oldest and returns only the most recent prior trigger.
        is_q_all, dates_all = rsba.check_prior_quiet_window(_payload(bars_repeat), 5, stop_on_first=False)
        is_q_fast, dates_fast = rsba.check_prior_quiet_window(_payload(bars_repeat), 5, stop_on_first=True)
        self.assertFalse(is_q_all)
        self.assertEqual(dates_all, [bars_repeat[-3]["date"], bars_repeat[-2]["date"]])
        self.assertFalse(is_q_fast)
        self.assertEqual(dates_fast, [bars_repeat[-2]["date"]])

        # min_turnover_yuan alignment: T-2/T-1 pass chart rules but fail turnover floor, T breaks above floor -> NOT repeat!
        bars_to = [dict(b) for b in bars_repeat]
        bars_to[-3]["amount"] = 1_000_000.0
        bars_to[-2]["amount"] = 2_000_000.0
        bars_to[-1]["amount"] = 80_000_000.0
        is_q_no_to, dates_no_to = rsba.check_prior_quiet_window(_payload(bars_to), 5)
        self.assertFalse(is_q_no_to)
        self.assertEqual(len(dates_no_to), 2)
        is_q_to, dates_to = rsba.check_prior_quiet_window(_payload(bars_to), 5, min_turnover_yuan=50_000_000.0)
        self.assertTrue(is_q_to)
        self.assertEqual(dates_to, [])

        # Missing prior amount also counts as not selected under min_turnover_yuan.
        bars_to_missing = [dict(b) for b in bars_to]
        bars_to_missing[-3]["amount"] = None
        bars_to_missing[-2]["amount"] = None
        self.assertEqual(rsba.check_prior_quiet_window(_payload(bars_to_missing), 5, min_turnover_yuan=50_000_000.0), (True, []))

        # End-to-end batch scan with quiet_days + min_turnover_yuan keeps fresh breakout & removes old disclaimer.
        short_41 = _uptrend_bars(41, step=0.009, thrust_offset=0, thrust_mult=1.8)
        short_as_of = short_41[-1]["date"]
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series({"000001.SZ": bars_to}, as_of)):
                to_rep = rsba.scan_duckdb(
                    as_of,
                    quiet_days=5,
                    min_turnover_yuan=50_000_000.0,
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
            self.assertEqual([c["code"] for c in to_rep["candidates"]], ["000001.SZ"])
            self.assertEqual(to_rep["summary"]["excluded_repeat_count"], 0)
            self.assertFalse(any("未回溯对齐" in u for u in to_rep["uncertainties"]))

            # Short 41-bar candidate in batch quiet_days increments quiet_window_incomplete_count + uncertainty.
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series({"000002.SZ": short_41}, short_as_of)):
                inc_rep = rsba.scan_duckdb(
                    short_as_of,
                    quiet_days=5,
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
            self.assertEqual(inc_rep["summary"]["quiet_window_incomplete_count"], 1)
            self.assertTrue(any("quiet_days=5" in u for u in inc_rep["uncertainties"]))

        # P0-3: Missing ma20_scope returns None; concept codes (885*/886*.TI) and non-881 under ths_industry_l2_90 fail closed.
        self.assertIsNone(rsba._resolve_ma20_scope({"as_of": as_of, "sectors": []}))
        for bad_code_panel in (
            {"as_of": as_of, "sectors": [{"code": "885001.TI", "name": "概念", "members": []}]},
            {"as_of": as_of, "sectors": [{"code": "886002.TI", "name": "概念2", "members": []}]},
            {"as_of": as_of, "ma20_scope": "ths_industry_l2_90", "sectors": [{"code": "884001.TI", "name": "非L2", "members": []}]},
            {"as_of": as_of, "ma20_scope": "ths_industry_l2_90", "sectors": [{"code": "CUSTOM", "name": "自定义", "members": []}]},
        ):
            with self.assertRaises(ValueError):
                rsba._prevalidate_sector_panel(bad_code_panel, as_of)

        # P1-1: Duplicate sector codes (same or mixed case) fail closed; stale DuckDB fails BEFORE calling srs.evaluate.
        for dup_codes in (("881001.TI", "881001.TI"), ("881001.TI", "881001.ti")):
            with self.assertRaises(ValueError):
                rsba._prevalidate_sector_panel(
                    {
                        "as_of": as_of,
                        "sectors": [
                            {"code": dup_codes[0], "name": "甲", "members": []},
                            {"code": dup_codes[1], "name": "乙", "members": []},
                        ],
                    },
                    as_of,
                )

        valid_panel = self._make_sector_panel(as_of, strong_member_codes=["000001.SZ"])
        with (
            mock.patch.object(rsba, "_run_hithink_db", return_value={"ok": True, "data": [{"latest_date": "2026-01-01", "as_of_rows": 0}]}),
            mock.patch.object(rsba.sector_relative_strength, "evaluate") as eval_mock,
        ):
            with self.assertRaises(RuntimeError):
                rsba.scan_duckdb(as_of, sector_panel=valid_panel)
            eval_mock.assert_not_called()

        # P1-2: coverage.sufficient=False on filter+insufficient_data; tag+insufficient_data preserves pure technical order; symmetric sector_gate schema.
        bars_high_bias = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        bars_high_bias[-1]["close"] = round(bars_high_bias[-1]["close"] * 1.03, 4)
        bars_high_bias[-1]["high"] = round(bars_high_bias[-1]["close"] * 1.005, 4)
        bars_low_bias = _uptrend_bars(70, step=0.008, thrust_offset=0, thrust_mult=1.8)
        small_panel = self._make_sector_panel(as_of, num_sectors=2, strong_member_codes=["000001.SZ"])
        pair_series = {"000001.SZ": bars_high_bias, "000002.SZ": bars_low_bias}
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(rsba, "_run_hithink_db", side_effect=self._fake_db_from_series(pair_series, as_of)):
                bare = rsba.scan_duckdb(as_of, codes=sorted(pair_series), lock_path=Path(tmp) / "lock", cache_dir=Path(tmp) / "empty")
                filt_insuff = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(pair_series),
                    sector_panel=small_panel,
                    sector_gate_mode="filter",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
                tag_insuff = rsba.scan_duckdb(
                    as_of,
                    codes=sorted(pair_series),
                    sector_panel=small_panel,
                    sector_gate_mode="tag",
                    lock_path=Path(tmp) / "lock",
                    cache_dir=Path(tmp) / "empty",
                )
        self.assertEqual(bare["sector_gate"]["errors"], [])
        self.assertEqual(set(bare["sector_gate"].keys()), set(filt_insuff["sector_gate"].keys()))
        self.assertEqual(filt_insuff["status"], "insufficient_data")
        self.assertFalse(filt_insuff["coverage"]["sufficient"])
        # tag + insufficient_data must NOT push mapped 000001.SZ (higher bias) ahead of unmapped 000002.SZ (lower bias).
        self.assertEqual([c["code"] for c in tag_insuff["candidates"]], ["000002.SZ", "000001.SZ"])
        self.assertEqual(tag_insuff["summary"]["sector_unmapped_count"], 1)
        self.assertEqual(tag_insuff["summary"]["excluded_sector_unmapped_count"], 0)
        self.assertEqual(
            filt_insuff["summary"]["raw_eligible_count"],
            filt_insuff["summary"]["eligible_count"]
            + filt_insuff["summary"]["excluded_repeat_count"]
            + filt_insuff["summary"]["excluded_sector_gate_count"]
            + filt_insuff["summary"]["excluded_sector_unmapped_count"],
        )


if __name__ == "__main__":
    unittest.main()
