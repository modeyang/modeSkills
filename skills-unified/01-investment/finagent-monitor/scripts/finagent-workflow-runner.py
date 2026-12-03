#!/usr/bin/env python3
"""Run FinAgent business steps using the installed INVESTRAG harness ledger/state machine."""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "v3"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True, help="installed investrag-workflow directory")
    parser.add_argument("--db-path", type=Path, required=True)
    parser.add_argument("--kb-root", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--source-uri", type=Path, required=True)
    run.add_argument("--rating", default="B+")
    for name in ("status", "retry"):
        command = commands.add_parser(name)
        command.add_argument("--run-id", required=True)
    args = parser.parse_args(argv)
    root = args.kb_root.expanduser().resolve()
    if not root.is_dir() or root == Path.home() or root == Path(root.anchor):
        parser.error("kb-root must be an existing dedicated knowledge directory")
    if not (root / "AGENTS.md").is_file() or not (root / "SCHEMA.md").is_file():
        parser.error("kb-root must contain AGENTS.md and SCHEMA.md")
    sys.path.insert(0, str(args.library.resolve() / "scripts"))
    workflow_steps = importlib.import_module("harness.bridges.workflow_steps")
    harness_ledger = importlib.import_module("harness.ledger")
    harness_models = importlib.import_module("harness.models")
    harness_orchestrator = importlib.import_module("harness.orchestrator")
    harness_observer = importlib.import_module("harness.skills.observer")
    WorkflowStepBridge = workflow_steps.WorkflowStepBridge
    HarnessLedger = harness_ledger.HarnessLedger
    RunRequest, StepResult = harness_models.RunRequest, harness_models.StepResult
    HarnessOrchestrator = harness_orchestrator.HarnessOrchestrator
    SkillObserver = harness_observer.SkillObserver

    spec = importlib.util.spec_from_file_location("finagent_business", Path(__file__).with_name("investrag_workflow_bridge.py"))
    if spec is None or spec.loader is None:
        parser.error("could not load investrag_workflow_bridge.py")
    business: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(business)
    business.KB_ROOT = root

    class FinAgentBridge(WorkflowStepBridge):
        def execute(self, step_name, context):
            run_dir = self._run_dir(context)
            business.RUN_DIR = run_dir
            business.SOURCE_URI = Path(context["source_uri"]).resolve()
            if step_name == "signal_push":
                result = {"status": "skipped", "mode": "direct_business", "artifacts": [],
                          "reason": "Signal decision is NO; no message is authorized by source intake"}
            else:
                artifacts = business.HANDLERS[step_name](business.load_payload())
                result = {"status": "success", "mode": "direct_business", "artifacts": [str(p) for p in artifacts]}
            output = run_dir / f"finagent_step_{step_name}.json"
            business.write_text(output, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
            if step_name != "signal_push":
                business.validate_step(step_name, {"status": result["status"], "output_ref": str(output), "input_ref": str(business.SOURCE_URI)},
                                       kb_root=root, runtime_root=run_dir)
            self.observer.record(run_id=context["run_id"], step_name=step_name,
                step_attempt=context.get("step_attempt", 1), skill_name="finagent-research-intake",
                status=result["status"], call_role="primary", input_summary=str(business.SOURCE_URI),
                output_summary=str(result.get("reason") or "source-grounded business step completed"),
                output_artifact_path=str(output), quality_flag="source_processing_only")
            return StepResult(status=result["status"], output_ref=str(output))

    ledger = HarnessLedger(str(args.db_path.resolve()))
    observer = SkillObserver(ledger)
    orchestrator = HarnessOrchestrator(ledger, FinAgentBridge(observer))
    if args.command == "status":
        payload = {"run": ledger.get_run(args.run_id), "steps": ledger.list_steps(args.run_id)}
    else:
        if args.command == "retry":
            # A successful ledger row with a missing/corrupt artifact must execute again.
            for step in ledger.list_steps(args.run_id):
                if step.get("status") != "success" or step["step_name"] == "signal_push":
                    continue
                try:
                    business.validate_step(step["step_name"], step, kb_root=root, runtime_root=args.db_path.resolve().parent)
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    ledger.update_step(args.run_id, step["step_name"], attempt=int(step["attempt"]), status="failed")
                    break
        result = (orchestrator.run(RunRequest(source_type="extracted", source_uri=str(args.source_uri.resolve()), rating=args.rating))
                  if args.command == "run" else orchestrator.retry_run(args.run_id))
        payload = {"run_id": result.run_id, "status": result.status, "message": result.message}
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
