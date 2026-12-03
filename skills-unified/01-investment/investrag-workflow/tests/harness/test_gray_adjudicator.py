"""gray T+1 裁决器：次日缩量微涨→unreacted；否则 reacting；缺数据 T+2 强制 reacting。"""
import importlib.util
import unittest
from datetime import date
from pathlib import Path

ADJ = Path(__file__).resolve().parents[2] / "scripts/harness/adapters/gray_adjudicator.py"
spec = importlib.util.spec_from_file_location("adj_under_test", ADJ)
adj = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adj)

# K线行格式 [date, open, close, high, low, volume]
K = [
    ["2026-12-01", "10", "10", "10", "10", "1000"],
    ["2026-12-02", "10", "10.8", "11", "10", "2100"],   # 信号日 +8%（gray）
    ["2026-12-03", "10.8", "10.9", "11", "10.7", "1500"], # T+1 +0.9% 量比0.71
]


class AdjudicateTests(unittest.TestCase):
    def test_quiet_next_day_becomes_unreacted(self):
        self.assertEqual(adj.adjudicate("2026-12-02", K, date(2026, 12, 3)), "unreacted")

    def test_hot_next_day_becomes_reacting(self):
        k = K[:2] + [["2026-12-03", "10.8", "12", "12", "10.8", "3000"]]
        self.assertEqual(adj.adjudicate("2026-12-02", k, date(2026, 12, 3)), "reacting")

    def test_volume_expansion_even_flat_price_is_reacting(self):
        k = K[:2] + [["2026-12-03", "10.8", "10.9", "11", "10.8", "2500"]]
        self.assertEqual(adj.adjudicate("2026-12-02", k, date(2026, 12, 3)), "reacting")

    def test_no_next_bar_waits_one_day_then_forces_reacting(self):
        self.assertEqual(adj.adjudicate("2026-12-02", K[:2], date(2026, 12, 3)), "gray")
        self.assertEqual(adj.adjudicate("2026-12-02", K[:2], date(2026, 12, 4)), "reacting")


class RegexTests(unittest.TestCase):
    def test_quoted_and_commented_price_status_parsed(self):
        import importlib.util as iu
        p = Path(__file__).resolve().parents[2] / "scripts/harness/adapters/feishu_signal_pusher.py"
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"INVESTRAG_KB_ROOT": "/tmp", "INVESTRAG_RUN_DIR": "/tmp"}):
            sp = iu.spec_from_file_location("pusher_regex_test", p)
            mod = iu.module_from_spec(sp); sp.loader.exec_module(mod)
        self.assertEqual(mod.extract_price_status('price_status: "reacting"\n'), "reacting")
        self.assertEqual(mod.extract_price_status("price_status: 'reacting'\n"), "reacting")
        self.assertEqual(mod.extract_price_status("price_status: reacting  # note\n"), "reacting")


if __name__ == "__main__":
    unittest.main()


class PushChannelTests(unittest.TestCase):
    def test_lark_cli_fallback_when_no_env_credentials(self):
        import os
        from unittest.mock import patch, MagicMock
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("FEISHU_APP_ID", None)
            os.environ.pop("FEISHU_APP_SECRET", None)
            proc = MagicMock(returncode=0, stdout='{"ok": true}', stderr="")
            with patch("subprocess.run", return_value=proc) as run:
                r = adj._push_via_available_channel("test msg")
            self.assertEqual(r["code"], 0)
            self.assertEqual(r["channel"], "lark-cli")
            self.assertEqual(run.call_args[0][0][0], "lark-cli")

    def test_lark_cli_failure_reported_not_silent(self):
        import os
        from unittest.mock import patch, MagicMock
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("FEISHU_APP_ID", None)
            proc = MagicMock(returncode=1, stdout="", stderr="auth expired")
            with patch("subprocess.run", return_value=proc):
                r = adj._push_via_available_channel("test msg")
            self.assertEqual(r["code"], -1)
            self.assertIn("auth expired", r["error"])
