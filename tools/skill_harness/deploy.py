from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any


def plan_deployment(source: Path, target: Path, managed_root: Path) -> dict[str, Any]:
    source_root = Path(source)
    target_root = Path(target)
    state_root = Path(managed_root)
    copies: list[dict[str, str]] = []
    for file_path in sorted(item for item in source_root.rglob("*") if item.is_file()):
        relative_path = file_path.relative_to(source_root)
        target_path = target_root / relative_path
        if target_path.exists():
            raise ValueError(f"Refusing to overwrite unmanaged target path: {target_path}")
        copies.append({"source": str(file_path), "target": str(target_path), "relative_path": str(relative_path)})
    return {
        "managed": True,
        "source_root": str(source_root),
        "target_root": str(target_root),
        "managed_root": str(state_root),
        "copies": copies,
    }


def apply_deployment(plan: dict[str, Any]) -> dict[str, Any]:
    target_root = Path(plan["target_root"])
    managed_root = Path(plan["managed_root"])
    managed_root.mkdir(parents=True, exist_ok=True)
    for item in plan["copies"]:
        target_path = Path(item["target"])
        target_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item["source"], target_path)
    manifest_path = managed_root / "manifest.json"
    manifest_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"applied": True, "manifest_path": str(manifest_path), **plan}


def rollback_deployment(plan: dict[str, Any]) -> dict[str, Any]:
    for item in reversed(plan["copies"]):
        target_path = Path(item["target"])
        if target_path.exists():
            target_path.unlink()
    manifest_path = Path(plan["managed_root"]) / "manifest.json"
    if manifest_path.exists():
        manifest_path.unlink()
    return {"rolled_back": True, **plan}


build_deployment_plan = plan_deployment
plan_managed_deployment = plan_deployment
apply_plan = apply_deployment
execute_deployment_plan = apply_deployment
rollback_plan = rollback_deployment
undo_deployment = rollback_deployment
