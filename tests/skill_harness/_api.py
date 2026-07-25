from __future__ import annotations

import importlib
import inspect
from pathlib import Path
from typing import Any


def import_module(module_name: str):
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        raise AssertionError(
            f"Missing core implementation module '{module_name}'. "
            "These tests only cover the public Skill Harness contract."
        ) from exc


def require_attr(module_name: str, *candidates: str):
    module = import_module(module_name)
    for name in candidates:
        value = getattr(module, name, None)
        if callable(value):
            return value
    raise AssertionError(
        f"Module '{module_name}' does not expose any of the expected callables: "
        f"{', '.join(candidates)}"
    )


def _invoke(func, *args, **named_variants):
    last_error: Exception | None = None
    try:
        return func(*args)
    except TypeError as exc:
        last_error = exc

    for kwargs in named_variants.values():
        try:
            return func(**kwargs)
        except TypeError as exc:
            last_error = exc

    raise AssertionError(
        f"Could not call '{func.__module__}.{func.__name__}' with supported test arguments. "
        f"Last error: {last_error}"
    )


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "__dict__"):
        return vars(value)
    raise AssertionError(f"Expected mapping-like result, got {type(value)!r}")


def validate_registry(path: Path):
    func = require_attr(
        "tools.skill_harness.registry",
        "validate_registry",
        "load_registry",
        "read_registry",
        "parse_registry",
    )
    return _invoke(
        func,
        path,
        path_kw={"path": path},
        registry_path_kw={"registry_path": path},
        file_kw={"file_path": path},
    )


def build_lock(path: Path):
    func = require_attr(
        "tools.skill_harness.lockfile",
        "build_lock",
        "generate_lock",
        "create_lock",
        "lock_inventory",
    )
    return _invoke(
        func,
        path,
        root_kw={"root": path},
        path_kw={"path": path},
        inventory_root_kw={"inventory_root": path},
    )


def resolve_profile(core: dict[str, Any], override: dict[str, Any], budgets: dict[str, Any]):
    func = require_attr(
        "tools.skill_harness.profiles",
        "resolve_profile",
        "select_profile",
        "merge_profile",
        "build_profile",
    )
    return _invoke(
        func,
        core,
        override,
        budgets,
        kwargs_a={"core": core, "override": override, "budgets": budgets},
        kwargs_b={"core_profile": core, "profile": override, "budgets": budgets},
        kwargs_c={"base": core, "override": override, "budget_overrides": budgets},
    )


def build_inventory(path: Path):
    func = require_attr(
        "tools.skill_harness.inventory",
        "build_inventory",
        "scan_inventory",
        "parse_inventory",
        "inventory_from_root",
    )
    return _invoke(
        func,
        path,
        root_kw={"root": path},
        path_kw={"path": path},
        inventory_root_kw={"inventory_root": path},
    )


def plan_deployment(source: Path, target: Path, managed_root: Path):
    func = require_attr(
        "tools.skill_harness.deploy",
        "plan_deployment",
        "build_deployment_plan",
        "plan_managed_deployment",
    )
    return _invoke(
        func,
        source,
        target,
        managed_root,
        kwargs_a={"source": source, "target": target, "managed_root": managed_root},
        kwargs_b={"source_root": source, "target_root": target, "managed_root": managed_root},
    )


def apply_deployment(plan: Any):
    func = require_attr(
        "tools.skill_harness.deploy",
        "apply_deployment",
        "apply_plan",
        "execute_deployment_plan",
    )
    return _invoke(func, plan, plan_kw={"plan": plan})


def rollback_deployment(plan: Any):
    func = require_attr(
        "tools.skill_harness.deploy",
        "rollback_deployment",
        "rollback_plan",
        "undo_deployment",
    )
    return _invoke(func, plan, plan_kw={"plan": plan})


def ingest_session_jsonl(path: Path):
    func = require_attr(
        "tools.skill_harness.sessions",
        "ingest_session_jsonl",
        "load_session_jsonl",
        "parse_session_jsonl",
        "session_inventory_from_jsonl",
    )
    return _invoke(
        func,
        path,
        path_kw={"path": path},
        session_path_kw={"session_path": path},
        jsonl_path_kw={"jsonl_path": path},
    )


def result_items(result: Any) -> list[Any]:
    if isinstance(result, list):
        return result
    if isinstance(result, tuple):
        return list(result)
    mapping = _as_mapping(result)
    for key in ("items", "entries", "skills", "records"):
        value = mapping.get(key)
        if isinstance(value, list):
            return value
    raise AssertionError(f"Could not find item list in result keys {sorted(mapping)}")


def item_value(item: Any, key: str) -> Any:
    if isinstance(item, dict):
        return item.get(key)
    return getattr(item, key, None)


def normalize_mapping(value: Any) -> dict[str, Any]:
    return _as_mapping(value)


def callable_signature(module_name: str, *candidates: str) -> inspect.Signature:
    func = require_attr(module_name, *candidates)
    return inspect.signature(func)
