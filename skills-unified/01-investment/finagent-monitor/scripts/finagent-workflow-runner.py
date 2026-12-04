#!/usr/bin/env python3
"""Run FinAgent business steps using the installed INVESTRAG harness ledger/state machine."""
from __future__ import annotations

import argparse
import importlib.util
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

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
    from harness.bridges.workflow_steps import WorkflowStepBridge  # type: ignore[import-not-found]
    from harness.ledger import HarnessLedger  # type: ignore[import-not-found]
    from harness.models import RunRequest, StepResult  # type: ignore[import-not-found]
    from harness.orchestrator import HarnessOrchestrator  # type: ignore[import-not-found]
    from harness.skills.observer import SkillObserver  # type: ignore[import-not-found]

    spec = importlib.util.spec_from_file_location("finagent_business", Path(__file__).with_name("investrag_workflow_bridge.py"))
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load investrag_workflow_bridge.py")
    business = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(business)
    business_module = cast(Any, business)
    business_module.KB_ROOT = root

    class FinAgentBridge(WorkflowStepBridge):
        def execute(self, step_name, context):
            run_dir = self._run_dir(context)
            business_module.RUN_DIR = run_dir
            business_module.SOURCE_URI = Path(context["source_uri"]).resolve()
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
        result = (orchestrator.run(RunRequest(source_type="extracted", source_uri=str(args.source_uri.resolve()), rating=args.rating, kb_root=str(root)))
                  if args.command == "run" else orchestrator.retry_run(args.run_id, kb_root=str(root)))
        payload = {"run_id": result.run_id, "status": result.status, "message": result.message}
        if result.status == "succeeded":
            sync_completed_run(ledger.list_steps(result.run_id), root)
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def sync_completed_run(steps: list[dict], kb_root: Path, *, subprocess_run=subprocess.run,
                       logger: logging.Logger | None = None) -> None:
    """log 步骤成功后，同步 workflow JSON 记录的入库产物。"""
    by_name = {str(step.get("step_name")): step for step in steps}
    if by_name.get("log", {}).get("status") != "success":
        return
    products: set[str] = set()
    log = logger or logging.getLogger(__name__)
    for name in ("log", "ingest", "extract"):
        step = by_name.get(name, {})
        if step.get("status") != "success" or not step.get("output_ref"):
            continue
        try:
            record = json.loads(Path(str(step["output_ref"])).read_text(encoding="utf-8"))
            for item in record.get("artifacts", []):
                path = Path(str(item)).resolve()
                if path.is_file() and path.is_relative_to(kb_root.resolve()):
                    products.add(str(path))
        except (OSError, ValueError, TypeError, AttributeError):
            log.exception("FinAgent GitHub sync: cannot read %s workflow artifact manifest", name)
    present = {str(Path(p).relative_to(kb_root.resolve())) for p in products}
    required = ("log.md", "01_sources/raw/finagent/", "01_sources/extracted/finagent/",
                "01_sources/source_index/finagent/")
    if not any(p == required[0] for p in present) or any(
            not any(p.startswith(prefix) for p in present) for prefix in required[1:]):
        log.error("FinAgent GitHub sync skipped: required log/raw/extracted/index artifacts are incomplete")
        return
    manifest = sorted(products)
    command = [str(kb_root / "scripts" / "sync_github.sh"), "finagent: 入库完成", *manifest]
    try:
        result = subprocess_run(command, cwd=str(kb_root), capture_output=True, text=True, check=False)
        if result.returncode:
            raise RuntimeError(f"sync_github.sh exit {result.returncode}: {result.stderr or result.stdout}")
        log.info("FinAgent GitHub sync: %s", result.stdout.strip())
    except Exception as exc:
        log.exception("FinAgent GitHub sync failed; source intake remains successful")
        try:
            retry_file = kb_root / "outputs" / "finagent_sync_retry.jsonl"
            retry_file.parent.mkdir(parents=True, exist_ok=True)
            record = {"status": "retry_required", "message": command[1], "files": manifest,
                      "error": str(exc), "run_id": str(by_name["log"].get("run_id") or "")}
            with retry_file.open("a", encoding="utf-8") as out:
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("FinAgent GitHub sync retry record could not be persisted")


if __name__ == "__main__":
    raise SystemExit(main())
