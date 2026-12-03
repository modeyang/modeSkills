"""推送闸 v1.2：price_status 三态否决/延迟/放行；字段缺失向后兼容。"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ADAPTER = Path(__file__).resolve().parents[2] / "scripts/harness/adapters/feishu_signal_pusher.py"


def load_module(kb_root: Path, run_dir: Path):
    with patch.dict(os.environ, {"INVESTRAG_KB_ROOT": str(kb_root), "INVESTRAG_RUN_DIR": str(run_dir)}):
        spec = importlib.util.spec_from_file_location("pusher_under_test", ADAPTER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    return mod


SIGNAL_TMPL = """---
title: 测试信号
rating: B+
signal_tier: B+
pushed: false
{price_line}---

# body
"""


class PushGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.kb = Path(self.temp.name) / "kb"
        self.run = Path(self.temp.name) / "run"
        self.kb.mkdir(); self.run.mkdir()
        self.mod = load_module(self.kb, self.run)

    def tearDown(self):
        self.temp.cleanup()

    def _signal(self, price_status=None):
        price_line = f"price_status: {price_status}\n" if price_status else ""
        p = self.kb / "sig.md"
        p.write_text(SIGNAL_TMPL.format(price_line=price_line))
        (self.run / "step5_signal.json").write_text(json.dumps({"artifacts": [str(p)]}))
        return p

    def test_extract_price_status(self):
        self.assertEqual(self.mod.extract_price_status("price_status: reacting\n"), "reacting")
        self.assertIsNone(self.mod.extract_price_status("rating: B+\n"))

    def test_reacting_vetoed_no_push(self):
        self._signal("reacting")
        with patch.object(self.mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")):
            rc = self.mod.main()
        self.assertEqual(rc, 0)
        out = json.loads((self.run / "step6_signal_push.json").read_text())
        self.assertFalse(out["pushed"])
        self.assertIn("push_gate_veto", out["summary"])

    def test_overreacted_and_digested_vetoed(self):
        for st in ("overreacted", "digested"):
            self._signal(st)
            with patch.object(self.mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")):
                self.assertEqual(self.mod.main(), 0)

    def test_gray_deferred(self):
        self._signal("gray")
        with patch.object(self.mod, "feishu_push_markdown", side_effect=AssertionError("不得推送")):
            rc = self.mod.main()
        out = json.loads((self.run / "step6_signal_push.json").read_text())
        self.assertFalse(out["pushed"])
        self.assertIn("push_gate_defer", out["summary"])

    def test_unreacted_pushes(self):
        p = self._signal("unreacted")
        with patch.object(self.mod, "feishu_push_markdown", return_value={"code": 0}):
            rc = self.mod.main()
        self.assertEqual(rc, 0)
        self.assertIn("pushed: true", p.read_text())

    def test_missing_field_backward_compatible_pushes(self):
        p = self._signal(None)
        with patch.object(self.mod, "feishu_push_markdown", return_value={"code": 0}):
            rc = self.mod.main()
        self.assertEqual(rc, 0)
        self.assertIn("pushed: true", p.read_text())


if __name__ == "__main__":
    unittest.main()
