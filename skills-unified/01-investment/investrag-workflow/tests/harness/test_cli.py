import contextlib
import importlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.harness import models
from scripts.harness.bridges.workflow_steps import WorkflowStepBridge
from scripts.harness.cli import main
from scripts.harness.ledger import HarnessLedger
from scripts.harness.skills.observer import SkillObserver


class CLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = f"{self.temp.name}/cli.db"

    def tearDown(self):
        self.temp.cleanup()

    def _run_cli(self, args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--db-path", self.db_path] + args)
        return code, output.getvalue().strip()

    def test_run_status_retry_and_review(self):
        code, out = self._run_cli([
            "run",
            "--source-type",
            "manual",
            "--source-uri",
            "manual://hello",
            "--fail-step",
            "verify",
            "--fail-error",
            "schema invalid",
        ])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        run_id = payload["run_id"]
        self.assertEqual(payload["status"], "failed")

        code, out = self._run_cli(["status", "--run-id", run_id])
        self.assertEqual(code, 0)
        status = json.loads(out)
        self.assertEqual(status["run"]["run_id"], run_id)

        code, out = self._run_cli(["retry", "--run-id", run_id])
        self.assertEqual(code, 0)
        retry_payload = json.loads(out)
        self.assertEqual(retry_payload["status"], "succeeded")

        code, out = self._run_cli(["review", "list"])
        self.assertEqual(code, 0)
        reviews = json.loads(out)
        self.assertIn("count", reviews)

    def test_report_and_audit_commands(self):
        code, _ = self._run_cli(["run", "--source-uri", "manual://ok"])
        self.assertEqual(code, 0)

        code, out = self._run_cli(["report", "daily"])
        self.assertEqual(code, 0)
        daily_payload = json.loads(out)
        self.assertIn("total_runs", daily_payload)
        self.assertIn("report_files", daily_payload)

        code, out = self._run_cli(["report", "failed"])
        self.assertEqual(code, 0)
        failed_payload = json.loads(out)
        self.assertIn("failed_runs", failed_payload)
        self.assertIn("report_files", failed_payload)

        code, out = self._run_cli(["audit", "artifacts"])
        self.assertEqual(code, 0)
        self.assertIn("checked", json.loads(out))

    def test_signal_and_memory_can_be_skipped(self):
        code, out = self._run_cli(["run", "--source-uri", "manual://skip", "--rating", "C"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "succeeded")

        code, out = self._run_cli(["status", "--run-id", payload["run_id"]])
        self.assertEqual(code, 0)
        status_payload = json.loads(out)
        step_map = {row["step_name"]: row["status"] for row in status_payload["steps"]}
        self.assertEqual(step_map["signal"], "skipped")
        self.assertEqual(step_map["memory"], "skipped")

    def test_real_step_bridge_runs_step2_to_step7(self):
        note_path = os.path.join(self.temp.name, "note.md")
        with open(note_path, "w", encoding="utf-8") as handle:
            handle.write("# 白酒跟踪\n贵州茅台 600519 #白酒\n")

        code, out = self._run_cli(
            [
                "run",
                "--source-type",
                "manual",
                "--source-uri",
                note_path,
                "--rating",
                "B",
            ]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        run_id = payload["run_id"]
        self.assertEqual(payload["status"], "succeeded")

        code, out = self._run_cli(["status", "--run-id", run_id])
        self.assertEqual(code, 0)
        status_payload = json.loads(out)
        step_map = {row["step_name"]: row for row in status_payload["steps"]}
        self.assertEqual(step_map["ingest"]["status"], "success")
        self.assertEqual(step_map["verify"]["status"], "skipped")
        self.assertEqual(step_map["extract"]["status"], "skipped")
        self.assertEqual(step_map["knowledge"]["status"], "skipped")
        self.assertEqual(step_map["signal"]["status"], "skipped")
        self.assertEqual(step_map["memory"]["status"], "skipped")
        self.assertEqual(step_map["log"]["status"], "skipped")

        self.assertTrue(os.path.exists(step_map["verify"]["output_ref"]))
        self.assertTrue(os.path.exists(step_map["extract"]["output_ref"]))
        self.assertTrue(os.path.exists(step_map["knowledge"]["output_ref"]))

    def test_default_database_root_uses_local_share(self):
        with patch.dict(os.environ, {}, clear=True):
            importlib.reload(models)
            self.assertEqual(
                models.DEFAULT_DB_PATH,
                str(Path.home() / ".local/share/investrag-workflow/data/investrag_harness.db"),
            )
        importlib.reload(models)

    def test_extracted_workflow_requires_explicit_kb_root(self):
        # main 的隔离门禁（#200）取代了 #201 的 env 回退：非 manual 运行不再读
        # INVESTRAG_KB_ROOT，必须由调用方在 context 里显式给 kb_root。
        isolated_kb = Path(self.temp.name) / "kb"
        bridge = WorkflowStepBridge(SkillObserver(HarnessLedger(self.db_path)))
        self.assertEqual(
            bridge._resolve_kb_root("extracted", "source.md", Path(self.temp.name), {"kb_root": str(isolated_kb)}),
            isolated_kb,
        )
        with self.assertRaises(ValueError):
            bridge._resolve_kb_root("extracted", "source.md", Path(self.temp.name), {})

    def test_external_step_receives_database_runtime_root(self):
        original = os.environ.get("INVESTRAG_STEP_CMD_VERIFY")
        os.environ["INVESTRAG_STEP_CMD_VERIFY"] = (
            "python3 -c \"import json,os;"
            "print(json.dumps({'status':'success','summary':os.environ['INVESTRAG_RUNTIME_ROOT']}))\""
        )
        try:
            code, out = self._run_cli(["run", "--source-uri", "manual://runtime-root"])
            self.assertEqual(code, 0)
            run_id = json.loads(out)["run_id"]
            code, out = self._run_cli(["status", "--run-id", run_id])
            self.assertEqual(code, 0)
            verify = next(row for row in json.loads(out)["steps"] if row["step_name"] == "verify")
            with open(verify["output_ref"], encoding="utf-8") as handle:
                payload = json.load(handle)
            self.assertEqual(payload["summary"], str(Path(self.temp.name).resolve()))
        finally:
            if original is None:
                os.environ.pop("INVESTRAG_STEP_CMD_VERIFY", None)
            else:
                os.environ["INVESTRAG_STEP_CMD_VERIFY"] = original

    def test_step_command_adapter_can_be_injected_by_env(self):
        original = os.environ.get("INVESTRAG_STEP_CMD_VERIFY")
        os.environ["INVESTRAG_STEP_CMD_VERIFY"] = (
            "python3 -c \"import json;"
            "print(json.dumps({'status':'success','summary':'verified-by-adapter','skill_name':'MX_FinData'}))\""
        )
        try:
            code, out = self._run_cli(["run", "--source-uri", "manual://adapter", "--rating", "B"])
            self.assertEqual(code, 0)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "succeeded")

            code, out = self._run_cli(["status", "--run-id", payload["run_id"]])
            self.assertEqual(code, 0)
            status_payload = json.loads(out)
            step_map = {row["step_name"]: row for row in status_payload["steps"]}
            self.assertEqual(step_map["verify"]["status"], "success")

            with open(step_map["verify"]["output_ref"], "r", encoding="utf-8") as handle:
                verify_payload = json.loads(handle.read())
            self.assertEqual(verify_payload["mode"], "external_command")
            self.assertEqual(verify_payload["summary"], "verified-by-adapter")
        finally:
            if original is None:
                os.environ.pop("INVESTRAG_STEP_CMD_VERIFY", None)
            else:
                os.environ["INVESTRAG_STEP_CMD_VERIFY"] = original


if __name__ == "__main__":
    unittest.main()
