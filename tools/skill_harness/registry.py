from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def validate_registry(path: Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Registry fixture must be a JSON array")
    alias_owner: dict[str, str] = {}
    items: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Registry entries must be objects")
        aliases = [str(alias) for alias in entry.get("aliases", [])]
        for alias in aliases:
            if alias in alias_owner and alias_owner[alias] != entry.get("name"):
                raise ValueError(f"Duplicate alias detected: {alias}")
            alias_owner[alias] = str(entry.get("name"))
        normalized = dict(entry)
        normalized["aliases"] = aliases
        items.append(normalized)
    return {"items": items, "count": len(items)}


load_registry = validate_registry
read_registry = validate_registry
parse_registry = validate_registry
