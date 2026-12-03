"""Tests for post-log sync in finagent-workflow-runner."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve().parents[1] / "finagent-workflow-runner.py"
SPEC = importlib.util.spec_from_file_location("finagent_workflow_runner", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class PostLogSyncTests(unittest.TestCase):
    def test_manifest_uses_only_actual_workflow_products(self):
        with tempfile.TemporaryDirectory() as td:
            kb = Path(td) / "kb"
            runtime = Path(td) / "runtime"
            kb.mkdir()
            runtime.mkdir()
            raw = kb / "01_sources/raw/finagent/raw.md"
            extracted = kb / "01_sources/extracted/finagent/extracted.md"
            source_index = kb / "01_sources/source_index/finagent/index.md"
            log = kb / "log.md"
            research = kb / "01_sources/research/themes/research.md"
            for path in (raw, extracted, source_index, log, research):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("artifact\n", encoding="utf-8")
            outputs = {}
            for name, artifacts in {
                "ingest": [raw], "extract": [extracted, research, source_index],
                "log": [log, source_index],
            }.items():
                output = runtime / f"{name}.json"
                output.write_text(json.dumps({"artifacts": [str(p) for p in artifacts]}), encoding="utf-8")
                outputs[name] = output
            steps = [{"step_name": name, "status": "success", "output_ref": str(outputs[name])}
                     for name in ("ingest", "extract", "log")]
            fake = Mock(return_value=subprocess.CompletedProcess([], 0, "NOOP", ""))
            runner.sync_completed_run(steps, kb, subprocess_run=fake)
            args = fake.call_args.args[0]
            self.assertEqual(args[0], str(kb / "scripts/sync_github.sh"))
            self.assertEqual(args[1], "finagent: 入库完成")
            self.assertEqual(set(args[2:]), {str(p.resolve()) for p in (raw, extracted, source_index, log, research)})
            self.assertNotIn(str(runtime), " ".join(args))
            self.assertEqual(fake.call_args.kwargs["cwd"], str(kb))

    def test_failed_sync_logs_retry_without_raising(self):
        with tempfile.TemporaryDirectory() as td:
            kb = Path(td) / "kb"
            kb.mkdir()
            runtime = Path(td) / "runtime"
            runtime.mkdir()
            products = [kb / "log.md", kb / "01_sources/raw/finagent/raw.md",
                        kb / "01_sources/extracted/finagent/extracted.md",
                        kb / "01_sources/source_index/finagent/index.md"]
            for path in products:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("artifact\n", encoding="utf-8")
            outputs = {}
            for name, artifacts in {"ingest": [products[1]], "extract": [products[2], products[3]],
                                    "log": [products[0], products[3]]}.items():
                output = runtime / f"{name}.json"
                output.write_text(json.dumps({"artifacts": [str(p) for p in artifacts]}), encoding="utf-8")
                outputs[name] = output
            steps = [{"step_name": name, "status": "success", "output_ref": str(outputs[name])}
                     for name in outputs]
            fake = Mock(side_effect=OSError("offline"))
            logger = Mock()
            runner.sync_completed_run(steps, kb, subprocess_run=fake, logger=logger)
            logger.exception.assert_called_once()
            retry = kb / "outputs/finagent_sync_retry.jsonl"
            self.assertTrue(retry.is_file())
            record = json.loads(retry.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(record["status"], "retry_required")
            self.assertIn("offline", record["error"])

    def test_failed_log_step_does_not_sync(self):
        with tempfile.TemporaryDirectory() as td:
            fake = Mock()
            runner.sync_completed_run([{"step_name": "log", "status": "failed"}], Path(td),
                                      subprocess_run=fake)
            fake.assert_not_called()
