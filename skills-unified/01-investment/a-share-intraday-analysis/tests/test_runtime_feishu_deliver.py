"""Offline unit tests (with hard privacy & idempotency red-lights) for runtime_feishu_deliver.py."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import runtime_feishu_deliver as rfd  # noqa: E402


class FakeLark:
    def __init__(self, chat: list[dict[str, Any]] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.chat: list[dict[str, Any]] = chat if chat is not None else []

    @property
    def sends(self) -> list[list[str]]:
        return [c for c in self.calls if c[2] == "+messages-send"]

    def __call__(self, argv: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(argv))
        if argv[2] == "+chat-messages-list":
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"ok": True, "data": {"messages": list(self.chat)}}), ""
            )
        if argv[2] == "+messages-send":
            content = argv[argv.index("--content") + 1]
            msg_id = f"om_synth_{len(self.chat) + 1}"
            self.chat.append({"message_id": msg_id, "content": content})
            return subprocess.CompletedProcess(
                argv, 0, json.dumps({"ok": True, "data": {"message_id": msg_id}}), ""
            )
        raise AssertionError(f"unexpected argv: {argv}")


def _sample_public_snapshot() -> dict[str, Any]:
    return {
        "trade_date": "2026-12-23",
        "slot": "10:30",
        "mode": "breadth",
        "breadth": {"up": 2800, "down": 2100, "flat": 100, "median_pct": 0.32, "valid_count": 5000},
        "pools": {"limit_up_count": 42, "limit_down_count": 4, "limit_break_count": 11, "break_rate": 0.2075},
        "indices": [{"code": "000001.SH", "name": "上证指数", "change_pct": 0.45}],
        "flags": {"red_breadth_hit": False, "red_break_hit": False, "any_red_light_hit": False, "promotion_2plus_status": "unverified"},
        "gaps": [],
    }


class RuntimeFeishuDeliverTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.receipt_dir = Path(self._tmp.name) / "receipts"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_private_field_and_static_tokens_are_refused(self) -> None:
        """Hard red-light: private fields or static forbidden tokens must block delivery."""
        for bad_snippet in ("account_id=demo", "#sec-6", "b-ledger", "portfolio-sync", 'class="sensitive"', "rzrqFundKey"):
            with self.subTest(bad_snippet=bad_snippet):
                snap = _sample_public_snapshot()
                snap["gaps"] = [f"leaked {bad_snippet}"]
                fake = FakeLark()
                res = rfd.deliver_public_snapshot(
                    snap,
                    chat_id="oc_synthetic_chat_0000000000000001",
                    receipt_dir=self.receipt_dir,
                    runner=fake,
                )
                self.assertEqual(res["status"], "failed")
                self.assertEqual(res["reason"], "privacy-refused")
                self.assertEqual(fake.calls, [])

    def test_dynamic_fingerprint_blocks_without_printing_secret(self) -> None:
        """Hard red-light: dynamic fingerprint from synthetic sqlite blocks send and never echoes value."""
        db_path = Path(self._tmp.name) / "synth_portfolio.sqlite"
        secret_acct = "SYNTH_ACCT_987654321"
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots(run_id INTEGER, account TEXT, date TEXT, source_time TEXT, payload TEXT)"
            )
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (1, ?, '2026-12-22', '2026-12-22T15:00:00+08:00', ?)",
                (secret_acct, json.dumps({"account_id": secret_acct, "positions": [{"value": "888888.88"}]})),
            )
            conn.commit()

        snap = _sample_public_snapshot()
        snap["gaps"] = [f"accidental leak {secret_acct}"]
        fake = FakeLark()
        res = rfd.deliver_public_snapshot(
            snap,
            chat_id="oc_synthetic_chat_0000000000000001",
            receipt_dir=self.receipt_dir,
            portfolio_db=db_path,
            runner=fake,
        )
        self.assertEqual(res["status"], "failed")
        self.assertEqual(res["reason"], "privacy-refused")
        self.assertNotIn(secret_acct, json.dumps(res, ensure_ascii=False))
        self.assertEqual(fake.calls, [])

    def test_idempotent_second_send_and_dry_run_skip_via_receipt(self) -> None:
        """Hard red-light: same idempotency key sent twice must only send once."""
        fake = FakeLark()
        snap = _sample_public_snapshot()

        first = rfd.deliver_public_snapshot(
            snap,
            chat_id="oc_synthetic_chat_0000000000000001",
            receipt_dir=self.receipt_dir,
            runner=fake,
        )
        self.assertEqual(first["status"], "sent")
        self.assertTrue(first["verified"])
        self.assertEqual(first["idempotency_key"], "intraday-20261223-1030")
        self.assertEqual(len(fake.sends), 1)

        second = rfd.deliver_public_snapshot(
            snap,
            chat_id="oc_synthetic_chat_0000000000000001",
            receipt_dir=self.receipt_dir,
            runner=fake,
        )
        self.assertEqual(second["status"], "skipped")
        self.assertEqual(second["reason"], "already-delivered")
        self.assertEqual(len(fake.sends), 1)

        dry = rfd.deliver_public_snapshot(
            snap,
            receipt_dir=self.receipt_dir,
            dry_run=True,
        )
        self.assertEqual(dry["status"], "skipped")
        self.assertEqual(dry["reason"], "already-delivered")

    def test_dry_run_fresh_key_validates_without_calling_cli(self) -> None:
        snap = _sample_public_snapshot()
        snap["slot"] = "11:30"
        fake = FakeLark()
        res = rfd.deliver_public_snapshot(
            snap,
            receipt_dir=self.receipt_dir,
            dry_run=True,
            runner=fake,
        )
        self.assertEqual(res["status"], "dry_run")
        self.assertEqual(res["idempotency_key"], "intraday-20261223-1130")
        self.assertEqual(fake.calls, [])

    def test_red_light_5_privacy_positive_and_negative_filters(self) -> None:
        """Hard red-light #5: block Chinese private phrases & dynamic fingerprints; never false-positive on raw/cost prose."""
        # Positive: Chinese private phrases MUST be blocked
        for phrase in ("持仓成本 18.5 元", "可用现金 50万", "总资产 120万", "账户浮盈 +3.2万", "融资负债 20万"):
            with self.subTest(private_phrase=phrase):
                snap = _sample_public_snapshot()
                snap["gaps"] = [f"泄漏测试: {phrase}"]
                hits = rfd.scan_privacy(snap)
                self.assertTrue(hits, f"expected privacy hit for {phrase}")

        # Positive: structured private JSON keys MUST be blocked
        dirty_key_snap = _sample_public_snapshot()
        dirty_key_snap["cost"] = 12.34
        self.assertTrue(rfd.scan_privacy(dirty_key_snap))

        # Positive: dynamic holding fingerprint with private context MUST be blocked without echoing code
        db_path = Path(self._tmp.name) / "synth_holding_fp.sqlite"
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE observed_snapshots(run_id INTEGER, account TEXT, date TEXT, source_time TEXT, payload TEXT)"
            )
            conn.execute(
                "INSERT INTO observed_snapshots VALUES (1, 'ACCT_999888', '2026-12-25', '2026-12-25T15:00:00+08:00', ?)",
                (json.dumps({
                    "account_id": "ACCT_999888",
                    "positions": [{"code": "300115", "thscode": "300115.SZ", "name": "示例持仓股", "value": "345678.90"}],
                }),),
            )
            conn.commit()
        fps = rfd.extract_dynamic_fingerprints(db_path)
        leaked_holding = _sample_public_snapshot()
        leaked_holding["gaps"] = ["300115 仓位占比过高"]
        hits_fp = rfd.scan_privacy(leaked_holding, dynamic_fingerprints=fps)
        self.assertIn("dynamic-holding-fingerprint-hit", hits_fp)
        self.assertNotIn("300115", json.dumps(hits_fp))

        # Negative: public raw_count / 01_sources/raw/ / English cost/profit/cash/broker prose MUST pass!
        clean_public = _sample_public_snapshot()
        clean_public["breadth"]["raw_count"] = 5100
        clean_public["pools"]["raw_counts"] = {"limit_up_count": 42}
        clean_public["gaps"] = [
            "source path 01_sources/raw/2026-12-25.md",
            "unit cost declined 12%, operating profit margin expanded, free cash flow strong, broker consensus",
            "raw_count=5100 verified",
        ]
        self.assertEqual(rfd.scan_privacy(clean_public, dynamic_fingerprints=fps), [])
        res = rfd.deliver_public_snapshot(
            clean_public,
            receipt_dir=self.receipt_dir,
            portfolio_db=db_path,
            dry_run=True,
        )
        self.assertEqual(res["status"], "dry_run")

    def test_p0_2_action_card_private_fields_and_chinese_phrases_blocked(self) -> None:
        """P0-2 regression: scan_privacy MUST block all action-card structured keys and Chinese phrases."""
        new_fields = (
            "position_market_value",
            "weight_pct",
            "unrealized_pnl",
            "unrealized_pnl_pct",
            "day_pnl",
            "portfolio_day_pct",
            "portfolio_day_pnl",
            "total_holdings_mv",
            "defense_levels",
            "top_draggers",
            "entry_zone",
            "invalidation_price",
            "max_weight_pct",
            "exit_price",
            "entry_contract",
            "cooldown_exit",
            "trade_lifecycle",
            "lifecycle_overlay",
            "contract_id",
            "contract_status",
            "cooldown_id",
            "cooldown_exit_price",
            "cooldown_until_trade_date",
            "t_trading_ban",
            "open_contract_ids",
            "active_cooldown",
        )
        for field in new_fields:
            with self.subTest(private_field=field):
                snap = _sample_public_snapshot()
                snap[field] = 123.45
                hits = rfd.scan_privacy(snap)
                self.assertIn(f"private-key:{field}", hits)

        new_phrases = (
            "浮盈亏",
            "持仓行动卡片",
            "组合负 Alpha",
            "组合当日加权",
            "持仓防守位",
            "反抽减仓区",
            "破位失效位",
            "契约状态",
            "开仓契约",
            "已破契约失效位",
            "冷静期提示",
            "上次退出价",
        )
        for phrase in new_phrases:
            with self.subTest(private_phrase=phrase):
                snap = _sample_public_snapshot()
                snap["gaps"] = [f"泄漏测试 {phrase} 12.34"]
                hits = rfd.scan_privacy(snap)
                self.assertIn(f"private-phrase:{phrase}", hits)
                res = rfd.deliver_public_snapshot(
                    snap,
                    chat_id="oc_synthetic_chat_0000000000000001",
                    receipt_dir=self.receipt_dir,
                    dry_run=True,
                )
                self.assertEqual(res["status"], "failed")
                self.assertEqual(res["reason"], "privacy-refused")

        # Inline English action-card field tokens embedded inside text MUST also be blocked!
        for inline_tok in (
            "position_market_value=50000",
            "unrealized_pnl=-8500",
            "unrealized_pnl_pct=-8.5",
            "day_pnl=-2100",
            "portfolio_day_pct=-2.5",
            "portfolio_day_pnl=-5000",
            "total_holdings_mv=120000",
            "defense_levels={}",
            "top_draggers=[]",
            "entry_zone=[9.5,10.0]",
            "invalidation_price=9.2",
            "max_weight_pct=20",
            "exit_price=10.5",
            "entry_contract={}",
            "cooldown_exit={}",
            "trade_lifecycle.jsonl",
            "lifecycle_overlay={}",
            "contract_status=open",
            "cooldown_until_trade_date=2026-12-30",
        ):
            with self.subTest(inline_token=inline_tok):
                snap = _sample_public_snapshot()
                snap["gaps"] = [f"debug leak {inline_tok}"]
                self.assertTrue(rfd.scan_privacy(snap))

        # Narrowed phrase regression: generic public '防守位' prose MUST NOT be false-blocked
        public_defense = _sample_public_snapshot()
        public_defense["gaps"] = ["上证指数防守位 3300 点附近震荡，关注量能配合"]
        self.assertEqual(rfd.scan_privacy(public_defense), [])


if __name__ == "__main__":
    unittest.main()
