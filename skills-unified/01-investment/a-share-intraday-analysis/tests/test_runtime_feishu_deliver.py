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


if __name__ == "__main__":
    unittest.main()
