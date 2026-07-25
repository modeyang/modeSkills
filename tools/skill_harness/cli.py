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
