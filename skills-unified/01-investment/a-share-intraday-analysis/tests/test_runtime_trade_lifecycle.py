"""Offline unit tests for runtime_trade_lifecycle.py (pure synthetic data)."""
from __future__ import annotations

import datetime as dt
import io
import json
import sqlite3
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_trade_lifecycle as rtl  # noqa: E402

SH = rtl.SHANGHAI

# Continuous synthetic A-share trading calendar spanning two weekends (Dec 2026 -> Jan 2027)
TRADING_DATES_2026 = [
    "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18",
    "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24", "2026-12-25",
    "2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31",
]
TRADING_DATES_2027 = [
    "2027-01-04", "2027-01-05", "2027-01-06", "2027-01-07", "2027-01-08",
]


def _seed_calendar(runtime_dir: Path, year: int, dates: list[str]) -> None:
    runtime_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 2,
        "year": year,
        "fetched_at": f"{year}-01-01T08:00:00+08:00",
        "source": "synthetic",
        "rolling_dates_iso": dates,
        "rolling_dates_compact": [d.replace("-", "") for d in dates],
        "rolling_count": len(dates),
        "dates_iso": dates,
        "dates_compact": [d.replace("-", "") for d in dates],
        "count": len(dates),
    }
    (runtime_dir / f"calendar_{year}.json").write_text(json.dumps(payload), encoding="utf-8")


def _quality_snapshot(positions: list[dict[str, Any]], **overrides: Any) -> dict[str, Any]:
    snap: dict[str, Any] = {
        "provenance": "observed",
        "date_confirmed": True,
        "completeness": "complete",
        "reconciliation": "matched",
        "positions": positions,
    }
    snap.update(overrides)
    return snap


def _init_portfolio_db(
    db_path: Path,
    *,
    snapshots: list[tuple[int, str, str, dict[str, Any]]] | None = None,
    trades: list[tuple[str, str, str, dict[str, Any]]] | None = None,
) -> Path:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE observed_snapshots(run_id INTEGER, account TEXT, date TEXT, source_time TEXT, payload TEXT)"
        )
        conn.execute(
            "CREATE TABLE observed_trades(account TEXT, history_id TEXT, date TEXT, payload TEXT, fetched_at TEXT)"
        )
        for run_id, account, date_str, payload in snapshots or []:
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (?, ?, ?, ?, ?)",
                (run_id, account, date_str, f"{date_str}T15:05:00+08:00", json.dumps(payload)),
            )
        for account, hid, date_str, payload in trades or []:
            conn.execute(
                "INSERT INTO observed_trades VALUES (?, ?, ?, ?, ?)",
                (account, hid, date_str, json.dumps(payload), f"{date_str}T15:10:00+08:00"),
            )
        conn.commit()
    return db_path


class RuntimeTradeLifecycleTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.runtime_dir = self.root / "runtime"
        self.lifecycle_path = self.runtime_dir / "trade_lifecycle.jsonl"
        self.db_path = self.root / "portfolio.sqlite"
        _seed_calendar(self.runtime_dir, 2026, TRADING_DATES_2026)
        _seed_calendar(self.runtime_dir, 2027, TRADING_DATES_2027)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_plan_crud_permissions_repo_guard_and_bool_rejected(self) -> None:
        now = dt.datetime(2026, 12, 21, 9, 20, tzinfo=SH)
        with self.assertRaises(ValueError):
            rtl.plan_add(
                code="600519",
                track="trend",
                entry_zone="1500,1520",
                invalidation_price=1450.0,
                max_weight_pct=20.0,
                target_hold_days=True,  # type: ignore[arg-type]
                lifecycle_path=self.lifecycle_path,
                runtime_dir=self.runtime_dir,
                now=now,
            )

        created = rtl.plan_add(
            code="600519",
            track="trend",
            entry_zone="1500,1520",
            invalidation_price=1450.0,
            max_weight_pct=20.0,
            target_hold_days=15,
            decision_id="dec-20261221-01",
            thesis_id="th-001",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
            now=now,
        )
        self.assertEqual(created["code"], "600519.SH")
        self.assertEqual(created["status"], "open")
        self.assertEqual(created["entry_zone"], [1500.0, 1520.0])
        self.assertEqual(stat.S_IMODE(self.lifecycle_path.stat().st_mode), 0o600)

        closed = rtl.plan_close(
            code="600519",
            status="closed",
            reason="target_reached",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
            now=now,
        )
        self.assertEqual(closed["status"], "closed")
        # Closing an already terminal contract MUST fail
        with self.assertRaises(ValueError):
            rtl.plan_close(
                contract_id=created["contract_id"],
                status="cancelled",
                lifecycle_path=self.lifecycle_path,
                runtime_dir=self.runtime_dir,
                now=now,
            )

        # Refuse writing ledger inside the git repository
        bad_path = SKILL_DIR / "trade_lifecycle.jsonl"
        with self.assertRaises(ValueError):
            rtl.resolve_lifecycle_path(bad_path)

    def test_cooldown_add_cross_weekend_and_cross_year_trading_days(self) -> None:
        # Friday 2026-12-25 + 3 trading days -> Wednesday 2026-12-30
        cd_fri = rtl.cooldown_add(
            code="000001",
            exit_date="2026-12-25",
            exit_price=10.5,
            reason="stop_loss",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(cd_fri["code"], "000001.SZ")
        self.assertEqual(cd_fri["cooldown_until_trade_date"], "2026-12-30")

        # Wednesday 2026-12-30 + 3 trading days -> Tuesday 2027-01-05 (cross New Year)
        cd_ny = rtl.cooldown_add(
            code="300750",
            exit_date="2026-12-30",
            exit_price=200.0,
            reason="plan_clear",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(cd_ny["cooldown_until_trade_date"], "2027-01-05")

        # Missing anchor year cache MUST raise instead of falling back to prior year
        only_2026 = self.root / "rt_only_2026"
        _seed_calendar(only_2026, 2026, TRADING_DATES_2026)
        with self.assertRaises(ValueError):
            rtl.load_trading_dates("2027-01-08", runtime_dir=only_2026)

    def test_derive_cooldowns_policy_strict_and_quality_gate(self) -> None:
        """Clearance/loss add 3TD cooldown; profit partial skips; unverified snapshots & numeric market codes handled."""
        _init_portfolio_db(
            self.db_path,
            snapshots=[
                # Valid T-1 snapshot
                (1, "acct1", "2026-12-24", _quality_snapshot([
                    {"code": "000001", "market": "33", "quantity": "1000", "cost": "10.00"},  # cleared -> plan_clear
                    {"code": "000002", "market": "SZ", "quantity": "1000", "cost": "12.00"},  # partial loss -> loss_sell
                    {"code": "000003", "market": "SZ", "quantity": "1000", "cost": "10.00"},  # partial profit -> skip
                    {"code": "000004", "market": "SZ", "quantity": "1000"},                   # no cost -> cost_unknown
                ])),
                # Unverified newer T-1 snapshot (MUST be skipped by quality gate!)
                (2, "acct1", "2026-12-24", _quality_snapshot([], completeness="unverified")),
                # Unverified today snapshot (MUST NOT falsely clear 000002/000003!)
                (3, "acct1", "2026-12-25", _quality_snapshot([], reconciliation="failed")),
                # Account 2 has valid T-1 holding of 000005, NO today snapshot, and did NOT sell -> unaffected
                (1, "acct2", "2026-12-24", _quality_snapshot([
                    {"code": "000005", "market": "33", "quantity": "500", "cost": "20.00"},
                ])),
            ],
            trades=[
                # Upstream numeric market code '33' and omitted market MUST still normalize to '.SZ'
                ("acct1", "h1", "2026-12-25", {"code": "000001", "market": "33", "side": "卖出", "quantity": "1000", "price": "11.00", "amount": "11000"}),
                ("acct1", "h2", "2026-12-25", {"code": "000002", "side": "卖出", "quantity": "300", "price": "11.50", "amount": "3450"}),
                ("acct1", "h3", "2026-12-25", {"code": "000003", "market": "SZ", "side": "卖出", "quantity": "300", "price": "11.00", "amount": "3300"}),
                ("acct1", "h4", "2026-12-25", {"code": "000004", "market": "SZ", "side": "卖出", "quantity": "200", "price": "9.00", "amount": "1800"}),
                # acct2 partial profit sell with NO today snapshot in acct2
                ("acct2", "h5", "2026-12-25", {"code": "000005", "market": "33", "side": "卖出", "quantity": "100", "price": "22.00", "amount": "2200"}),
            ],
        )

        # Manual cooldown on 000002 on same date should cause manual_cooldown_exists instead of duplicate
        rtl.cooldown_add(
            code="000002.SZ", exit_date="2026-12-25", exit_price=11.4, reason="manual",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )

        res = rtl.derive_cooldowns(
            trade_date="2026-12-25",
            portfolio_db=self.db_path,
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res["derived_count"], 1)
        self.assertEqual(res["derived"][0]["code"], "000001.SZ")
        self.assertEqual(res["derived"][0]["reason"], "plan_clear")
        self.assertEqual(res["cooldown_until_trade_date"], "2026-12-30")

        skip_by_code = {s["code"]: s for s in res["skipped"]}
        self.assertEqual(skip_by_code["000002.SZ"]["status"], "manual_cooldown_exists")
        self.assertEqual(skip_by_code["000003.SZ"]["status"], "skipped_non_loss_partial")
        self.assertEqual(skip_by_code["000004.SZ"]["status"], "cost_unknown")
        self.assertEqual(skip_by_code["000005.SZ"]["status"], "skipped_non_loss_partial")

        # Idempotent second run
        res2 = rtl.derive_cooldowns(
            trade_date="2026-12-25",
            portfolio_db=self.db_path,
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )
        self.assertEqual(res2["derived_count"], 0)
        self.assertEqual(
            {s["code"]: s["status"] for s in res2["skipped"]}["000001.SZ"],
            "already_exists",
        )

    def test_pre_trade_check_manual_gate_and_strictest_cooldown(self) -> None:
        rtl.plan_add(
            code="000001",
            track="active",
            entry_zone="9.5,10.0",
            invalidation_price=9.2,
            max_weight_pct=15.0,
            target_hold_days=5,
            effective_date="2026-12-21",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )
        # Earlier lower exit (10.0) followed by higher exit (11.0): strictest 10.0 MUST win
        rtl.cooldown_add(
            code="000001", exit_date="2026-12-24", exit_price=10.0, reason="loss_sell",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        rtl.cooldown_add(
            code="000001", exit_date="2026-12-25", exit_price=11.0, reason="loss_sell",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )

        hi = rtl.pre_trade_check(
            code="000001", price=10.2, side="buy", as_of="2026-12-28",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        self.assertEqual(hi["gate_mode"], "manual_explicit_check")
        self.assertTrue(hi["blocked"])
        self.assertEqual(hi["active_cooldown"]["exit_price"], 10.0)
        self.assertIn("全轨道默认禁做日内倒 T", hi["t_trading_ban"])

        lo = rtl.pre_trade_check(
            code="000001", price=9.8, side="buy", as_of="2026-12-28",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        self.assertFalse(lo["blocked"])
        self.assertTrue(lo["watch_below_exit"])

        # Dirty prices MUST NOT trigger false overlay hits
        for bad_price in (0.0, -1.0, float("nan"), float("inf")):
            ov = rtl.load_lifecycle_overlay(
                code="000001.SZ", cur_price=bad_price, as_of="2026-12-28",
                lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
            )
            self.assertFalse(ov["cooldown_hit"])
            self.assertEqual(ov["contract_status"], "open")

    def test_corrupt_partial_ledger_fails_closed_on_write_and_warns_on_read(self) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.lifecycle_path.write_text("{bad json\n", encoding="utf-8")

        with self.assertRaises(RuntimeError):
            rtl.plan_add(
                code="000001", track="trend", entry_zone="9,10", invalidation_price=8.5,
                max_weight_pct=10.0, target_hold_days=5,
                lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
            )
        chk = rtl.pre_trade_check(
            code="000001", price=10.0, as_of="2026-12-28",
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        self.assertEqual(chk["lifecycle_status"], "corrupt_partial")
        self.assertIn("lifecycle_corrupt_partial", chk["warnings"])

    def test_audit_week_all_egm_calibrations_and_regressions(self) -> None:
        """Covers fee fallback/tiering, per-account split agg, lookback sell consumption, baseline isolation, ISO week."""
        # Open contract effective 2026-12-23 only for 000001.SZ
        rtl.plan_add(
            code="000001",
            track="trend",
            entry_zone="9.5,10.0",
            invalidation_price=9.0,
            max_weight_pct=20.0,
            target_hold_days=10,
            effective_date="2026-12-23",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )

        _init_portfolio_db(
            self.db_path,
            trades=[
                # Lookback: 000004.SZ sold 100 on Wed Dec 16, bought back 100 on Fri Dec 18 -> lot CONSUMED in lookback!
                ("a", "lb_s4", "2026-12-16", {"code": "000004", "market": "33", "side": "sell", "quantity": "100", "price": "10.0", "amount": "1000", "fee_total": "6.0"}),
                ("a", "lb_b4", "2026-12-18", {"code": "000004", "market": "33", "side": "buy", "quantity": "100", "price": "10.5", "amount": "1050", "fee_total": "5.0"}),
                # Mon Dec 21 (still within +3TD of Dec 16): buying 100 @ 11.0 MUST NOT re-match consumed lb_s4!
                ("a", "b4_mon", "2026-12-21", {"code": "000004", "market": "33", "side": "buy", "quantity": "100", "price": "11.0", "amount": "1100", "fee_total": "5.0"}),

                # Cross-weekend sell on Fri 2026-12-18: 200 @ 10.00
                ("a", "s_prev", "2026-12-18", {"code": "000002", "market": "SZ", "side": "sell", "quantity": "200", "price": "10.0", "amount": "2000", "fee_total": "10.0"}),
                # Mon 2026-12-21 (pre_contract_baseline for effective_from=2026-12-23):
                # Buy 200 @ 10.50 -> baseline rebuy + baseline same-day pair (paired with sell below)
                ("a", "b_mon", "2026-12-21", {"code": "000002", "market": "SZ", "side": "buy", "quantity": "200", "price": "10.5", "amount": "2100", "fee_total": "0", "commission": "5.0", "transfer_fee": "0.2"}),
                ("a", "s_mon_b", "2026-12-21", {"code": "000002", "market": "SZ", "side": "sell", "quantity": "100", "price": "10.8", "amount": "1080", "fee_total": "5.5"}),

                # Cross-account same-day buy (acct a) & sell (acct b) on 000009.SZ MUST NOT pair!
                ("a", "xa_b", "2026-12-24", {"code": "000009", "market": "SZ", "side": "buy", "quantity": "100", "price": "10.0", "amount": "1000", "fee_total": "5.0"}),
                ("b", "xa_s", "2026-12-24", {"code": "000009", "market": "SZ", "side": "sell", "quantity": "100", "price": "11.0", "amount": "1100", "fee_total": "6.0"}),

                # Wed 2026-12-23 (post-contract, planned for 000001.SZ):
                # Split fills: Buy 100 @ 10.0 (fee_total=2.0) + Buy 100 @ 10.2 (fee_total=0 -> est 5.0), Sell 200 @ 10.5 (fee_total=0 -> est 6.05)
                ("a", "b_w1", "2026-12-23", {"code": "000001", "market": "SZ", "side": "buy", "quantity": "100", "price": "10.0", "amount": "1000", "fee_total": "2.0"}),
                ("a", "b_w2", "2026-12-23", {"code": "000001", "market": "SZ", "side": "buy", "quantity": "100", "price": "10.2", "amount": "1020", "fee_total": "0"}),
                ("a", "s_w1", "2026-12-23", {"code": "000001", "market": "SZ", "side": "sell", "quantity": "200", "price": "10.5", "amount": "2100", "fee_total": "0"}),
                # Thu 2026-12-24: 000001.SZ buy 100 @ 11.0 -> MUST NOT count as rebuy (Wed sell fully paired)
                ("a", "b_thu", "2026-12-24", {"code": "000001", "market": "SZ", "side": "buy", "quantity": "100", "price": "11.0", "amount": "1100", "fee_total": "5.0"}),
                # Thu 2026-12-24: 000003.SZ unpaired sell 100 @ 20.0 (unplanned post-contract)
                ("a", "s_thu3", "2026-12-24", {"code": "000003", "market": "SZ", "side": "sell", "quantity": "100", "price": "20.0", "amount": "2000", "fee_total": "7.0"}),
                # Fri 2026-12-25: 000003.SZ buy 100 @ 21.0 (1TD higher rebuy, post-contract, unplanned)
                ("a", "b_fri3", "2026-12-25", {"code": "000003", "market": "SZ", "side": "buy", "quantity": "100", "price": "21.0", "amount": "2100", "fee_total": "5.0"}),
            ],
        )

        report = rtl.audit_week(
            week_end="2026-12-25",
            portfolio_db=self.db_path,
            effective_from="2026-12-23",
            lifecycle_path=self.lifecycle_path,
            runtime_dir=self.runtime_dir,
        )

        # (a) Fee tiering: b_mon uses commission+transfer_fee fallback (actual!), so only b_w2 & s_w1 are estimated (2)
        self.assertEqual(report["fee_model"]["estimated_fee_trades"], 2)
        self.assertEqual(report["fee_model"]["actual_fee_trades"], 9)
        self.assertEqual(report["fee_model"]["unit"], "raw_fill")

        # (b) Per-account pairing & effective_from baseline isolation on same-day metrics
        self.assertEqual(report["metrics"]["same_day_pair_count"], 1)
        self.assertEqual(report["metrics"]["same_day_pair_count_total_including_baseline"], 2)
        post_pair = [p for p in report["same_day_pairs"] if not p["pre_contract_baseline"]][0]
        self.assertEqual(post_pair["code"], "000001.SZ")
        self.assertEqual(post_pair["estimated_fill_count"], 2)
        self.assertAlmostEqual(post_pair["net_contribution"], 66.95, places=2)
        self.assertAlmostEqual(report["metrics"]["same_day_net_contribution"], 66.95, places=2)
        self.assertTrue(post_pair["direction_order_unknown"])

        # (c) Rebuy: 000004.SZ consumed in lookback -> NOT duplicated; 000002.SZ Mon buy is baseline; 000003.SZ Fri buy is post-contract
        self.assertEqual(report["metrics"]["rebuy_higher_within_3td_count"], 1)
        self.assertEqual(report["metrics"]["rebuy_higher_within_3td_total_including_baseline"], 2)
        post_rebuy_codes = [r["code"] for r in report["rebuy_events"] if not r["pre_contract_baseline"]]
        self.assertEqual(post_rebuy_codes, ["000003.SZ"])

        # ISO holiday week check (2026-12-31 Thu -> only Dec 28..31, never pulls Dec 25)
        dec31 = rtl.audit_week(
            week_end="2026-12-31", portfolio_db=self.db_path,
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        self.assertEqual(dec31["week_dates"], ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"])
        self.assertFalse(dec31["lookback_incomplete"])

    def test_cancelled_contract_without_close_date_not_active(self) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.lifecycle_path.write_text(
            json.dumps({
                "event_type": "entry_contract",
                "contract_id": "ec-dirty-1",
                "code": "000001.SZ",
                "effective_date": "2026-12-20",
                "status": "cancelled",
            }) + "\n",
            encoding="utf-8",
        )
        _init_portfolio_db(
            self.db_path,
            trades=[("a", "b1", "2026-12-23", {"code": "000001", "side": "buy", "quantity": "100", "price": "10.0", "amount": "1000", "fee_total": "5.0"})],
        )
        report = rtl.audit_week(
            week_end="2026-12-25", portfolio_db=self.db_path,
            lifecycle_path=self.lifecycle_path, runtime_dir=self.runtime_dir,
        )
        self.assertEqual(report["metrics"]["unplanned_buy_count"], 1)

    def test_cli_end_to_end_smoke(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = rtl.main([
                "pre-trade-check",
                "--code", "000001",
                "--price", "10.0",
                "--as-of", "2026-12-28",
                "--lifecycle-path", str(self.lifecycle_path),
                "--runtime-dir", str(self.runtime_dir),
            ])
        self.assertEqual(rc, 0)
        data = json.loads(buf.getvalue())
        self.assertEqual(data["gate_mode"], "manual_explicit_check")
        self.assertEqual(data["t_trading_ban"], "全轨道默认禁做日内倒 T")


if __name__ == "__main__":
    unittest.main()
