from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _parse_scalar(value: str) -> Any:
    stripped = value.strip()
    if stripped.isdigit():
        return int(stripped)
    if stripped.lower() in {"true", "false"}:
        return stripped.lower() == "true"
    return stripped


def _parse_frontmatter(skill_md_path: Path) -> dict[str, Any]:
    text = skill_md_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return {}
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        return {}
    block = parts[0].splitlines()[1:]
    data: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in block:
        line = raw_line.rstrip()
        if not line:
            continue
        if line.startswith("  - ") and current_key:
            data.setdefault(current_key, []).append(_parse_scalar(line[4:]))
            continue
        if ":" not in line:
            current_key = None
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip()
        if value:
            data[key] = _parse_scalar(value)
            current_key = None
        else:
            data[key] = []
            current_key = key
    return data


def build_inventory(path: Path) -> dict[str, Any]:
    root = Path(path)
    items: list[dict[str, Any]] = []
    for skill_dir in sorted(item for item in root.iterdir() if item.is_dir()):
        skill_md = skill_dir / "SKILL.md"
        if not skill_md.exists():
            continue
        metadata = _parse_frontmatter(skill_md)
        items.append(
            {
                "id": skill_dir.name,
                "name": metadata.get("name", skill_dir.name),
                "aliases": list(metadata.get("aliases", [])),
                "source": metadata.get("source"),
                "owner": metadata.get("owner"),
                "budget_tokens": metadata.get("budget_tokens"),
                "path": str(skill_md.relative_to(root)),
            }
        )
    return {"items": items, "count": len(items)}


scan_inventory = build_inventory
inventory_from_root = build_inventory
parse_inventory = build_inventory
