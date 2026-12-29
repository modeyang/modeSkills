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


if __name__ == "__main__":
    unittest.main()
