"""Offline unit tests & counter-intuitive hard red-light tests for runtime_regime_context.py."""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_duckdb_lock as rdl  # noqa: E402
import runtime_feishu_deliver as rfd  # noqa: E402
import runtime_regime_context as rrc  # noqa: E402
import runtime_research_ledger as rrl  # noqa: E402


def _make_business_dates(n_days: int, end_date: str = "2026-12-25") -> list[str]:
    """Generate n_days synthetic weekday ISO dates ending on end_date."""
    end = dt.date.fromisoformat(end_date)
    days: list[str] = []
    cur = end
    while len(days) < n_days:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur -= dt.timedelta(days=1)
    days.reverse()
    return days


def _build_synthetic_index_bars(
    dates: list[str],
    *,
    crash_end_profile: bool = True,
) -> dict[str, list[dict[str, Any]]]:
    """Build deterministic 8-index bars with realistic oscillatory history and optional 12-25 crash profile."""
    n = len(dates)
    bars: dict[str, list[dict[str, Any]]] = {}
    base_prices = {
        "883417.TI": 1200.0,
        "883418.TI": 1500.0,
        "000300.SH": 4000.0,
        "000015.SH": 3100.0,
        "000852.SH": 6000.0,
        "399006.SZ": 2200.0,
        "000688.SH": 1000.0,
        "899050.BJ": 1300.0,
    }
    phase_offsets = {
        "883417.TI": 0.0,
        "883418.TI": 1.2,
        "000300.SH": 0.3,
        "000015.SH": 0.7,
        "000852.SH": 1.6,
        "399006.SZ": 2.1,
        "000688.SH": 2.4,
        "899050.BJ": 2.8,
    }
    for code, base in base_prices.items():
        phase = phase_offsets[code]
        series: list[dict[str, Any]] = []
        for i, d in enumerate(dates):
            # Realistic A-share scale oscillation (~2.5-3.0 pp 20d spread P25/P75).
            wave = 1.0 + 0.020 * math.sin(i / 14.0 + phase) + 0.010 * math.cos(i / 5.0 - phase)
            close = base * wave
            open_px = close * 0.998
            series.append({
                "date": d,
                "open": round(open_px, 4),
                "high": round(close * 1.01, 4),
                "low": round(close * 0.99, 4),
                "close": round(close, 4),
                "volume": 1_000_000.0,
                "turnover": 5_000_000_000.0,
            })
        bars[code] = series

    if crash_end_profile and n >= 30:
        # Construct final day matching 2026-12-25 orthogonal signature:
        #   300 - 1000 ~ -3.07 pp (mid_small_cap)
        #   dual_tech - dividend ~ -11.46 pp (dividend_defense via dual-horizon resonance)
        #   large - micro ~ +7.37 pp (microcap_stampede_risk via dual-horizon resonance)
        last = n - 1
        d20 = last - 20
        d5 = last - 5
        # Anchor base prices at d20 and d5 for clean controlled spreads.
        for code in base_prices:
            p20 = bars[code][d20]["close"]
            # Make last 4 days mildly trending before final day.
            for k in range(d5, last):
                bars[code][k]["close"] = round(p20 * 1.01, 4)
                bars[code][k]["open"] = round(p20 * 1.008, 4)
        # Keep 000852.SH strong over the last 3 days so EMA_3d(300-1000) is firmly negative.
        for k in range(last - 3, last):
            bars["000852.SH"][k]["close"] = round(bars["000852.SH"][d20]["close"] * 1.09, 4)
            bars["000300.SH"][k]["close"] = round(bars["000300.SH"][d20]["close"] * 1.005, 4)

        target_ret20 = {
            "000300.SH": -3.94,
            "000852.SH": -0.87,   # 300 - 1000 = -3.07 pp
            "399006.SZ": -10.42,
            "000688.SH": -8.29,
            "000015.SH": 2.10,    # dual_tech(-9.355) - div(2.10) = -11.455 pp
            "883417.TI": -3.25,
            "883418.TI": -10.62,  # large - micro = +7.37 pp
            "899050.BJ": -9.78,
        }
        for code, r20 in target_ret20.items():
            p20 = bars[code][d20]["close"]
            cl = round(p20 * (1.0 + r20 / 100.0), 4)
            bars[code][last]["close"] = cl
            bars[code][last]["open"] = round(cl * 1.01, 4)
    return bars


class RuntimeRegimeContextTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime_dir = self.root / "runtime"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_red_light_1_orthogonal_axes_and_2026_12_25_crash_profile(self) -> None:
        """Hard red-light #1: 2 orthogonal axes + independent microcap risk have zero contradiction on 12-25."""
        dates = _make_business_dates(300, end_date="2026-12-25")
        index_bars = _build_synthetic_index_bars(dates, crash_end_profile=True)
        fixture = {
            "index_bars": index_bars,
            "duckdb_row": {
                "qfq_latest_date": "2026-12-25",
                "trade_date": "2026-12-25",
                "active_count": 5577,
                "valid_count": 5576,
                "up_count": 734,
                "down_count": 4788,
                "flat_count": 54,
                "median_pct": -3.2126,
                "le_minus_5_count": 1325,
                "turnover_yuan": 1.235e12,
                "turnover_ma20_prev_yuan": 1.6056e12,
                "ma20_prev_days": 20,
                "sc_bj_share_pct": 40.94,
                "sc_bj_ma20_prev_pct": 41.66,
            },
            "rotation_daily": {
                "as_of": "2026-12-25",
                "snapshot_id": "snap-1225",
                "universe": "ths_industry",
                "rows": [
                    {
                        "code": "881101.TI",
                        "name": "种植业",
                        "absolute_performance_pct": {"1d": -2.2, "5d": -4.3, "20d": -2.3},
                        "relative_performance_pct": {"1d": 0.8, "5d": 0.1, "20d": 1.5},
                        "leader_frequency": {"frequency_pct": 25.0},
                        "stage": {"stage": "dormant"},
                    }
                ],
            },
            "rotation_quadrant": {
                "as_of": "2026-12-25",
                "snapshot_id": "snap-1225",
                "rows": [
                    {
                        "code": "881281.TI",
                        "name": "电池",
                        "points": [
                            {"date": "2026-12-24", "x": 3.0, "y": 1.2, "quadrant": "strong_improving"},
                            {"date": "2026-12-25", "x": 1.5, "y": -1.8, "quadrant": "strong_weakening"},
                        ],
                    }
                ],
            },
        }
        fixture_path = self.root / "fixture_1225.json"
        fixture_path.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")

        res = rrc.build_regime_context(
            trade_date="2026-12-25",
            runtime_dir=self.runtime_dir,
            offline_fixture=fixture_path,
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rrc.SHANGHAI),
        )

        self.assertEqual(res["schema_version"], 1)
        self.assertEqual(res["applicable_session"], "close_only")
        self.assertEqual(res["as_of_trade_date"], "2026-12-25")
        self.assertEqual(res["qfq_latest_date"], "2026-12-25")
        self.assertFalse(res["is_stale_for_trade_date"])
        self.assertIn("不含历史退市股", res["survivorship_note"])

        sr = res["style_regime"]
        self.assertEqual(sr["calibration_mode"], "dynamic_rolling_500d")
        self.assertEqual(sr["size_axis"]["state"], "mid_small_cap")
        self.assertEqual(sr["growth_dividend_axis"]["state"], "dividend_defense")
        self.assertEqual(sr["microcap_risk"]["state"], "microcap_stampede_risk")
        self.assertIn(
            sr["growth_dividend_axis"]["trigger_reason"],
            ("raw_20d_extreme_bypass", "dual_horizon_resonance_bypass"),
        )
        self.assertIn(
            sr["microcap_risk"]["trigger_reason"],
            ("raw_20d_extreme_bypass", "dual_horizon_resonance_bypass"),
        )
        self.assertEqual(sr["personal_style_fit"], "headwind")
        self.assertIsNone(sr["dividend_ex_season_note"])

        tags = res["market_tags"]
        self.assertTrue(tags["extreme_panic_tag"])
        self.assertTrue(tags["microcap_stampede_risk"])
        self.assertIsNone(tags["weak_repair_tag"])
        self.assertEqual(tags["weak_repair_status"], "unverified")
        self.assertEqual(tags["sc_bj_flow_tag"], "normal")

        rot = res["sector_rotation"]
        self.assertEqual(rot["universe_scope"], "ths_industry_320")
        self.assertTrue(rot["observations_bypassed"])
        self.assertEqual(rot["quadrant"]["transitions"]["strong_improving_to_strong_weakening_count"], 1)

        out_file = self.runtime_dir / "regime_context_2026-12-25.json"
        self.assertTrue(out_file.is_file())
        self.assertEqual(stat.S_IMODE(out_file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.runtime_dir.stat().st_mode), 0o700)
        self.assertEqual(rfd.scan_privacy(res), [])

    def test_red_light_3_no_lookahead_anti_whipsaw_and_no_p50_exit(self) -> None:
        """Hard red-light #3: strict <= t-1 rolling quantiles, fewer switches than +-2%, zero P50 exit."""
        # 1) Anti-lookahead test: injecting extreme spikes at t+1..t+10 must NOT alter t's state or thresholds.
        raw_20 = [4.0 * math.sin(i / 8.0) + 1.5 * math.cos(i / 2.5) for i in range(320)]
        raw_5 = [2.5 * math.sin(i / 4.0) for i in range(320)]
        t = 290
        base_out = rrc.classify_style_axis_point(
            raw_20,
            raw_5,
            t,
            static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
            static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
            pos_label="large_cap",
            neutral_label="balanced",
            neg_label="mid_small_cap",
        )
        mutated_20 = list(raw_20)
        mutated_5 = list(raw_5)
        for future_i in range(t + 1, len(mutated_20)):
            mutated_20[future_i] = 500.0 if future_i % 2 == 0 else -500.0
            mutated_5[future_i] = 300.0 if future_i % 2 == 0 else -300.0
        future_mutated_out = rrc.classify_style_axis_point(
            mutated_20,
            mutated_5,
            t,
            static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
            static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
            pos_label="large_cap",
            neutral_label="balanced",
            neg_label="mid_small_cap",
        )
        self.assertEqual(base_out, future_mutated_out)
        self.assertEqual(base_out["calibration_mode"], "dynamic_rolling_500d")

        # 2) Anti-whipsaw vs legacy +-2% when spreads jitter around +-2.2% inside a wider normal regime.
        noisy_20 = [5.0 * math.sin(i / 12.0) for i in range(250)] + [
            2.3 if i % 2 == 0 else -2.3 for i in range(70)
        ]
        noisy_5 = [2.0 * math.sin(i / 6.0) for i in range(250)] + [
            0.3 if i % 2 == 0 else -0.3 for i in range(70)
        ]
        new_series = [
            rrc.classify_style_axis_point(
                noisy_20,
                noisy_5,
                idx,
                static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
                static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
                pos_label="large_cap",
                neutral_label="balanced",
                neg_label="mid_small_cap",
            )
            for idx in range(250, len(noisy_20))
        ]
        new_states = [r["state"] for r in new_series]
        legacy_states = [
            "large_cap" if x >= 2.0 else ("mid_small_cap" if x <= -2.0 else "balanced")
            for x in noisy_20[250:]
        ]
        new_switches = sum(1 for a, b in zip(new_states, new_states[1:]) if a != b)
        legacy_switches = sum(1 for a, b in zip(legacy_states, legacy_states[1:]) if a != b)
        self.assertGreater(legacy_switches, 50)
        self.assertLess(new_switches, legacy_switches * 0.2)

        # 3) Zero P50 midline exit anywhere in runtime_regime_context.py.
        source_text = (SCRIPTS_DIR / "runtime_regime_context.py").read_text(encoding="utf-8")
        self.assertNotRegex(source_text, r"[\"']p50[\"']")
        self.assertNotRegex(source_text, r"r7_quantile\([^)]*,\s*0\.50?\s*\)")

        # 4) Fallback to static_calibrated_baseline when history < 250 days.
        short_out = rrc.classify_style_axis_point(
            raw_20[:80],
            raw_5[:80],
            79,
            static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
            static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
            pos_label="large_cap",
            neutral_label="balanced",
            neg_label="mid_small_cap",
        )
        self.assertEqual(short_out["calibration_mode"], "static_calibrated_baseline")
        self.assertEqual(short_out["recalibration_due"], "2027-03-31")

        # 5) Raw 20d extreme bypass triggers zero-lag regardless of EMA_3d.
        spike_20 = [0.0] * 260 + [20.0]
        spike_5 = [0.0] * 261
        spike_out = rrc.classify_style_axis_point(
            spike_20,
            spike_5,
            260,
            static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
            static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
            pos_label="large_cap",
            neutral_label="balanced",
            neg_label="mid_small_cap",
        )
        self.assertEqual(spike_out["state"], "large_cap")
        self.assertEqual(spike_out["trigger_reason"], "raw_20d_extreme_bypass")

    def test_red_light_5_privacy_fail_closed_duckdb_lock_and_ledger_cache_integration(self) -> None:
        """Hard red-light #5: privacy gate refuses writes, DuckDB lock serializes cleanly, ledger reads index cache."""
        # 1) Privacy fail-closed refuses writing any private key or phrase.
        dirty_path = self.runtime_dir / "regime_context_2026-12-25.json"
        with self.assertRaisesRegex(RuntimeError, "privacy-refused"):
            rrc._fail_closed_privacy_write(dirty_path, {"note": "包含持仓成本不可写入"})
        self.assertFalse(dirty_path.exists())

        with self.assertRaisesRegex(RuntimeError, "privacy-refused"):
            rrc._fail_closed_privacy_write(dirty_path, {"account_id": "acct_12345"})
        self.assertFalse(dirty_path.exists())

        # 2) DuckDB lock serialization without conflict across threads.
        lock_file = self.root / "test-duckdb.lock"
        events: list[str] = []

        def _worker(tag: str) -> None:
            with rdl.duckdb_file_lock(lock_path=lock_file):
                events.append(f"enter:{tag}")
                events.append(f"exit:{tag}")

        t1 = threading.Thread(target=_worker, args=("a",))
        t2 = threading.Thread(target=_worker, args=("b",))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        self.assertEqual(len(events), 4)
        self.assertEqual(events[0].split(":")[1], events[1].split(":")[1])
        self.assertEqual(events[2].split(":")[1], events[3].split(":")[1])

        # 3) Cross-module integration: sync_index_history_cache -> evaluate_theses --index-cache-dir
        #    computes real non-null excess_vs_bench!
        trade_dates = [
            "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18",
            "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25",
        ]

        def mock_index_fetcher(thscode: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
            # Benchmark 000300.SH grows +1% per trading day.
            out = []
            px = 4000.0
            for d in trade_dates:
                day = dt.date.fromisoformat(d)
                ms = int(dt.datetime(day.year, day.month, day.day, 0, 0, tzinfo=rrc.SHANGHAI).timestamp() * 1000)
                out.append({
                    "date_ms": ms,
                    "open_price": round(px, 4),
                    "high_price": round(px * 1.01, 4),
                    "low_price": round(px * 0.99, 4),
                    "close_price": round(px * 1.01, 4),
                    "volume": 1e9,
                    "turnover": 1e11,
                })
                px *= 1.01
            return out

        _, cache_meta, idx_gaps = rrc.sync_index_history_cache(
            "2026-12-25",
            runtime_dir=self.runtime_dir,
            index_fetcher=mock_index_fetcher,
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rrc.SHANGHAI),
        )
        self.assertEqual(idx_gaps, [])
        cache_dir = Path(cache_meta["cache_dir"])
        self.assertTrue((cache_dir / "000300_SH.json").is_file())

        # Build synthetic v_daily_hfq rows where stock 300750.SZ grows +3% per day.
        hfq_rows = []
        s_px = 100.0
        for d in trade_dates:
            hfq_rows.append({"thscode": "300750.SZ", "date": d, "open": round(s_px, 4), "close": round(s_px * 1.03, 4)})
            hfq_rows.append({"thscode": "600519.SH", "date": d, "open": 100.0, "close": 100.5})
            s_px *= 1.03

        thesis = {
            "thesis_id": "th_stage_b_001",
            "ticker": "300750.SZ",
            "bucket": "accepted",
            "direction": "long",
            "entry_basis": "next_open",
            "published_date": "2026-12-15",
            "bench_code": "000300.SH",
        }
        eval_res = rrl.evaluate_theses(
            theses=[thesis],
            hfq_rows=hfq_rows,
            index_cache_dir=cache_dir,
        )
        self.assertEqual(len(eval_res["evaluations"]), 1)
        ev = eval_res["evaluations"][0]
        self.assertEqual(ev["status"], "evaluated")
        self.assertIsNone(ev["missing_reason"])
        self.assertIsNotNone(ev["excess_vs_bench"])
        self.assertIsNotNone(ev["excess_vs_bench"]["T+1"])
        self.assertIsNotNone(ev["excess_vs_bench"]["T+5"])
        self.assertGreater(ev["excess_vs_bench"]["T+5"], 0.0)

        # 4) Verify same-day cache hit makes zero network calls on second sync.
        second_calls: list[str] = []

        def fail_if_called(thscode: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
            second_calls.append(thscode)
            return mock_index_fetcher(thscode, start_ms, end_ms)

        # Seed a full 820-day range first, then verify zero refetch on same date.
        long_dates = _make_business_dates(600, end_date="2026-12-25")

        def long_fetcher(thscode: str, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
            return [
                {
                    "date_ms": int(dt.datetime.combine(dt.date.fromisoformat(d), dt.time.min, tzinfo=rrc.SHANGHAI).timestamp() * 1000),
                    "open_price": 4000.0,
                    "high_price": 4010.0,
                    "low_price": 3990.0,
                    "close_price": 4005.0,
                    "volume": 1e9,
                    "turnover": 1e11,
                }
                for d in long_dates
            ]

        rt2 = self.root / "rt_inc"
        rrc.sync_index_history_cache("2026-12-25", runtime_dir=rt2, index_fetcher=long_fetcher)
        rrc.sync_index_history_cache("2026-12-25", runtime_dir=rt2, index_fetcher=fail_if_called)
        self.assertEqual(second_calls, [])

    def test_weak_repair_dividend_season_and_separate_sector_panel_scope(self) -> None:
        """Verify weak_repair_tag, May-Jul dividend note, and separate ths_industry_l2_90 MA20 block."""
        dates = _make_business_dates(40, end_date="2026-06-15")
        index_bars = _build_synthetic_index_bars(dates, crash_end_profile=False)
        fixture = {
            "index_bars": index_bars,
            "duckdb_row": {
                "qfq_latest_date": "2026-06-15",
                "trade_date": "2026-06-15",
                "active_count": 5500,
                "valid_count": 5500,
                "up_count": 3600,
                "down_count": 1800,
                "flat_count": 100,
                "median_pct": 0.45,
                "le_minus_5_count": 20,
                "turnover_yuan": 7.5e11,
                "turnover_ma20_prev_yuan": 1.0e12,
                "ma20_prev_days": 20,
                "sc_bj_share_pct": 35.0,
                "sc_bj_ma20_prev_pct": 38.5,
            },
            "yesterday_limit_up_median_pct": -0.35,
            "rotation_daily": {"as_of": "2026-06-15", "snapshot_id": "s1", "rows": []},
            "rotation_quadrant": {"as_of": "2026-06-15", "snapshot_id": "s1", "rows": []},
        }
        fixture_path = self.root / "fixture_june.json"
        fixture_path.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")

        panel_bars_up = [{"date": f"2026-05-{i+1:02d}", "close": 10.0 + i * 0.2} for i in range(22)]
        panel_bars_dn = [{"date": f"2026-05-{i+1:02d}", "close": 20.0 - i * 0.2} for i in range(22)]
        panel_path = self.root / "sector_panel.json"
        panel_path.write_text(
            json.dumps({
                "as_of": "2026-06-15",
                "ma20_scope": "ths_industry_l2_90",
                "sectors": [
                    {
                        "code": "881101.TI",
                        "name": "半导体",
                        "members": [
                            {"code": "688001.SH", "name": "甲", "bars": panel_bars_up},
                            {"code": "688002.SH", "name": "乙", "bars": panel_bars_dn},
                        ],
                    },
                    {"code": "884001.TI", "name": "非二级忽略", "members": []},
                ],
            }),
            encoding="utf-8",
        )

        res = rrc.build_regime_context(
            trade_date="2026-06-15",
            runtime_dir=self.runtime_dir,
            offline_fixture=fixture_path,
            sector_panel_json=panel_path,
            now=dt.datetime(2026, 6, 15, 16, 0, tzinfo=rrc.SHANGHAI),
        )
        self.assertTrue(res["market_tags"]["weak_repair_tag"])
        self.assertEqual(res["market_tags"]["weak_repair_status"], "verified")
        self.assertEqual(res["market_tags"]["sc_bj_flow_tag"], "outflow")
        self.assertIsNotNone(res["style_regime"]["dividend_ex_season_note"])
        self.assertEqual(res["style_regime"]["calibration_mode"], "static_calibrated_baseline")
        self.assertEqual(res["style_regime"]["recalibration_due"], "2027-03-31")

        panel_out = res["sector_rotation"]["sector_panel_ma20"]
        self.assertIsNotNone(panel_out)
        self.assertEqual(panel_out["ma20_scope"], "ths_industry_l2_90")
        self.assertEqual(panel_out["sector_count"], 1)
        self.assertEqual(panel_out["top_ma20_breadth"][0]["ma20_breadth_pct"], 50.0)

    def test_egm_regressions_stale_breadth_future_panel_aux_isolation_and_constant_window(self) -> None:
        """EGM blind-review regressions: no cross-date tag mixing, future panel truncation, aux isolation, constant guard."""
        # 1) DuckDB stale (qfq_latest < trade_date) must refuse cross-date mixing into market_tags.
        dates = _make_business_dates(40, end_date="2026-12-25")
        bars = _build_synthetic_index_bars(dates, crash_end_profile=False)
        # Drop auxiliary 899050.BJ completely to prove core style axes do NOT break.
        bars["899050.BJ"] = []
        fixture = {
            "index_bars": bars,
            "duckdb_row": {
                "qfq_latest_date": "2026-12-24",
                "trade_date": "2026-12-24",
                "active_count": 5500,
                "valid_count": 5500,
                "up_count": 4000,
                "down_count": 1400,
                "flat_count": 100,
                "median_pct": 1.0,
                "le_minus_5_count": 10,
                "turnover_yuan": 7.0e11,
                "turnover_ma20_prev_yuan": 1.0e12,
                "ma20_prev_days": 20,
                "sc_bj_share_pct": 35.0,
                "sc_bj_ma20_prev_pct": 38.5,
            },
            "yesterday_limit_up_median_pct": -0.5,
            # Stale rotation daily (wrong date) and warming quadrant (HTTP 503) must both be rejected.
            "rotation_daily": {"as_of": "2026-12-24", "snapshot_id": "old", "rows": []},
            "rotation_quadrant": {"http_status": 503, "error_category": "warming"},
        }
        fx_path = self.root / "fx_stale.json"
        fx_path.write_text(json.dumps(fixture), encoding="utf-8")

        # Panel containing a future bar (2026-12-26) that would flip MA20 if not truncated.
        future_bars = [{"date": f"2026-11-{i+1:02d}", "close": 100.0 - i} for i in range(20)] + [
            {"date": "2026-12-25", "close": 70.0},
            {"date": "2026-12-26", "close": 500.0},
        ]
        panel_path = self.root / "future_panel.json"
        panel_path.write_text(
            json.dumps({
                "as_of": "2026-12-26",
                "sectors": [{
                    "code": "881101.TI",
                    "name": "半导体",
                    "members": [{"code": "688001.SH", "name": "甲", "bars": future_bars}],
                }],
            }),
            encoding="utf-8",
        )

        res = rrc.build_regime_context(
            trade_date="2026-12-25",
            runtime_dir=self.runtime_dir,
            offline_fixture=fx_path,
            sector_panel_json=panel_path,
            now=dt.datetime(2026, 12, 25, 16, 0, tzinfo=rrc.SHANGHAI),
        )
        self.assertTrue(res["is_stale_for_trade_date"])
        self.assertFalse(res["close_breadth"]["usable"])
        # Stale breadth must NEVER mix with today's tags.
        self.assertIsNone(res["market_tags"]["extreme_panic_tag"])
        self.assertIsNone(res["market_tags"]["weak_repair_tag"])
        self.assertEqual(res["market_tags"]["weak_repair_status"], "unverified")
        self.assertEqual(res["market_tags"]["sc_bj_flow_tag"], "unverified")
        # Core style axes still verified even though auxiliary 899050.BJ is missing.
        self.assertEqual(res["style_regime"]["status"], "verified")
        self.assertIsNone(res["style_regime"]["auxiliary_spreads_20d"]["bj50_minus_hs300_pp"])
        # Stale rotation daily and 503 warming quadrant must both be rejected.
        self.assertIsNone(res["sector_rotation"]["daily"])
        self.assertIsNone(res["sector_rotation"]["quadrant"])
        # Future panel bar (2026-12-26 close=500) must be truncated => close=70 < MA20 => 0.0%.
        panel_out = res["sector_rotation"]["sector_panel_ma20"]
        self.assertTrue(panel_out["is_stale"])
        self.assertEqual(panel_out["top_ma20_breadth"][0]["ma20_breadth_pct"], 0.0)

        # 2) Degenerate constant window (all 0.0) must NOT falsely trigger extreme bypass.
        const_20 = [0.0] * 260
        const_5 = [0.0] * 260
        const_out = rrc.classify_style_axis_point(
            const_20,
            const_5,
            259,
            static_20d=rrc.STATIC_STYLE_BASELINES_20D["hs300_minus_csi1000"],
            static_5d=rrc.STATIC_STYLE_BASELINES_5D["hs300_minus_csi1000"],
            pos_label="large_cap",
            neutral_label="balanced",
            neg_label="mid_small_cap",
        )
        self.assertEqual(const_out["state"], "balanced")
        self.assertEqual(const_out["trigger_reason"], "ema3_quantile")
        self.assertFalse(rrc.is_high_beta_board(".BJ"))


if __name__ == "__main__":
    unittest.main()
