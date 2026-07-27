from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from .core import (
    HarnessError,
    build_context,
    build_deploy_plan,
    build_optimization_plan,
    build_report,
    deploy_apply,
    deploy_rollback,
    evaluate_skills,
    external_scan,
    governance_apply,
    governance_plan,
    approve_governance_change_plan,
    create_governance_change_plan,
    execute_governance_change_plan,
    generate_test_plan,
    import_assessment_result,
    list_governance_change_plans,
    list_skill_views,
    list_test_plans,
    record_skill_event,
    skill_capability_profile,
    emit_json,
    ingest_observations,
    lock_check,
    lock_update,
    resolve_profile,
    run_audit,
    scan_inventory,
    scan_source_roots,
    validate_registry,
    optimize_apply,
    read_json,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skill-harness", description="Deterministic ModeSkills harness CLI")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    parser.add_argument("--state-dir", default=None, help="State directory (defaults to .skill-harness)")
    parser.add_argument("--control-plane", "--control-plane-dir", dest="control_plane_dir", default=None, help="Control-plane directory")

    command = parser.add_subparsers(dest="command_group", required=True)

    inventory = command.add_parser("inventory", help="Inventory commands")
    inventory_sub = inventory.add_subparsers(dest="inventory_command", required=True)
    inventory_scan = inventory_sub.add_parser("scan", help="Scan available skills")
    inventory_scan.add_argument("--source", action="append", dest="sources", default=[], help="Additional Skill root to audit without registering")

    registry = command.add_parser("registry", help="Registry commands")
    registry_sub = registry.add_subparsers(dest="registry_command", required=True)
    registry_sub.add_parser("validate", help="Validate registry control-plane data")

    lock = command.add_parser("lock", help="Lock commands")
    lock_sub = lock.add_subparsers(dest="lock_command", required=True)
    lock_update_parser = lock_sub.add_parser("update", help="Generate or update lock state")
    lock_update_parser.add_argument("--profile", action="append", dest="profiles", default=[], help="Profile to lock")
    lock_update_parser.add_argument("--write", action="store_true", help="Persist the lock file")
    lock_update_parser.add_argument("--lock-path", default=None, help="Lock file path")
    lock_check_parser = lock_sub.add_parser("check", help="Check lock drift")
    lock_check_parser.add_argument("--profile", action="append", dest="profiles", default=[], help="Profile to compare")
    lock_check_parser.add_argument("--lock-path", default=None, help="Lock file path")

    profile = command.add_parser("profile", help="Profile commands")
    profile_sub = profile.add_subparsers(dest="profile_command", required=True)
    profile_resolve = profile_sub.add_parser("resolve", help="Resolve a profile")
    profile_resolve.add_argument("profile_name", help="Profile name")

    deploy = command.add_parser("deploy", help="Deployment commands")
    deploy_sub = deploy.add_subparsers(dest="deploy_command", required=True)
    deploy_plan = deploy_sub.add_parser("plan", help="Build deployment plan")
    deploy_plan.add_argument("--profile", default=None, help="Profile name")
    deploy_plan.add_argument("--target", default=None, help="Target name")
    deploy_apply_parser = deploy_sub.add_parser("apply", help="Apply deployment plan")
    deploy_apply_parser.add_argument("--profile", default=None, help="Profile name")
    deploy_apply_parser.add_argument("--target", default=None, help="Target name")
    deploy_apply_parser.add_argument("--execute", action="store_true", help="Perform filesystem changes")
    deploy_rollback_parser = deploy_sub.add_parser("rollback", help="Rollback deployment")
    deploy_rollback_parser.add_argument("--target", default=None, help="Target name")
    deploy_rollback_parser.add_argument("--run-id", default=None, help="Deployment run id")
    deploy_rollback_parser.add_argument("--execute", action="store_true", help="Perform filesystem changes")

    observe = command.add_parser("observe", help="Observation commands")
    observe_sub = observe.add_subparsers(dest="observe_command", required=True)
    observe_ingest = observe_sub.add_parser("ingest", help="Ingest Codex JSONL read events")
    observe_ingest.add_argument("sources", nargs="+", help="JSONL sources")
    observe_ingest.add_argument("--write", action="store_true", help="Persist observations to SQLite and JSONL")

    external = command.add_parser("external", help="External skill discovery commands")
    external_sub = external.add_subparsers(dest="external_command", required=True)
    external_scan_parser = external_sub.add_parser("scan", help="Discover external skills by reference only")
    external_scan_parser.add_argument("--source", action="append", dest="sources", required=True, help="External Skill root to scan; never copied or enabled")

    evaluate = command.add_parser("evaluate", help="Compliance and runnability evaluation commands")
    evaluate_sub = evaluate.add_subparsers(dest="evaluate_command", required=True)
    evaluate_run = evaluate_sub.add_parser("run", help="Run static governance evaluation")
    evaluate_run.add_argument("--profile", default=None, help="Optional profile to validate")

    governance = command.add_parser("governance", help="Reviewable lifecycle governance plans")
    governance_sub = governance.add_subparsers(dest="governance_command", required=True)
    governance_plan_parser = governance_sub.add_parser("plan", help="Generate a hash-bound governance plan")
    governance_plan_parser.add_argument("--action", required=True, choices=["status", "external-register", "deploy", "rollback"])
    governance_plan_parser.add_argument("--skill", dest="skill_id", default=None, help="Managed skill id for status actions")
    governance_plan_parser.add_argument("--status", default=None, choices=["active", "deprecated", "disabled"])
    governance_plan_parser.add_argument("--candidate", default=None, help="Path to an external candidate JSON object from external scan")
    governance_plan_parser.add_argument("--target", default=None, help="Deployment target for deploy/rollback previews")
    governance_plan_parser.add_argument("--profile", default=None, help="Profile for deploy previews")
    governance_plan_parser.add_argument("--output", default=None, help="Persist the generated plan JSON to this path")
    governance_apply_parser = governance_sub.add_parser("apply", help="Apply a reviewed control-plane governance plan")
    governance_apply_parser.add_argument("--plan", required=True, help="Generated governance.plan JSON artifact")
    governance_apply_parser.add_argument("--execute", action="store_true", help="Persist a status or external-registry plan")
    governance_create_parser = governance_sub.add_parser("create-plan", help="Create a persisted plan-first CRUD or distribution change")
    governance_create_parser.add_argument("--action", required=True, choices=["create", "update", "soft-delete", "restore", "distribute", "rollback"])
    governance_create_parser.add_argument("--payload", required=True, help="Path to the action JSON payload")
    governance_approve_parser = governance_sub.add_parser("approve", help="Approve a persisted governance plan")
    governance_approve_parser.add_argument("plan_id")
    governance_execute_parser = governance_sub.add_parser("execute", help="Execute an approved governance plan")
    governance_execute_parser.add_argument("plan_id")
    governance_execute_parser.add_argument("--approval-token", required=True)
    governance_sub.add_parser("list", help="List persisted governance plans")

    assets = command.add_parser("asset", help="Governed skill asset commands")
    assets_sub = assets.add_subparsers(dest="asset_command", required=True)
    asset_list = assets_sub.add_parser("list", help="List managed and external skill views")
    asset_list.add_argument("--status", default=None)
    asset_list.add_argument("--source", default=None)
    asset_list.add_argument("--category", default=None)
    asset_list.add_argument("--query", default=None)
    asset_list.add_argument("--include-deleted", action="store_true")
    asset_profile = assets_sub.add_parser("capability", help="Show the six-dimension capability profile")
    asset_profile.add_argument("skill_id")

    telemetry = command.add_parser("telemetry", help="Explicit skill invocation telemetry")
    telemetry_sub = telemetry.add_subparsers(dest="telemetry_command", required=True)
    telemetry_record = telemetry_sub.add_parser("record", help="Record selected/started/succeeded/failed/inferred_read")
    telemetry_record.add_argument("--event", required=True, help="Path to the telemetry event JSON object")

    test_plan = command.add_parser("test-plan", help="Generate and inspect skill test specifications")
    test_plan_sub = test_plan.add_subparsers(dest="test_plan_command", required=True)
    test_plan_generate = test_plan_sub.add_parser("generate", help="Generate a three-layer test plan")
    test_plan_generate.add_argument("skill_id")
    test_plan_list = test_plan_sub.add_parser("list", help="List generated test plans")
    test_plan_list.add_argument("--skill", default=None)
    assessment = command.add_parser("assessment", help="Import externally executed test results")
    assessment_sub = assessment.add_subparsers(dest="assessment_command", required=True)
    assessment_import = assessment_sub.add_parser("import", help="Import an assessment result JSON object")
    assessment_import.add_argument("--result", required=True)

    workbench = command.add_parser("workbench", help="Local read-only Skill Governance Workbench")
    workbench_sub = workbench.add_subparsers(dest="workbench_command", required=True)
    workbench_serve = workbench_sub.add_parser("serve", help="Serve the local workbench on loopback")
    workbench_serve.add_argument("--host", default="127.0.0.1", help="Loopback host only (default: 127.0.0.1)")
    workbench_serve.add_argument("--port", type=int, default=8787, help="Local port (default: 8787)")

    audit = command.add_parser("audit", help="Run harness audit")
    audit.add_argument("--profile", default=None, help="Profile name")

    optimize = command.add_parser("optimize", help="Optimization commands")
    optimize_sub = optimize.add_subparsers(dest="optimize_command", required=True)
    optimize_plan = optimize_sub.add_parser("plan", help="Plan profile optimization")
    optimize_plan.add_argument("profile_name", help="Profile name")
    optimize_plan.add_argument("--output", default=None, help="Write the generated plan JSON to this file")
    optimize_apply_parser = optimize_sub.add_parser("apply", help="Apply profile optimization overlay")
    optimize_apply_parser.add_argument("profile_name", help="Profile name")
    optimize_apply_parser.add_argument("--plan", required=True, help="Generated optimize.plan JSON artifact")
    optimize_apply_parser.add_argument("--baseline-hash", required=True, help="Baseline hash recorded by the plan")
    optimize_apply_parser.add_argument("--execute", action="store_true", help="Persist overlay")

    report = command.add_parser("report", help="Summarize harness state")
    report.add_argument("--profile", default=None, help="Profile name")
    return parser


def _context_from_args(args: argparse.Namespace):
    return build_context(
        args.repo_root,
        state_dir=args.state_dir,
        control_plane_dir=args.control_plane_dir,
    )


def _lock_path(value: str | None) -> Path | None:
    if not value:
        return None
    return Path(value).expanduser().resolve()


def _dispatch(args: argparse.Namespace) -> dict[str, Any]:
    context = _context_from_args(args)
    if args.command_group == "inventory" and args.inventory_command == "scan":
        if args.sources:
            return scan_source_roots(context, args.sources)
        return scan_inventory(context)
    if args.command_group == "registry" and args.registry_command == "validate":
        return validate_registry(context)
    if args.command_group == "lock" and args.lock_command == "update":
        return lock_update(
            context,
            profile_names=args.profiles or None,
            write=args.write,
            lock_path=_lock_path(args.lock_path),
        )
    if args.command_group == "lock" and args.lock_command == "check":
        return lock_check(
            context,
            profile_names=args.profiles or None,
            lock_path=_lock_path(args.lock_path),
        )
    if args.command_group == "profile" and args.profile_command == "resolve":
        return resolve_profile(context, args.profile_name)
    if args.command_group == "deploy" and args.deploy_command == "plan":
        return build_deploy_plan(context, profile_name=args.profile, target_name=args.target)
    if args.command_group == "deploy" and args.deploy_command == "apply":
        return deploy_apply(context, profile_name=args.profile, target_name=args.target, execute=args.execute)
    if args.command_group == "deploy" and args.deploy_command == "rollback":
        return deploy_rollback(context, run_id=args.run_id, target_name=args.target, execute=args.execute)
    if args.command_group == "observe" and args.observe_command == "ingest":
        return ingest_observations(context, sources=[Path(item).expanduser().resolve() for item in args.sources], write=args.write)
    if args.command_group == "external" and args.external_command == "scan":
        return external_scan(context, args.sources)
    if args.command_group == "evaluate" and args.evaluate_command == "run":
        return evaluate_skills(context, profile_name=args.profile)
    if args.command_group == "governance" and args.governance_command == "plan":
        candidate = read_json(Path(args.candidate).expanduser().resolve()) if args.candidate else None
        payload = governance_plan(
            context,
            action=args.action,
            skill_id=args.skill_id,
            status=args.status,
            external_candidate=candidate,
            target_name=args.target,
            profile_name=args.profile,
        )
        if args.output:
            from .core import write_json
            write_json(Path(args.output).expanduser().resolve(), payload)
            payload["output_path"] = str(Path(args.output).expanduser().resolve())
        return payload
    if args.command_group == "governance" and args.governance_command == "apply":
        return governance_apply(context, plan_path=Path(args.plan).expanduser().resolve(), execute=args.execute)
    if args.command_group == "governance" and args.governance_command == "create-plan":
        return create_governance_change_plan(context, action=args.action, payload=read_json(Path(args.payload).expanduser().resolve()))
    if args.command_group == "governance" and args.governance_command == "approve":
        return approve_governance_change_plan(context, args.plan_id)
    if args.command_group == "governance" and args.governance_command == "execute":
        return execute_governance_change_plan(context, args.plan_id, approval_token=args.approval_token)
    if args.command_group == "governance" and args.governance_command == "list":
        return list_governance_change_plans(context)
    if args.command_group == "asset" and args.asset_command == "list":
        return list_skill_views(context, status=args.status, source=args.source, category=args.category, query=args.query, include_deleted=args.include_deleted)
    if args.command_group == "asset" and args.asset_command == "capability":
        return skill_capability_profile(context, args.skill_id)
    if args.command_group == "telemetry" and args.telemetry_command == "record":
        return record_skill_event(context, read_json(Path(args.event).expanduser().resolve()))
    if args.command_group == "test-plan" and args.test_plan_command == "generate":
        return generate_test_plan(context, skill_id=args.skill_id)
    if args.command_group == "test-plan" and args.test_plan_command == "list":
        return list_test_plans(context, skill_id=args.skill)
    if args.command_group == "assessment" and args.assessment_command == "import":
        return import_assessment_result(context, read_json(Path(args.result).expanduser().resolve()))
    if args.command_group == "workbench" and args.workbench_command == "serve":
        if args.host not in {"127.0.0.1", "::1", "localhost"}:
            raise HarnessError("unsafe_workbench_host", "Workbench may only bind loopback hosts in Phase 1")
        from .workbench import serve_workbench
        serve_workbench(context, host=args.host, port=args.port)
        return {"ok": True, "command": "workbench.serve", "host": args.host, "port": args.port}
    if args.command_group == "audit":
        return run_audit(context, profile_name=args.profile)
    if args.command_group == "optimize" and args.optimize_command == "plan":
        payload = build_optimization_plan(context, args.profile_name)
        if args.output:
            from .core import write_json
            write_json(Path(args.output).expanduser().resolve(), payload)
            payload["output_path"] = str(Path(args.output).expanduser().resolve())
        return payload
    if args.command_group == "optimize" and args.optimize_command == "apply":
        return optimize_apply(
            context,
            profile_name=args.profile_name,
            plan_path=Path(args.plan).expanduser().resolve(),
            baseline_hash=args.baseline_hash,
            execute=args.execute,
        )
    if args.command_group == "report":
        return build_report(context, profile_name=args.profile)
    raise HarnessError("unsupported_command", "Unsupported command dispatch", details={"args": vars(args)})


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        payload = _dispatch(args)
        emit_json(payload)
        return 0 if payload.get("ok", True) else 1
    except HarnessError as exc:
        emit_json(exc.to_payload())
        return exc.exit_code
