"""Offline unit tests (including hard red-lights) for runtime_flywheel.py."""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_flywheel as rf  # noqa: E402


class RuntimeFlywheelTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.runtime_dir = Path(self._tmp.name) / "intraday"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_record_decision_requires_bench_code_and_skips_inactive_windows(self) -> None:
        """Hard red-light: missing bench_code or private field must be rejected."""
        with self.assertRaises(ValueError):
            rf.record_decision(
                {
                    "falsification_rule": "跌破MA20失效",
                    "ts": "2026-12-23T10:30:00+08:00",
                    "regime": "yellow",
                    "actionable_window": True,
                },
                runtime_dir=self.runtime_dir,
            )

        with self.assertRaises(ValueError):
            rf.record_decision(
                {
                    "bench_code": "881101.TI",
                    "falsification_rule": "跌破MA20失效",
                    "ts": "2026-12-23T10:30:00+08:00",
                    "regime": "yellow",
                    "actionable_window": True,
                    "account_id": "synth_secret",
                },
                runtime_dir=self.runtime_dir,
            )

        skipped = rf.record_decision(
            {
                "bench_code": "881101.TI",
                "falsification_rule": "跌破MA20失效",
                "ts": "2026-12-23T10:30:00+08:00",
                "regime": "yellow",
                "actionable_window": False,
                "regime_changed": False,
            },
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(skipped["status"], "skipped")

        ok = rf.record_decision(
            {
                "bench_code": "881101.TI",
                "falsification_rule": "跌破MA20失效",
                "ts": "2026-12-23T10:30:00+08:00",
                "regime": "yellow->red",
                "actionable_window": False,
                "regime_changed": True,
            },
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(ok["status"], "recorded")
        self.assertTrue(Path(ok["path"]).is_file())

    def test_monthly_backtest_refuses_metrics_when_sample_below_10(self) -> None:
        """Hard red-light: N=3 must return insufficient_sample without win-rate/excess."""
        decisions = [
            {"trade_date": f"2026-12-0{i}", "bench_code": f"88110{i}.TI", "regime": "red"}
            for i in range(1, 4)
        ]
        returns = {
            f"2026-12-0{i}:88110{i}.TI": {
                "t_plus_5_complete": True,
                "bench_t5_return_pct": 3.0,
                "all_a_median_t5_return_pct": 1.0,
                "next_day_all_a_median_pct": -0.8,
            }
            for i in range(1, 4)
        }
        res_small = rf.run_monthly_backtest(decisions, returns)
        self.assertEqual(res_small, {"status": "insufficient_sample", "n": 3, "required": 10})
        self.assertNotIn("mean_excess_return_pct", res_small)

        decisions_10 = [
            {"trade_date": f"2026-11-{10 + i:02d}", "bench_code": "881101.TI", "regime": "red" if i % 2 == 0 else "yellow"}
            for i in range(10)
        ]
        returns_10 = {
            f"2026-11-{10 + i:02d}:881101.TI": {
                "t_plus_5_complete": True,
                "bench_t5_return_pct": 4.0,
                "all_a_median_t5_return_pct": 1.5,
                "next_day_all_a_median_pct": -0.5 if i < 6 else 0.5,
            }
            for i in range(10)
        }
        res_ok = rf.run_monthly_backtest(decisions_10, returns_10)
        self.assertEqual(res_ok["status"], "ok")
        self.assertEqual(res_ok["n"], 10)
        self.assertAlmostEqual(res_ok["mean_excess_return_pct"], 2.5)
        self.assertEqual(res_ok["red_light_next_day_samples"], 5)
        self.assertAlmostEqual(res_ok["red_light_next_day_realization_rate"], 0.6)

    def test_weekly_audit_hard_red_light_on_privacy_blocks_and_roundtrip_count(self) -> None:
        """Hard red-light: privacy_block_count > 0 must trigger hard_red_light=True."""
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        for day in ("2026-12-22", "2026-12-23"):
            rows = [
                {"slot": "10:30", "degraded": False, "usable_as_baseline": True},
                {"slot": "11:30", "degraded": True, "usable_as_baseline": False},
                {"slot": "14:40", "degraded": False, "usable_as_baseline": True},
            ]
            (self.runtime_dir / f"{day}.jsonl").write_text(
                "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8"
            )
        (self.runtime_dir / "receipts.jsonl").write_text(
            json.dumps({"event": "privacy_refused", "trade_date": "2026-12-23", "reason": "privacy-refused"}) + "\n"
            + json.dumps({"idempotency_key": "intraday-20261223-1030", "trade_date": "2026-12-23", "verified": True}) + "\n",
            encoding="utf-8",
        )

        db_path = Path(self._tmp.name) / "synth_trades.sqlite"
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_trades(account TEXT, history_id TEXT, date TEXT, payload TEXT, fetched_at TEXT)"
            )
            conn.execute(
                "INSERT INTO observed_trades VALUES ('a1', 'h1', '2026-12-23', ?, 't1')",
                (json.dumps({"code": "300115", "side": "buy"}),),
            )
            conn.execute(
                "INSERT INTO observed_trades VALUES ('a1', 'h2', '2026-12-23', ?, 't2')",
                (json.dumps({"code": "300115", "side": "sell"}),),
            )
            conn.commit()

        report = rf.run_weekly_audit(
            runtime_dir=self.runtime_dir,
            days=5,
            expected_slots_per_day=4,
            portfolio_db=db_path,
        )
        self.assertTrue(report["hard_red_light"])
        self.assertEqual(report["privacy_block_count"], 1)
        self.assertEqual(report["same_day_roundtrip_facts"]["roundtrip_count"], 1)
        self.assertLessEqual(len(report["candidates_for_review"]), 2)
        self.assertFalse(report["auto_ticket_created"])
        md = rf.render_weekly_audit_markdown(report)
        self.assertIn("人工介入次数", md)
        self.assertIn("硬红灯", md)


if __name__ == "__main__":
    unittest.main()
