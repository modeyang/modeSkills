"""推送入口端到端：干跑零副作用、T0→T1→补推重试闭环、配置损坏 fail-closed。"""

import importlib
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from test_push_gate import signal

ADAPTERS = Path(__file__).resolve().parents[2] / "scripts/harness/adapters"
sys.path.insert(0, str(ADAPTERS))
pusher = importlib.import_module("feishu_signal_pusher")
adj = importlib.import_module("gray_adjudicator")
pg = importlib.import_module("push_gate")
md = importlib.import_module("market_data")


def kline(last="2026-12-02", close=10.0, volume=1000):
    rows = [[f"2026-11-{day:02d}", "10", "10", "10", "10", "2000"] for day in range(10, 30)]
    return rows + [["2026-12-01", "10", "10", "10", "10", "1000"],
                   [last, "10", str(close), str(close), "10", str(volume)]]


def t1_kline():
    # 信号日 12-02 收 10.6（量 2500），次日 12-03 收 10.7（量 1500）→ 缩量微涨。
    return kline(close=10.6, volume=2500) + [["2026-12-03", "10.6", "10.7", "10.7", "10.6", "1500"]]


class PusherFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.kb = self.root / "kb"
        self.run_dir = self.root / "run"
        self.signals = self.kb / "03_memory/signals"
        self.signals.mkdir(parents=True)
        self.run_dir.mkdir()
        self.sig = self.signals / "shared-signal.md"
        self.env = {"INVESTRAG_KB_ROOT": str(self.kb), "INVESTRAG_RUN_DIR": str(self.run_dir),
                    "INVESTRAG_RUNTIME_ROOT": str(self.root / "runtime"),
                    "INVESTRAG_PUSH_GATE_LOG": str(self.root / "gate_decisions.jsonl"),
                    "INVESTRAG_RUN_ID": "e2e-run"}
        self.patcher = patch.dict(os.environ, self.env, clear=False)
        self.patcher.start()
        os.environ.pop("INVESTRAG_PUSH_GATE_CONFIG", None)
        os.environ.pop("FEISHU_APP_ID", None)
        os.environ.pop("FEISHU_APP_SECRET", None)

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def prepare(self, text):
        self.sig.write_text(text, encoding="utf-8")
        (self.run_dir / "step5_signal.json").write_text(json.dumps({"artifacts": [str(self.sig)]}))

    def push(self, klines=None):
        buf = io.StringIO()

        def get_kline(provider, code, suffix, signal_date, now):
            return klines(code) if callable(klines) else klines

        with patch.object(md.MarketDataProvider, "get_kline", get_kline), \
                redirect_stdout(buf):
            rc = pusher.main()
        return rc, json.loads(buf.getvalue())

    def output(self):
        return json.loads((self.run_dir / "step6_signal_push.json").read_text())

    def logs(self):
        path = Path(self.env["INVESTRAG_PUSH_GATE_LOG"])
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


class AdmissionRegressionTests(PusherFixture):
    def test_low_and_missing_tiers_never_bypass(self):
        for enabled, dry in ((True, False), (False, False), (True, True)):
            config = pg.default_config()
            config["global"].update(enabled=enabled, dry_run=dry)
            config_path = self.root / "gate.json"
            config_path.write_text(json.dumps(config))
            with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config_path)}):
                for tier in ("B", "C", "D", None):
                    self.prepare(signal(tier=tier, status="unreacted"))
                    with patch.object(pusher, "push_via_available_channel",
                                      side_effect=AssertionError("低评级不得外发")), \
                            patch.object(md.MarketDataProvider, "get_kline",
                                         side_effect=AssertionError("低评级不得拉行情")):
                        rc, out = self.push()
                    self.assertEqual(rc, 0)
                    self.assertFalse(out["pushed"])
                    self.assertIn("below threshold", out["summary"])

    def test_high_tiers_and_grade_push(self):
        for tier in ("B+", "A-", "A", "A+"):
            for field in ("signal_tier", "rating", "grade"):
                self.prepare(signal(tier=None, status="unreacted", **{field: tier}))
                with patch.object(pusher, "push_via_available_channel",
                                  return_value={"code": 0, "channel": "mock"}):
                    rc, out = self.push()
                self.assertEqual((rc, out["pushed"]), (0, True), (tier, field))

    def test_existing_status_gate_kept(self):
        for status, marker in (("reacting", "push_gate_veto"), ("overreacted", "push_gate_veto"),
                               ("digested", "push_gate_veto"), ("gray", "push_gate_defer"),
                               ("reactng", "push_gate_veto")):
            self.prepare(signal(status=status))
            with patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("不得外发")):
                rc, out = self.push()
            self.assertEqual(rc, 0)
            self.assertIn(marker, out["summary"])

    def test_message_format_unchanged(self):
        self.prepare(signal(status="unreacted"))
        sent = []
        with patch.object(pusher, "push_via_available_channel",
                          side_effect=lambda text: sent.append(text) or {"code": 0, "channel": "mock"}):
            self.push()
        first_line = sent[0].splitlines()[0]
        self.assertEqual(first_line, "【INVESTRAG Signal | B+级】")
        self.assertNotIn("price_status", sent[0])

    def test_lark_cli_fallback_when_no_credentials(self):
        self.prepare(signal(status="unreacted"))
        proc = type("P", (), {"returncode": 0, "stdout": '{"ok": true}', "stderr": ""})()
        with patch("subprocess.run", return_value=proc) as run:
            rc, out = self.push()
        self.assertEqual((rc, out["pushed"]), (0, True))
        self.assertEqual(run.call_args.args[0][0], "lark-cli")


class DryRunTests(PusherFixture):
    def test_dry_run_byte_identical_and_zero_calls(self):
        config = pg.default_config()
        config["global"]["dry_run"] = True
        config_path = self.root / "gate.json"
        config_path.write_text(json.dumps(config))
        self.prepare(signal())
        before = {p: p.read_bytes() for p in self.signals.iterdir()}
        with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config_path)}), \
                patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("干跑不得外发")):
            rc, out = self.push(klines=kline(close=10.6, volume=2500))
        self.assertEqual(rc, 0)
        self.assertFalse(out["pushed"])
        self.assertIn("dry_run", out["summary"])
        self.assertEqual({p: p.read_bytes() for p in self.signals.iterdir()}, before)
        self.assertFalse((self.run_dir / "step6_signal_push.json").exists())
        rows = self.logs()
        self.assertEqual(rows[0]["shadow_verdict"], "defer")
        self.assertEqual(rows[0]["final_verdict"], "allow")
        self.assertEqual(rows[0]["targets_metrics"][0]["data_source"], "tencent_kline")

    def test_rollout_miss_is_also_shadow(self):
        config = pg.default_config()
        config["global"]["rollout_pct"] = 0
        config_path = self.root / "gate.json"
        config_path.write_text(json.dumps(config))
        self.prepare(signal())
        before = self.sig.read_bytes()
        with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config_path)}), \
                patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("灰度未命中不得外发")):
            rc, _ = self.push(klines=kline(close=12, volume=3000))
        self.assertEqual(rc, 0)
        self.assertEqual(self.sig.read_bytes(), before)
        self.assertEqual(self.logs()[0]["shadow_verdict"], "veto")


class EndToEndTests(PusherFixture):
    def test_defer_adjudicate_retry_success_no_resend(self):
        self.prepare(signal())
        # T0：放量温和上涨 → gray 延期，不外发。
        with patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("T0不得外发")):
            rc, out = self.push(klines=kline(close=10.6, volume=2500))
        self.assertEqual(rc, 0)
        self.assertIn("push_gate_defer", out["summary"])
        self.assertIn("price_status: gray", self.sig.read_text())
        self.assertIn("fact_status: unverified", self.sig.read_text())

        # T1：次日缩量微涨 → unreacted，补推第一次失败，可重试。
        next_day = t1_kline()
        now = datetime(2026, 12, 3, 15, 5)
        attempts = []

        def channel(text):
            attempts.append(text)
            return {"code": -1 if len(attempts) == 1 else 0, "channel": "mock"}

        with patch.object(md.MarketDataProvider, "get_kline", return_value=next_day), \
                patch.object(pusher, "push_via_available_channel", side_effect=channel):
            self.assertEqual(adj.main(["--kb-root", str(self.kb), "--apply", "--repush"], now=now), 1)
            self.assertIn("price_status_repush_pending: true", self.sig.read_text())
            self.assertEqual(adj.main(["--kb-root", str(self.kb), "--apply", "--repush"], now=now), 0)
            self.assertIn("pushed: true", self.sig.read_text())
            self.assertEqual(adj.main(["--kb-root", str(self.kb), "--apply", "--repush"], now=now), 0)
        self.assertEqual(len(attempts), 2)
        # 复跑 pusher：已 pushed 不重发。
        with patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("成功后不得重发")):
            rc, out = self.push(klines=next_day)
        self.assertEqual(rc, 0)
        self.assertIn("already pushed", out["summary"])
        rows = self.logs()
        self.assertEqual(rows[0]["event_type"], "t0_push_gate")
        t1 = [row for row in rows if row["event_type"] == "t1_adjudication"]
        self.assertEqual([row["pushed"] for row in t1[:2]], [False, True])
        self.assertEqual({row["run_id"] for row in rows}, {"e2e-run"})

    def test_market_failure_persists_gray_and_sidecar(self):
        self.prepare(signal())
        with patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("缺数据不得外发")):
            rc, out = self.push(klines=None)
        self.assertEqual(rc, 0)
        self.assertIn("push_gate_defer", out["summary"])
        text = self.sig.read_text()
        self.assertIn("price_status: gray", text)
        self.assertIn("price_status_source: fail_closed", text)
        self.assertTrue(self.logs()[0]["fail_closed_triggered"])
        # 落盘失败 → 旁路文件，裁决器回收。
        self.prepare(signal())
        with patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("不得外发")), \
                patch.object(pg, "update_frontmatter", side_effect=OSError("disk full")):
            rc, _ = self.push(klines=None)
        self.assertEqual(rc, 0)
        self.assertIn("push_gate_defer", out["summary"])
        sidecar = pg.pending_path(self.sig)
        self.assertTrue(sidecar.exists())
        with patch.object(md.MarketDataProvider, "get_kline",
                          return_value=t1_kline()):
            adj.main(["--kb-root", str(self.kb), "--apply"], now=datetime(2026, 12, 3, 15, 5))
        self.assertFalse(sidecar.exists())
        self.assertIn("price_status: unreacted", self.sig.read_text())

    def test_broken_config_fail_closed_exit_one_and_recoverable(self):
        config_path = self.root / "broken.json"
        config_path.write_text("{broken")
        self.prepare(signal())
        with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config_path)}), \
                patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("配置损坏不得外发")), \
                patch.object(md.MarketDataProvider, "get_kline", side_effect=AssertionError("配置损坏不得拉行情")):
            rc, out = self.push()
        self.assertEqual(rc, 1)
        self.assertEqual(out["status"], "failed")
        self.assertIn("config_invalid_fail_closed", out["summary"])
        text = self.sig.read_text()
        self.assertIn("price_status: gray", text)
        self.assertIn("price_status_source: fail_closed", text)
        rows = self.logs()
        self.assertEqual(rows[0]["config_version"], "invalid")
        # 修复配置后裁决器可以接管该 gray。
        config_path.write_text(json.dumps(pg.default_config()))
        with patch.object(md.MarketDataProvider, "get_kline",
                          return_value=t1_kline()):
            rc = adj.main(["--kb-root", str(self.kb), "--apply"], now=datetime(2026, 12, 3, 15, 5))
        self.assertEqual(rc, 0)
        self.assertIn("price_status: unreacted", self.sig.read_text())

    def test_broken_config_low_tier_still_skips_without_persisting(self):
        config_path = self.root / "broken.json"
        config_path.write_text("{broken")
        self.prepare(signal(tier="C"))
        before = self.sig.read_bytes()
        with patch.dict(os.environ, {"INVESTRAG_PUSH_GATE_CONFIG": str(config_path)}), \
                patch.object(pusher, "push_via_available_channel", side_effect=AssertionError("不得外发")):
            rc, out = self.push()
        self.assertEqual(rc, 1)
        self.assertEqual(self.sig.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
