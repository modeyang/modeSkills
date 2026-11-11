from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "contract_tool.py"
SPEC = importlib.util.spec_from_file_location("contract_tool", SCRIPT)
assert SPEC and SPEC.loader
TOOL = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = TOOL
SPEC.loader.exec_module(TOOL)

audit_architecture = TOOL.audit_architecture
scaffold_contract = TOOL.scaffold_contract
verify_evals = TOOL.verify_evals


class TestContractTool(unittest.TestCase):

    def test_audit_keep_subagent_on_redlines(self):
        """测试触碰三大保留红线时坚决输出 KEEP_SUBAGENT"""
        # 红线 1: 上下文过载
        res1 = audit_architecture({"context_bloat_degradation": True, "subagent_count": 5})
        self.assertFalse(res1["should_fold"])
        self.assertEqual(res1["verdict"], "KEEP_SUBAGENT")
        self.assertTrue(any("上下文过载" in r for r in res1["reasons"]))

        # 红线 2: 丢弃式强并行
        res2 = audit_architecture({"is_parallel": True, "is_context_disposable": True})
        self.assertFalse(res2["should_fold"])
        self.assertEqual(res2["verdict"], "KEEP_SUBAGENT")

        # 红线 3: 指令冲突
        res3 = audit_architecture({"has_conflicting_tools_or_prompts": True})
        self.assertFalse(res3["should_fold"])
        self.assertEqual(res3["verdict"], "KEEP_SUBAGENT")

    def test_audit_recommend_fold(self):
        """测试高延迟与传话游戏场景下输出折叠建议"""
        res = audit_architecture({
            "subagent_count": 4,
            "latency_overhead_ratio": 2.0,
            "has_lossy_summary_handoff": True,
            "is_serially_chained": True,
        })
        self.assertTrue(res["should_fold"])
        self.assertEqual(res["verdict"], "FOLD_TO_MAIN_LOOP")
        self.assertTrue(len(res["recommended_phases"]) >= 2)

    def test_scaffold_contract(self):
        """测试四大支柱契约工件完整生成"""
        tmp_dir = tempfile.mkdtemp()
        try:
            files = scaffold_contract("Order Service", tmp_dir, "订单管理与履约")
            self.assertEqual(len(files), 4)

            # 验证各文件存在且内容合法
            cap_file = os.path.join(tmp_dir, "order-service_capability.json")
            fsm_file = os.path.join(tmp_dir, "order-service_fsm.json")
            eval_file = os.path.join(tmp_dir, "order-service_eval_suite.json")
            probe_file = os.path.join(tmp_dir, "order-service_probe.py")

            self.assertTrue(os.path.exists(cap_file))
            self.assertTrue(os.path.exists(fsm_file))
            self.assertTrue(os.path.exists(eval_file))
            self.assertTrue(os.path.exists(probe_file))

            with open(cap_file, encoding="utf-8") as f:
                cap_data = json.load(f)
                self.assertEqual(cap_data["capability_id"], "order-service")
                self.assertIn("invariants", cap_data)

            with open(fsm_file, encoding="utf-8") as f:
                fsm_data = json.load(f)
                self.assertIn("max_turns", fsm_data["budget"])

            with open(eval_file, encoding="utf-8") as f:
                eval_data = json.load(f)
                self.assertTrue(len(eval_data["cases"]) >= 2)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_verify_evals_no_flips(self):
        """测试无翻转用例时验证通过"""
        tmp_dir = tempfile.mkdtemp()
        try:
            base_file = os.path.join(tmp_dir, "base.json")
            curr_file = os.path.join(tmp_dir, "curr.json")

            base_cases = [{"id": "c1", "passed": True}, {"id": "c2", "passed": False}]
            curr_cases = [{"id": "c1", "passed": True}, {"id": "c2", "passed": True}]

            with open(base_file, "w", encoding="utf-8") as f:
                json.dump(base_cases, f)
            with open(curr_file, "w", encoding="utf-8") as f:
                json.dump(curr_cases, f)

            res = verify_evals(base_file, curr_file)
            self.assertTrue(res["passed"])
            self.assertEqual(len(res["regression_flips"]), 0)
            self.assertEqual(res["exit_code"], 0)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_verify_evals_with_flips(self):
        """测试检测到 Task Flip 时阻断熔断"""
        tmp_dir = tempfile.mkdtemp()
        try:
            base_file = os.path.join(tmp_dir, "base.json")
            curr_file = os.path.join(tmp_dir, "curr.json")

            # c1 原先通过，折叠后失败
            base_cases = [{"id": "c1", "passed": True}, {"id": "c2", "passed": True}]
            curr_cases = [{"id": "c1", "passed": False}, {"id": "c2", "passed": True}]

            with open(base_file, "w", encoding="utf-8") as f:
                json.dump(base_cases, f)
            with open(curr_file, "w", encoding="utf-8") as f:
                json.dump(curr_cases, f)

            res = verify_evals(base_file, curr_file)
            self.assertFalse(res["passed"])
            self.assertIn("c1", res["regression_flips"])
            self.assertEqual(res["exit_code"], 1)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)


class TestCLI(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                              capture_output=True, text=True)

    def test_reject_unsafe_scaffolds_and_invalid_evals(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("../escape", "a/b", "a\\b", "..", "bad!", ""):
                out = root / "output"
                result = self.run_cli("scaffold", "--name", name, "-o", out)
                self.assertNotEqual(result.returncode, 0, name)
                self.assertFalse(out.exists())
            self.assertNotEqual(self.run_cli("scaffold", "--name", "x").returncode, 0)
            self.assertEqual(self.run_cli("scaffold", "--name", "x", "-o", root / "output").returncode, 0)
            probe = root / "output/x_probe.py"
            base, current = root / "base", root / "current"
            base.write_text('{"a": true}')
            for data in ('[]', '{}', 'null', '42', '[{}]', '[{"id":"a","passed":1}]', '[{"id":"a","passed":true},{"id":"a","passed":false}]', '{"a":{}}', '{bad'):
                current.write_text(data)
                for cmd in ([sys.executable, str(SCRIPT), "verify", "-b", str(base), "-c", str(current)], [sys.executable, str(probe), str(base), str(current)]):
                    result = subprocess.run(cmd, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1, (data, result.stdout, result.stderr))
                    self.assertIn("ERROR", result.stderr)
            current.write_text('[{"case_id":"a","passed":true}]')
            self.assertEqual(subprocess.run([sys.executable, str(probe), str(base), str(current)]).returncode, 0)

    def test_cli_audit_and_scaffold(self):
        audit = self.run_cli("audit", "--context-degraded")
        self.assertEqual(audit.returncode, 0)
        self.assertEqual(json.loads(audit.stdout)["verdict"], "KEEP_SUBAGENT")
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_cli("scaffold", "--name", "Example", "--output-dir", directory)
            self.assertEqual(result.returncode, 0)
            self.assertEqual(len(list(Path(directory).iterdir())), 4)

    def test_cli_verify_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as directory:
            base, current = Path(directory) / "base.json", Path(directory) / "current.json"
            base.write_text('[{"id":"a","passed":true}]', encoding="utf-8")
            current.write_text('[{"id":"a","passed":true}]', encoding="utf-8")
            self.assertEqual(self.run_cli("verify", "-b", base, "-c", current).returncode, 0)
            current.write_text('[{"id":"a","passed":false}]', encoding="utf-8")
            self.assertEqual(self.run_cli("verify", "-b", base, "-c", current).returncode, 1)
            current.write_text('{broken', encoding="utf-8")
            result = self.run_cli("verify", "-b", base, "-c", current)
            self.assertEqual(result.returncode, 1)
            self.assertIn("读取 JSON", result.stderr)
            self.assertEqual(self.run_cli("audit", "--input", current).returncode, 1)
            self.assertEqual(self.run_cli("verify").returncode, 2)


if __name__ == "__main__":
    unittest.main()
