"""CLI entrypoint for INVESTRAG harness."""

from __future__ import annotations

import argparse
import json
from typing import Any

from .auditors.artifacts import audit_artifacts
from .auditors.links import audit_links
from .bridges.workflow_steps import WorkflowStepBridge
from .ledger import HarnessLedger
from .models import DEFAULT_DB_PATH, KNOWLEDGE_BASE_ROOT, RunRequest
from .orchestrator import HarnessOrchestrator
from .reports import daily_report, failed_report, save_daily_report, save_failed_report
from .skills.observer import SkillObserver


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="investrag-harness")
    parser.add_argument("--db-path", default=DEFAULT_DB_PATH)

    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("--source-type", default="manual")
    run_parser.add_argument("--source-uri", required=True)
    run_parser.add_argument("--rating", default="unknown")
    run_parser.add_argument("--kb-root", default=None,
                            help="knowledge base root; required for non-manual runs (isolation guard)")
    run_parser.add_argument("--fail-step")
    run_parser.add_argument("--fail-error", default="")

    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("--run-id", required=True)

    retry_parser = subparsers.add_parser("retry")
    retry_parser.add_argument("--run-id", required=True)
    retry_parser.add_argument("--kb-root", default=None,
                              help="knowledge base root; required to retry non-manual runs")

    review_parser = subparsers.add_parser("review")
    review_subparsers = review_parser.add_subparsers(dest="review_command", required=True)
    review_subparsers.add_parser("list")

    report_parser = subparsers.add_parser("report")
    report_subparsers = report_parser.add_subparsers(dest="report_command", required=True)
    report_daily = report_subparsers.add_parser("daily")
    report_daily.add_argument("--date")
    report_subparsers.add_parser("failed")

    audit_parser = subparsers.add_parser("audit")
    audit_subparsers = audit_parser.add_subparsers(dest="audit_command", required=True)
    audit_art = audit_subparsers.add_parser("artifacts")
    audit_art.add_argument("--run-id")
    audit_links_parser = audit_subparsers.add_parser("links")
    audit_links_parser.add_argument("--kb-root", default=KNOWLEDGE_BASE_ROOT)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    ledger = HarnessLedger(args.db_path)
    observer = SkillObserver(ledger)
    bridge = WorkflowStepBridge(observer)
    orchestrator = HarnessOrchestrator(ledger=ledger, bridge=bridge)

    if args.command == "run":
        result = orchestrator.run(
            RunRequest(source_type=args.source_type, source_uri=args.source_uri, rating=args.rating,
                       kb_root=args.kb_root),
            fail_step=args.fail_step,
            fail_error=args.fail_error,
        )
        print(json.dumps({"run_id": result.run_id, "status": result.status, "message": result.message}, ensure_ascii=True))
        return 0

    if args.command == "status":
        run = ledger.get_run(args.run_id)
        if not run:
            print(json.dumps({"error": "run_not_found", "run_id": args.run_id}, ensure_ascii=True))
            return 1
        payload = {
            "run": run,
            "steps": ledger.list_steps(args.run_id),
            "events": ledger.list_events(args.run_id),
            "skill_invocations": ledger.list_skill_invocations(args.run_id),
        }
        print(json.dumps(payload, ensure_ascii=True))
        return 0

    if args.command == "retry":
        try:
            result = orchestrator.retry_run(args.run_id, kb_root=args.kb_root)
        except ValueError as exc:
            print(json.dumps({"error": "retry_refused", "message": str(exc)}, ensure_ascii=True))
            return 1
        print(json.dumps({"run_id": result.run_id, "status": result.status, "message": result.message}, ensure_ascii=True))
        return 0

    if args.command == "review" and args.review_command == "list":
        reviews = ledger.list_reviews(status="open")
        print(json.dumps({"reviews": reviews, "count": len(reviews)}, ensure_ascii=True))
        return 0

    if args.command == "report" and args.report_command == "daily":
        payload: dict[str, Any] = dict(daily_report(ledger, args.date))
        payload["report_files"] = save_daily_report(ledger, payload)
        print(json.dumps(payload, ensure_ascii=True))
        return 0

    if args.command == "report" and args.report_command == "failed":
        payload = dict(failed_report(ledger))
        payload["report_files"] = save_failed_report(ledger, payload)
        print(json.dumps(payload, ensure_ascii=True))
        return 0

    if args.command == "audit" and args.audit_command == "artifacts":
        print(json.dumps(audit_artifacts(ledger, run_id=args.run_id), ensure_ascii=True))
        return 0

    if args.command == "audit" and args.audit_command == "links":
        print(json.dumps(audit_links(args.kb_root), ensure_ascii=True))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
