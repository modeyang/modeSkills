"""Offline unit tests and 5 counter-intuitive hard red-light tests for Stage A closed-loop tools."""
from __future__ import annotations

import datetime as dt
import json
import multiprocessing
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_duckdb_lock as rdl  # noqa: E402
import runtime_feishu_deliver as rfd  # noqa: E402
import runtime_public_market as rpm  # noqa: E402
import runtime_research_ledger as rrl  # noqa: E402
import runtime_state_chain as rsc  # noqa: E402


def _mp_lock_worker(lock_path_str: str, counter_path_str: str, iterations: int) -> None:
    """Subprocess worker for Red-Light #4 cross-process flock contention test."""
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    import runtime_duckdb_lock as local_rdl

    counter_file = Path(counter_path_str)
    for _ in range(iterations):
        with local_rdl.duckdb_file_lock(lock_path=lock_path_str):
            current = int(counter_file.read_text(encoding="utf-8").strip() or "0")
            time.sleep(0.005)
            counter_file.write_text(str(current + 1), encoding="utf-8")


class StageAResearchLedgerAndRedLightsTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime_dir = self.root / "runtime"
        self.investrag_root = self.root / "INVESTRAG"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -------------------------------------------------------------- Red-Light #1: Adjustment Precision
    def test_red_light_1_hfq_adjustment_precision_10_for_10_plus_dividend(self) -> None:
        """Hard red-light #1: synthetic 10-for-10 bonus + 1.0 CNY dividend yields <0.01% error on v_daily_hfq."""
        # Pre-ex-date raw price = 20.00 CNY. Ex-date (T+2): 10送10 + 派息 1.0 元 -> ex_ref = (20 - 1) / 2 = 9.50.
        # Back-adjust factor after ex-date: 20.0 / 9.5 = 2.1052631578947367.
        # On T+5, raw close rises +10% above ex_ref to 10.45 -> true total return = +10.0000%.
        factor = 20.0 / 9.5
        dates = [f"2026-11-{d:02d}" for d in range(2, 10)]  # 8 trading days
        # Unadjusted raw closes: 20.0, 20.0, 9.5, 9.8, 10.0, 10.45, 10.50, 10.60
        raw_bars = [
            (dates[0], 20.0, 20.0, 1.0),          # anchor day (T+0)
            (dates[1], 20.0, 20.2, 1.0),          # T+1
            (dates[2], 9.50, 9.60, factor),       # T+2 (ex-date: 10送10 + 派1元)
            (dates[3], 9.60, 9.80, factor),       # T+3
            (dates[4], 9.80, 10.00, factor),      # T+4
            (dates[5], 10.10, 10.45, factor),     # T+5 -> hfq close = 10.45 * (20/9.5) = 22.0 exactly (+10%)
            (dates[6], 10.45, 10.50, factor),
            (dates[7], 10.50, 10.60, factor),
        ]
        hfq_rows: list[dict[str, Any]] = []
        for day, o_raw, c_raw, mult in raw_bars:
            hfq_rows.append({"thscode": "600519.SH", "date": day, "open": o_raw * mult, "close": c_raw * mult})
            # Flat benchmark market stock (0% return)
            hfq_rows.append({"thscode": "000001.SZ", "date": day, "open": 10.0, "close": 10.0})

        # Confirm static qfq drift hazard: old static qfq(20.0) vs post-ex raw/new-qfq(10.45) drifts by -57.75pp!
        naive_static_qfq_error = abs((10.45 / 20.0 - 1.0) - 0.10)
        self.assertGreater(naive_static_qfq_error, 0.50)

        rec = rrl.record_thesis(
            {
                "author_handle": "@quant_tester",
                "source_url": "https://example.com/post/1",
                "published_at": "2026-11-02T08:30:00+08:00",  # pre-market -> same_day_open
                "ticker": "600519.SH",
                "bench_code": "881101.TI",
                "bucket": "accepted",
                "falsification_rule": "跌破成本止损",
            },
            runtime_dir=self.runtime_dir,
            trading_dates=set(dates),
        )
        self.assertEqual(rec["entry_basis"], "same_day_open")

        # Also verify static qfq price is rejected at record time.
        with self.assertRaises(ValueError):
            rrl.record_thesis(
                {
                    "author_handle": "@quant_tester",
                    "source_url": "https://example.com/post/2",
                    "published_at": "2026-11-02T08:30:00+08:00",
                    "ticker": "600519.SH",
                    "bucket": "accepted",
                    "falsification_rule": "跌破成本止损",
                    "qfq_price": 20.0,
                },
                runtime_dir=self.runtime_dir,
                trading_dates=set(dates),
            )

        ev = rrl.evaluate_theses(runtime_dir=self.runtime_dir, hfq_rows=hfq_rows)
        self.assertEqual(ev["price_basis"], "v_daily_hfq")
        self.assertIn("退市", ev["survivorship_note"])
        item = ev["evaluations"][0]
        self.assertEqual(item["anchor_date"], "2026-11-02")
        self.assertLess(abs(item["returns"]["T+5"] - 0.10), 0.0001)  # < 0.01% error!
        self.assertLess(abs(item["excess_vs_all_a_median"]["T+5"] - 0.05), 0.0001)  # median of [0.10, 0.0] = 0.05
        self.assertIsNone(item["excess_vs_bench"])
        self.assertEqual(item["missing_reason"], "index_history_not_cached")

    # -------------------------------------------------------------- Red-Light #2: Zero Lookahead
    def test_red_light_2_zero_lookahead_intraday_and_post_close_theses(self) -> None:
        """Hard red-light #2: 10:30 run never touches DuckDB/close-pool; 21:00/weekend posts force next_open."""
        seen_cmds: list[list[str]] = []

        def fake_ht(args: list[str], timeout: float = 18.0) -> dict[str, Any]:
            seen_cmds.append(list(args))
            if args[:2] == ["market", "snapshot"]:
                return {"total": 4200, "item": [{"thscode": f"{i:06d}.SZ", "price_change_ratio_pct": 0.1, "turnover": 1e6} for i in range(4200)]}
            if args[:2] == ["index", "snapshot"]:
                return {"item": [{"thscode": c, "last_price": 3000, "prev_price": 3000, "open_price": 3000, "high_price": 3000, "low_price": 3000, "price_change_ratio_pct": 0.0, "turnover": 1e10} for c, _, _ in rpm.CORE_INDICES]}
            if args[:2] == ["special", "limit-up-pool"] and "--date-ms" in args:
                return {"item": [{"thscode": "000001.SZ", "name": "样本A", "is_st": False, "is_new": False, "continue_day_cnt": 2}], "pagination": {"total": 1, "pages": 1}}
            if args[:2] == ["special", "limit-up-pool"]:
                return {"item": [], "pagination": {"total": 0, "pages": 1}}
            if args[:2] == ["special", "limit-down-pool"]:
                return {"item": [], "pagination": {"total": 0, "pages": 1}}
            if args[:2] == ["special", "limit-break-pool"]:
                return {"item": [{"thscode": "000002.SZ", "name": "炸板股"}], "pagination": {"total": 1, "pages": 1}}
            raise AssertionError(args)

        def heatmap_down(url: str, **k: Any) -> str:
            raise OSError("down")

        snap = rpm.collect_public_market(
            mode="breadth",
            slot="10:30",
            trade_date="2026-12-25",
            prev_trade_date="2026-12-24",
            runtime_dir=self.runtime_dir,
            hithink_call=fake_ht,
            http_get=heatmap_down,
            now=dt.datetime(2026, 12, 25, 10, 30, tzinfo=rpm.SHANGHAI),
            sleep_fn=lambda _: None,
        )
        # Never calls DuckDB (`db` / `data`) during 10:30 intraday run.
        self.assertFalse(any(rdl.needs_duckdb_lock(cmd) for cmd in seen_cmds))
        # Never writes today's close pool cache during 10:30 intraday run.
        self.assertFalse((self.runtime_dir / "pools_2026-12-25.json").exists())
        # Provisional morning slot suppresses false relay red light despite 0% 2+ promo and 100% break rate.
        self.assertTrue(snap["flags"]["promotion_2plus_provisional"])
        self.assertFalse(snap["flags"]["red_relay_hit"])
        self.assertFalse(snap["flags"]["any_red_light_hit"])

        # 21:00 post-close post MUST force next_open and reject same_day_close / same_day_open
        res_post = rrl.record_thesis(
            {
                "author_handle": "@post_close_author",
                "source_url": "https://example.com/2100",
                "published_at": "2026-12-25T21:00:00+08:00",
                "ticker": "300750.SZ",
                "bucket": "accepted",
                "falsification_rule": "放量跌破前低",
            },
            runtime_dir=self.runtime_dir,
            trading_dates={"2026-12-25", "2026-12-28"},
        )
        self.assertEqual(res_post["entry_basis"], "next_open")

        for forbidden_basis in ("same_day_close", "same_day_open"):
            with self.subTest(post_close_forbidden=forbidden_basis):
                with self.assertRaises(ValueError) as ctx:
                    rrl.record_thesis(
                        {
                            "author_handle": "@post_close_author",
                            "source_url": "https://example.com/2100-bad",
                            "published_at": "2026-12-25T21:00:00+08:00",
                            "ticker": "300750.SZ",
                            "bucket": "accepted",
                            "entry_basis": forbidden_basis,
                            "falsification_rule": "跌破支撑",
                        },
                        runtime_dir=self.runtime_dir,
                        trading_dates={"2026-12-25", "2026-12-28"},
                    )
                self.assertIn("lookahead_violation", str(ctx.exception))

        # Weekend non-trading day (2026-12-26 Saturday) MUST reject same_day_close
        with self.assertRaises(ValueError):
            rrl.record_thesis(
                {
                    "author_handle": "@weekend_author",
                    "source_url": "https://example.com/sat",
                    "published_at": "2026-12-26T10:00:00+08:00",
                    "ticker": "300750.SZ",
                    "bucket": "rejected",
                    "entry_basis": "same_day_close",
                    "falsification_rule": "跌破支撑",
                },
                runtime_dir=self.runtime_dir,
                trading_dates={"2026-12-25", "2026-12-28"},
            )

        # Intraday 10:30 post MUST reject same_day_open (cannot buy at 09:30 open retroactively)
        with self.assertRaises(ValueError):
            rrl.record_thesis(
                {
                    "author_handle": "@intraday_author",
                    "source_url": "https://example.com/1030",
                    "published_at": "2026-12-25T10:30:00+08:00",
                    "ticker": "300750.SZ",
                    "bucket": "accepted",
                    "entry_basis": "same_day_open",
                    "falsification_rule": "跌破支撑",
                },
                runtime_dir=self.runtime_dir,
                trading_dates={"2026-12-25", "2026-12-28"},
            )

    # -------------------------------------------------------------- Red-Light #3: Exhaustive State Machine & ST Regex
    def test_red_light_3_exhaustive_state_machine_and_st_regex(self) -> None:
        """Hard red-light #3: enumerate all market regimes (0 holes, 0 false red) + ST regex precision."""
        valid_lights = {"red", "yellow", "green"}

        # 1. 12-24 chop -> yellow (even with high break_rate=0.40 when promo_2plus=0.50 >= 0.20)
        f_chop = rpm.evaluate_hard_flags(
            {"down_ratio": 0.48, "median_pct": 0.05},
            {"break_rate": 0.40, "promotion_2plus_rate": 0.50, "promotion_2plus_status": "verified"},
            mode="close",
            slot="15:00",
        )
        self.assertIn(f_chop["market_light"], valid_lights)
        self.assertEqual(f_chop["market_light"], "yellow")
        self.assertFalse(f_chop["any_red_light_hit"])

        # 2. 12-25 freeze (down_ratio > 0.70 and median <= -1.0) -> red
        f_freeze = rpm.evaluate_hard_flags(
            {"down_ratio": 0.87, "median_pct": -3.21},
            {"break_rate": 0.34, "promotion_2plus_rate": 0.25, "promotion_2plus_status": "verified"},
            mode="close",
            slot="15:00",
        )
        self.assertEqual(f_freeze["market_light"], "red")
        self.assertTrue(f_freeze["red_breadth_hit"])

        # 3. Large-cap up / micro-cap crash split (indices up, but All-A down_ratio=0.78, median=-1.45) -> red
        f_split = rpm.evaluate_hard_flags(
            {"down_ratio": 0.78, "median_pct": -1.45},
            {"break_rate": 0.20, "promotion_2plus_rate": 0.40, "promotion_2plus_status": "verified"},
            mode="breadth",
            slot="14:40",
        )
        self.assertEqual(f_split["market_light"], "red")
        self.assertTrue(f_split["red_breadth_hit"])

        # 4. Empty yesterday limit-up pool (denominator == 0) -> None + empty_prev_pool, ZERO false red light!
        promo_empty = rpm.compute_promotion_rates(
            today_ex_lu=[{"thscode": "000001.SZ", "continue_day_cnt": 1}],
            prev_ex_lu=[],
            prev_trade_date="2026-12-24",
        )
        self.assertIsNone(promo_empty["promotion_1to2_rate"])
        self.assertEqual(promo_empty["promotion_1to2_status"], "empty_prev_pool")
        self.assertIsNone(promo_empty["promotion_2plus_rate"])
        self.assertEqual(promo_empty["promotion_2plus_status"], "empty_prev_pool")
        f_empty = rpm.evaluate_hard_flags(
            {"down_ratio": 0.40, "median_pct": 0.30},
            {"break_rate": 0.50, **promo_empty},
            mode="close",
            slot="15:00",
        )
        self.assertFalse(f_empty["red_relay_hit"])
        self.assertEqual(f_empty["market_light"], "yellow")

        # 5. Shrinking-volume weak repair -> rolling green light MUST be not_hit -> yellow
        def _state_obs(day: str, med: float, turn: float, ml: float | None, ml_st: str = "verified") -> dict[str, Any]:
            return {
                "trade_date": day,
                "captured_at": f"{day}T15:00:00+08:00",
                "mode": "close",
                "slot": "15:00",
                "source_chain": {"breadth": "hithink-finance", "indices": "hithink-finance", "pools": "hithink-finance", "sectors": "sector-heatmap"},
                "degraded": False,
                "usable_as_baseline": True,
                "breadth": {"valid_count": 5000, "median_pct": med, "down_ratio": 0.30, "turnover_yuan": turn},
                "indices": [],
                "pools": {"limit_up_count": 50, "break_rate": 0.20},
                "sectors": {
                    "industry": {"top": [], "bottom": [], "count": 0},
                    "concept": {"top": [], "bottom": [], "count": 0},
                    "mainline_breadth_ratio": ml,
                    "mainline_breadth_status": ml_st,
                },
                "flags": {"red_breadth_hit": False, "red_relay_hit": False, "any_red_light_hit": False},
                "gaps": [],
            }

        shrink_dir = self.root / "state_shrink"
        rsc.append_observation(_state_obs("2026-12-21", 0.3, 1.5e12, 0.70), runtime_dir=shrink_dir)
        rsc.append_observation(_state_obs("2026-12-22", 0.8, 1.2e12, 0.72), runtime_dir=shrink_dir)
        res_shrink = rsc.append_observation(_state_obs("2026-12-23", 0.9, 1.0e12, 0.75), runtime_dir=shrink_dir)
        self.assertEqual(res_shrink["rolling_3d"]["green_light_status"], "not_hit")
        self.assertEqual(res_shrink["market_light"], "yellow")

        # 6. Broad rally without mainline (mainline <= 60%) -> not_hit -> yellow
        no_ml_dir = self.root / "state_no_mainline"
        rsc.append_observation(_state_obs("2026-12-21", 0.4, 1.0e12, 0.55), runtime_dir=no_ml_dir)
        rsc.append_observation(_state_obs("2026-12-22", 0.9, 1.2e12, 0.58), runtime_dir=no_ml_dir)
        res_no_ml = rsc.append_observation(_state_obs("2026-12-23", 1.1, 1.5e12, 0.60), runtime_dir=no_ml_dir)
        self.assertEqual(res_no_ml["rolling_3d"]["green_light_status"], "not_hit")
        self.assertEqual(res_no_ml["market_light"], "yellow")

        # 7. True green light (2d median > 0.5 + volume expansion + 3d mainline > 60%) -> green
        green_dir = self.root / "state_green"
        rsc.append_observation(_state_obs("2026-12-21", 0.3, 1.0e12, 0.65), runtime_dir=green_dir)
        rsc.append_observation(_state_obs("2026-12-22", 0.7, 1.2e12, 0.68), runtime_dir=green_dir)
        res_green = rsc.append_observation(_state_obs("2026-12-23", 0.9, 1.4e12, 0.74), runtime_dir=green_dir)
        self.assertEqual(res_green["rolling_3d"]["green_light_status"], "hit")
        self.assertEqual(res_green["market_light"], "green")

        # ST / New regex verification: zero false positives on normal stocks & 100% detection of 2026-12-25 ST limit-downs
        normal_names = [
            "TCL科技", "XD中国交", "XD广汇能", "星环科技-U", "思特威-W",
            "浦发银行", "宁德时代", "中兴通讯", "三川智慧", "远东传动",
            "格尔软件", "中国平安", "北方华创", "CRRC测试", "NBI科技",
        ]
        for name in normal_names:
            with self.subTest(normal_name=name):
                self.assertFalse(rpm.is_st_or_new_name(name), f"false positive ST/new match on {name}")

        st_and_new_names_20261225 = [
            "ST明诚", "*ST利源", "ST合力泰", "*ST赛为", "ST海龙", "ST加加",
            "ST国晟", "ST瑞贝卡", "ST太重", "ST天山", "ST晨鸣", "*ST正平",
            "*ST特迅", "ST复华", "*ST实达", "ST云动", "*ST天宜", "ST云网",
            "*ST启环", "*ST发展", "*ST欢瑞", "*ST华西", "*ST亿晶", "ST高发",
            "S*ST前锋", "SST中纺", "退市整理退", "N羲禾", "C优邦",
        ]
        for name in st_and_new_names_20261225:
            with self.subTest(st_or_new_name=name):
                self.assertTrue(rpm.is_st_or_new_name(name), f"missed ST/new match on {name}")

    # -------------------------------------------------------------- Red-Light #4: Concurrency & SLA
    def test_red_light_4_duckdb_lock_concurrency_and_non_duckdb_nonblocking_sla(self) -> None:
        """Hard red-light #4: multi-thread + multi-process flock has 0 lock conflicts; remote calls never block."""
        lock_file = self.root / "test-hithink-db.lock"
        counter_file = self.root / "counter.txt"
        counter_file.write_text("0", encoding="utf-8")

        # Multi-thread contention: 8 threads x 5 increments = 40 exact increments
        active_holders = 0
        max_concurrent = 0
        guard = threading.Lock()

        def thread_task(_: int) -> None:
            nonlocal active_holders, max_concurrent
            for _ in range(5):
                with rdl.duckdb_file_lock(lock_path=lock_file):
                    with guard:
                        active_holders += 1
                        max_concurrent = max(max_concurrent, active_holders)
                    val = int(counter_file.read_text(encoding="utf-8").strip())
                    time.sleep(0.002)
                    counter_file.write_text(str(val + 1), encoding="utf-8")
                    with guard:
                        active_holders -= 1

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(thread_task, range(8)))
        self.assertEqual(max_concurrent, 1)
        self.assertEqual(int(counter_file.read_text(encoding="utf-8").strip()), 40)

        # Multi-process contention: 4 processes x 4 increments = +16 -> 56 exact
        ctx = multiprocessing.get_context("spawn")
        procs = [
            ctx.Process(target=_mp_lock_worker, args=(str(lock_file), str(counter_file), 4))
            for _ in range(4)
        ]
        for p in procs:
            p.start()
        for p in procs:
            p.join(timeout=15)
            self.assertEqual(p.exitcode, 0)
        self.assertEqual(int(counter_file.read_text(encoding="utf-8").strip()), 56)

        # Non-DuckDB remote commands MUST NOT block while DuckDB lock is held!
        def fake_remote_runner(argv: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
            time.sleep(0.05)
            return subprocess.CompletedProcess(argv, 0, '{"ok":true,"data":{}}', "")

        with rdl.duckdb_file_lock(lock_path=lock_file):
            t0 = time.monotonic()
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [
                    pool.submit(
                        rdl.run_hithink_command,
                        cmd,
                        lock_path=lock_file,
                        runner=fake_remote_runner,
                    )
                    for cmd in (
                        ["special", "limit-up-pool"],
                        ["index", "catalog", "--tag", "industry"],
                        ["market", "snapshot", "--limit", "100"],
                        ["market", "calendar"],
                    )
                ]
                for f in futs:
                    self.assertEqual(f.result(timeout=2.0).returncode, 0)
            elapsed = time.monotonic() - t0
        # 4 concurrent 50ms remote calls finish well under serial sum (200ms) while lock is held!
        self.assertLess(elapsed, 0.18)

    # -------------------------------------------------------------- A2 Closed-Loop Tests + Red-Light #5
    def test_write_card_t2_egm_hard_gate_and_source_scorecard_and_theses_evaluation(self) -> None:
        """Verify write-card T2 hard gate, source_ledger validation, author-scorecard, suspension shift & bench cache."""
        base_card = {
            "review_tier": "T2",
            "egm_blind_review_passed": False,
            "author_handle": "@research_kol",
            "source_url": "https://example.com/report/1",
            "published_at": "2026-12-25T08:45:00+08:00",
            "tickers": ["688185.SH"],
            "error_tags": ["OLD_NEWS_REPACK"],
            "verdict": "partial",
            "falsification_rule": "临床三期数据不及预期",
            "title": "康希诺跟踪",
        }

        # Writing to 01_sources/research/companies succeeds without promotion
        res_src = rrl.write_research_card(base_card, output_root=self.investrag_root, promote_signal=False)
        self.assertEqual(res_src["status"], "written")
        self.assertTrue(Path(res_src["card_path"]).is_file())
        self.assertIsNone(res_src["signal_path"])

        # Hard gate: T2 with egm_blind_review_passed=False MUST be physically refused from 03_memory/signals/
        with self.assertRaises(rrl.GateRejectionError) as ctx:
            rrl.write_research_card(base_card, output_root=self.investrag_root, promote_signal=True)
        self.assertEqual(ctx.exception.code, "T2_REQUIRES_EGM_BLIND_REVIEW")
        self.assertFalse((self.investrag_root / "03_memory" / "signals").exists())

        # CLI exit code must be non-zero (2) on gate rejection
        card_json = self.root / "t2_unreviewed.json"
        card_json.write_text(json.dumps(base_card, ensure_ascii=False), encoding="utf-8")
        rc_blocked = rrl.main(["write-card", "--input", str(card_json), "--output-root", str(self.investrag_root), "--promote-signal"])
        self.assertEqual(rc_blocked, 2)

        # Once egm_blind_review_passed=True, promotion to 03_memory/signals/ is permitted
        passed_card = {**base_card, "egm_blind_review_passed": True, "verdict": "accepted", "error_tags": []}
        res_prom = rrl.write_research_card(passed_card, output_root=self.investrag_root, promote_signal=True)
        self.assertIsNotNone(res_prom["signal_path"])
        assert res_prom["signal_path"] is not None
        self.assertTrue(Path(res_prom["signal_path"]).is_file())
        card_text = Path(res_prom["signal_path"]).read_text(encoding="utf-8")
        self.assertIn("egm_blind_review_passed: true", card_text)
        self.assertIn("falsification_rule:", card_text)

        # Privacy red-light on research ledger: reject private fields & Chinese private phrases
        with self.assertRaises(ValueError):
            rrl.record_source(
                {
                    "author_handle": "@kol",
                    "source_url": "https://example.com/p",
                    "published_at": "2026-12-25T10:00:00+08:00",
                    "verdict": "accepted",
                    "error_tags": [],
                    "note": "我的持仓成本是 20 元",
                },
                runtime_dir=self.runtime_dir,
            )

        # Invalid error_tag / verdict rejected
        with self.assertRaises(ValueError):
            rrl.record_source(
                {
                    "author_handle": "@kol",
                    "source_url": "https://example.com/p",
                    "published_at": "2026-12-25T10:00:00+08:00",
                    "verdict": "accepted",
                    "error_tags": ["MADE_UP_TAG"],
                },
                runtime_dir=self.runtime_dir,
            )

        # Record 3 sources -> author-scorecard suppresses fake win rate (<10) but shows red flags
        for i, (verdict, tags) in enumerate([
            ("falsified", ["WRONG_TICKER", "TECH_FACT_ERROR"]),
            ("noise", ["UNVERIFIED_RUMOR"]),
            ("accepted", []),
        ]):
            rrl.record_source(
                {
                    "author_handle": "@SampleKOL",
                    "source_url": f"https://example.com/{i}",
                    "published_at": f"2026-12-2{i + 1}T10:00:00+08:00",
                    "verdict": verdict,
                    "error_tags": tags,
                },
                runtime_dir=self.runtime_dir,
            )
        sc = rrl.author_scorecard("samplekol", runtime_dir=self.runtime_dir)
        self.assertEqual(sc["total_reviewed"], 3)
        self.assertEqual(sc["win_rate_status"], "insufficient_sample")
        self.assertIsNone(sc["accepted_rate"])
        self.assertTrue(sc["has_red_flags"])
        self.assertEqual(sc["error_tag_counts"]["WRONG_TICKER"], 1)

        # Thesis with next_open (T+0_intraday), suspension shift, and offline index benchmark cache
        days = [f"2026-11-{d:02d}" for d in range(1, 25)]
        hfq_rows: list[dict[str, Any]] = []
        idx_bars: list[dict[str, Any]] = []
        for idx, d in enumerate(days):
            idx_bars.append({"date": d, "open": 1000.0 + idx * 5.0, "close": 1002.0 + idx * 5.0})
            # Market peer present every day
            hfq_rows.append({"thscode": "000001.SZ", "date": d, "open": 10.0, "close": 10.0})
            # Target stock suspended on days[6] (nominal T+5 from anchor days[1]), resumes on days[7]
            if idx == 6:
                continue
            hfq_rows.append({"thscode": "300750.SZ", "date": d, "open": 100.0 + idx, "close": 103.0 + idx})

        idx_cache_dir = self.root / "idx_cache"
        idx_cache_dir.mkdir()
        (idx_cache_dir / "881101_TI.json").write_text(json.dumps({"bars": idx_bars}), encoding="utf-8")

        rrl.record_thesis(
            {
                "author_handle": "@SampleKOL",
                "source_url": "https://example.com/t1",
                "published_at": "2026-11-01T20:00:00+08:00",  # post-close -> next_open on 2026-11-02
                "ticker": "300750.SZ",
                "bucket": "rejected",
                "bench_code": "881101.TI",
                "falsification_rule": "跌破年线",
            },
            runtime_dir=self.runtime_dir,
            trading_dates=set(days),
        )
        ev = rrl.evaluate_theses(
            runtime_dir=self.runtime_dir,
            hfq_rows=hfq_rows,
            index_cache_dir=idx_cache_dir,
        )
        row = ev["evaluations"][0]
        self.assertEqual(row["anchor_date"], "2026-11-02")
        self.assertTrue(row["suspended_shifted"])
        self.assertEqual(row["horizon_dates"]["T+5"], "2026-11-08")  # shifted from suspended 2026-11-07
        self.assertAlmostEqual(row["T+0_intraday"], round((104.0 / 101.0) - 1.0, 6))
        self.assertIsNotNone(row["excess_vs_bench"])
        self.assertIsNone(row["missing_reason"])
        self.assertEqual(ev["buckets"]["rejected"]["count"], 1)
        self.assertEqual(ev["buckets"]["accepted"]["count"], 0)
        self.assertEqual(ev["buckets"]["rejected"]["summary_status"], "insufficient_sample")

    def test_egm_blind_review_regressions(self) -> None:
        """Regression suite for all P0/P1 findings caught during EGM blind review."""
        # 1. BJ 920xxx code inference must map to .BJ (not .SH)
        self.assertEqual(rpm._infer_thscode("920001"), "920001.BJ")
        self.assertEqual(rpm._infer_thscode("600519"), "600519.SH")
        self.assertEqual(rpm._infer_thscode("000001"), "000001.SZ")

        # 2. Enhanced NFKC ST/delisting/new regex + fail-closed empty name gap
        self.assertTrue(rpm.is_st_or_new_name("退市商城"))
        self.assertTrue(rpm.is_st_or_new_name("DR*ST利源"))
        self.assertTrue(rpm.is_st_or_new_name("XRST明诚"))
        self.assertTrue(rpm.is_st_or_new_name("＊ＳＴ利源"))
        self.assertTrue(rpm.is_st_or_new_name("Ｎ羲禾"))
        self.assertTrue(rpm.is_st_or_new_name("某某退-U"))
        self.assertFalse(rpm.is_st_or_new_name("万科Ａ"))
        self.assertFalse(rpm.is_st_or_new_name("S佳通"))
        self.assertFalse(rpm.is_st_or_new_name("XD中国交"))
        self.assertFalse(rpm.is_st_or_new_name("TCL科技"))

        # Fail-closed empty-name gap detection on limit-down-pool
        pool_missing = rpm.collect_pools_leg(
            hithink_call=lambda args, timeout=18.0: {
                "item": [{"thscode": "000001.SZ", "name": None}] if args[1] == "limit-down-pool" else [],
                "pagination": {"total": 1 if args[1] == "limit-down-pool" else 0, "pages": 1},
            }
        )
        self.assertTrue(pool_missing["degraded"])
        self.assertEqual(pool_missing["pools"]["raw_counts"]["missing_name_counts"]["limit_down"], 1)
        self.assertTrue(any("data_gap:limit-down-pool" in g for g in pool_missing["gaps"]))

        # 3. Same-thread lock reentrancy must not self-deadlock; leading options do not bypass lock
        lock_file = self.root / "reentrant.lock"
        with rdl.duckdb_file_lock(lock_path=lock_file):
            with rdl.duckdb_file_lock(lock_path=lock_file):
                self.assertTrue(lock_file.exists())
        self.assertTrue(rdl.needs_duckdb_lock(["--format", "json", "db", "query", "--sql", "SELECT 1"]))
        self.assertFalse(rdl.needs_duckdb_lock(["--format", "json", "special", "limit-up-pool"]))

        # 4. Partial bench cache retains T+1/T+5 excess when T+20 is missing; no bench_code -> missing_reason=None
        days = [f"2026-11-{d:02d}" for d in range(1, 25)]
        hfq_rows = [
            {"thscode": "600519.SH", "date": d, "open": 100.0 + i, "close": 101.0 + i}
            for i, d in enumerate(days)
        ]
        idx_dir = self.root / "partial_idx"
        idx_dir.mkdir()
        # Only cache first 10 days -> T+1 and T+5 hit, T+20 misses
        (idx_dir / "881101_TI.json").write_text(
            json.dumps({"bars": [{"date": d, "open": 1000.0 + i, "close": 1002.0 + i} for i, d in enumerate(days[:10])]}),
            encoding="utf-8",
        )
        t_with_bench = {
            "thesis_id": "t_partial_bench",
            "ticker": "600519.SH",
            "bucket": "accepted",
            "entry_basis": "same_day_close",
            "published_date": days[0],
            "bench_code": "881101.TI",
        }
        t_no_bench = {
            "thesis_id": "t_no_bench",
            "ticker": "600519.SH",
            "bucket": "accepted",
            "entry_basis": "same_day_close",
            "published_date": days[0],
            "bench_code": None,
        }
        query_calls: list[str] = []

        def fake_query(sql: str, **kwargs: Any) -> list[dict[str, Any]]:
            query_calls.append(sql)
            return hfq_rows

        ev = rrl.evaluate_theses(
            theses=[t_with_bench, t_no_bench],
            query_fn=fake_query,
            index_cache_dir=idx_dir,
        )
        self.assertEqual(len(query_calls), 1)
        self.assertIn("v_daily_hfq", query_calls[0])
        self.assertIn("date <=", query_calls[0])
        ev_b = ev["evaluations"][0]
        self.assertIsNotNone(ev_b["excess_vs_bench"])
        self.assertIsNotNone(ev_b["excess_vs_bench"]["T+5"])
        self.assertIsNone(ev_b["excess_vs_bench"]["T+20"])
        self.assertIn("T+20", ev_b["bench_missing_horizons"])
        ev_nb = ev["evaluations"][1]
        self.assertIsNone(ev_nb["excess_vs_bench"])
        self.assertIsNone(ev_nb["missing_reason"])

        # 5. Duplicate thesis_id is deduplicated; ticker without suffix rejected
        dup_rt = self.root / "dup_rt"
        first = rrl.record_thesis(
            {
                "author_handle": "@a",
                "source_url": "https://example.com/u1",
                "published_at": "2026-12-25T20:00:00+08:00",
                "ticker": "600519.SH",
                "bucket": "accepted",
                "falsification_rule": "rule",
            },
            runtime_dir=dup_rt,
            trading_dates={"2026-12-25"},
        )
        second = rrl.record_thesis(
            {
                "author_handle": "@a",
                "source_url": "https://example.com/u1",
                "published_at": "2026-12-25T20:00:00+08:00",
                "ticker": "600519.SH",
                "bucket": "accepted",
                "falsification_rule": "rule",
            },
            runtime_dir=dup_rt,
            trading_dates={"2026-12-25"},
        )
        self.assertEqual(first["status"], "recorded")
        self.assertEqual(second["status"], "duplicate_skipped")
        with self.assertRaises(ValueError):
            rrl.record_thesis(
                {
                    "author_handle": "@a",
                    "source_url": "https://example.com/u2",
                    "published_at": "2026-12-25T20:00:00+08:00",
                    "ticker": "600519",
                    "bucket": "accepted",
                    "falsification_rule": "rule",
                },
                runtime_dir=dup_rt,
                trading_dates={"2026-12-25"},
            )

        # 6. Feishu privacy: 3-char stock name + context, lowercase account id, slot="close" & "9:26"
        self.assertEqual(rfd.make_idempotency_key("2026-12-25", "close"), "intraday-20261225-1500")
        self.assertEqual(rfd.make_idempotency_key("2026-12-25", "9:26"), "intraday-20261225-0926")
        self.assertTrue(rfd.scan_privacy({"note": "t1_cost_est_pnl=+5000"}))
        self.assertTrue(rfd.scan_privacy({"note": "比亚迪 仓位偏重"}, dynamic_fingerprints=["holding:比亚迪"]))
        self.assertTrue(rfd.scan_privacy({"note": "acct_demo_12345"}, dynamic_fingerprints=["ACCT_DEMO_12345"]))

        # 7. Flywheel: SZ main-board 000001.SZ missing history reports symbol_history_missing (not index_history_not_cached)
        import runtime_flywheel as rf

        _, missing = rf.build_returns_map_from_hfq(
            [{"trade_date": days[0], "bench_code": "000001.SZ", "regime": "yellow"}],
            hfq_rows=hfq_rows,
        )
        self.assertEqual(missing[0]["missing_reason"], "symbol_history_missing")


if __name__ == "__main__":
    unittest.main()
