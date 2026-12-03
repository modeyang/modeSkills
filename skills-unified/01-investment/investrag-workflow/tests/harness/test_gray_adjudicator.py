"""T+1 的交易日超时、共享解析和补推重试状态。"""

import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from test_push_gate import signal

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
adj = importlib.import_module("gray_adjudicator")
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")


def history(first="2026-12-03", close=10.9, volume=1500):
    rows = [[f"2026-11-{day:02d}", "10", "10", "10", "10", "1000"] for day in range(10, 30)]
    return rows + [["2026-12-01", "10", "10", "10", "10", "1000"],
                   ["2026-12-02", "10", "10.8", "10.8", "10", "2100"],
                   [first, str(close), str(close), str(close), str(close), str(volume)]]


class AdjudicationTests(unittest.TestCase):
    def setUp(self):
        self.config = pg.default_config()
        self.market = self.config["gates"]["market_reaction_gate"]
        self.provider = md.MarketDataProvider(self.config["market_data"])
        self.now = datetime(2026, 12, 3, 15, 5)
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "shared-signal.md"
        self.path.write_text(signal())

    def tearDown(self):
        self.temp.cleanup()

    def context(self, **fields):
        text = signal(**fields)
        self.path.write_text(text)
        return pg.build_signal_context(self.path, text, self.config, self.now)

    def test_quiet_hot_and_volume_expansion(self):
        ctx = self.context()
        for close, volume, expected in ((10.9, 1500, "unreacted"), (12, 3000, "reacting"), (10.9, 2500, "reacting")):
            with patch.object(self.provider, "get_kline", return_value=history(close=close, volume=volume)):
                self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])[0], expected)

    def test_friday_and_holiday_do_not_use_calendar_age(self):
        ctx = pg.build_signal_context(self.path, signal(date="2026-12-04"), self.config,
                                      datetime(2026, 12, 7, 10))
        with patch.object(self.provider, "get_kline", return_value=[]):
            self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])[0], "gray")
        # 国庆长假：09-30 信号，10-08 首个恢复交易日尚未收盘。
        # 有真实日 K（截至 09-30，假期无新 bar）→ 实际已收盘交易日数=0，不误杀。
        holiday_bars = [["2026-09-29", "10", "10", "10", "10", "1000"],
                        ["2026-09-30", "10", "10", "10", "10", "1000"]]
        ctx = pg.build_signal_context(self.path, signal(date="2026-09-30"), self.config,
                                      datetime(2026, 10, 8, 10))
        with patch.object(self.provider, "get_kline", return_value=holiday_bars):
            self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])[0], "gray")
        ctx = pg.build_signal_context(self.path, signal(date="2026-12-02"), self.config,
                                      datetime(2026, 12, 7, 15, 5))
        with patch.object(self.provider, "get_kline", return_value=[]):
            self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])[0], "reacting")

    def test_actual_trading_bars_not_unarchived_current_day(self):
        ctx = self.context()
        unarchived = history(first="2026-12-03")
        now = self.now.replace(hour=10)
        ctx = pg.build_signal_context(self.path, signal(), self.config, now)
        with patch.object(self.provider, "get_kline", return_value=unarchived):
            self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])[0], "gray")
        index = [["2026-12-03", "10", "10", "10", "10", "1000"],
                 ["2026-12-04", "10", "10", "10", "10", "1000"]]
        ctx = pg.build_signal_context(self.path, signal(), self.config, datetime(2026, 12, 4, 15, 5))
        with patch.object(self.provider, "get_kline", side_effect=[index, []]):
            status, reason, _ = adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])
        self.assertEqual((status, reason), ("reacting", "max_wait_trading_days"))

    def test_both_entries_parse_companies(self):
        text = signal(targets="[]").replace("signal_targets:\n[]", "companies:\n- 300843_测试")
        ctx = pg.build_signal_context(self.path, text, self.config, self.now)
        with patch.object(self.provider, "get_kline", return_value=history()) as fetch:
            status, _, metrics = adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"])
        self.assertEqual((status, metrics[0]["code"]), ("unreacted", "300843"))
        self.assertIn("300843", fetch.call_args_list[1].args)

    def test_no_targets_missing_date_expire_instead_of_staying_gray(self):
        for text in (signal(date="2026-11-02", targets="[]"), signal(date="invalid")):
            self.path.write_text(text)
            old = datetime(2026, 11, 2, 15, 5).timestamp()
            import os
            os.utime(self.path, (old, old))
            ctx = pg.build_signal_context(self.path, text, self.config, self.now)
            self.assertEqual(adj.adjudicate(ctx, self.provider, self.market["t1_adjudication"],
                                            reference_bars=[])[0], "reacting")


class RetryStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.kb = self.root / "kb"
        self.sig = self.kb / "03_memory/signals/shared-signal.md"
        self.sig.parent.mkdir(parents=True)
        self.sig.write_text(signal(status="gray"))
        self.env = {"INVESTRAG_RUN_DIR": str(self.root / "run"), "INVESTRAG_RUNTIME_ROOT": str(self.root / "runtime"),
                    "INVESTRAG_PUSH_GATE_LOG": str(self.root / "gate_decisions.jsonl")}
        self.patcher = patch.dict(os.environ, self.env)
        self.patcher.start()
        self.now = datetime(2026, 12, 3, 15, 5)

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def run_adj(self, kline=None, *, apply=True, repush=True):
        with patch.object(md.MarketDataProvider, "get_kline", return_value=kline or history()):
            return adj.main(["--kb-root", str(self.kb), *(["--apply"] if apply else []),
                             *(["--repush"] if repush else [])], now=self.now)

    def test_send_failure_is_retryable_and_success_is_idempotent(self):
        pusher = importlib.import_module("feishu_signal_pusher")
        calls = []

        def channel(text):
            calls.append(text)
            return {"code": -1 if len(calls) == 1 else 0, "channel": "mock"}

        with patch.object(pusher, "push_via_available_channel", side_effect=channel):
            self.assertEqual(self.run_adj(), 1)
            self.assertIn("price_status_repush_pending: true", self.sig.read_text())
            self.assertIn("pushed: false", self.sig.read_text())
            self.assertEqual(self.run_adj(), 0)
            self.assertEqual(len(calls), 2)
            self.assertIn("pushed: true", self.sig.read_text())
            self.assertNotIn("price_status_repush_pending: true", self.sig.read_text())
            self.assertEqual(self.run_adj(), 0)
            self.assertEqual(len(calls), 2)
        rows = [json.loads(line) for line in Path(self.env["INVESTRAG_PUSH_GATE_LOG"]).read_text().splitlines()]
        self.assertEqual([row["push_result"] for row in rows[:2]],
                         ["send_failed:mock:-1", "sent:mock"])
        self.assertEqual(len(rows), 2)  # 成功后复跑因已 pushed 不再处理、不重发、不重复记日志
        self.assertTrue(all(row["event_type"] == "t1_adjudication" for row in rows))

    def test_dry_run_never_changes_signal_or_sends(self):
        before = self.sig.read_bytes()
        with patch.object(adj, "send_signal", side_effect=AssertionError("干跑不得外发")):
            self.assertEqual(self.run_adj(apply=False), 0)
        self.assertEqual(self.sig.read_bytes(), before)

    def test_sidecar_recovers_without_overwriting_existing_status(self):
        self.sig.write_text(signal(status="gray"))
        pg.pending_path(self.sig).write_text("gray\n")
        self.assertEqual(self.run_adj(repush=False), 0)
        self.assertFalse(pg.pending_path(self.sig).exists())
        self.assertIn("price_status: unreacted", self.sig.read_text())

    def test_config_error_leaves_pending_state_and_exits_one(self):
        config = self.root / "bad.json"
        config.write_text("{")
        before = self.sig.read_bytes()
        with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config)}):
            self.assertEqual(self.run_adj(), 1)
        self.assertEqual(self.sig.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
