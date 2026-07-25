from __future__ import annotations

import json
from pathlib import Path


def _normalize_skill_path(raw_path: str) -> str:
    path = raw_path.replace("\\", "/")
    if path.startswith("@skills/"):
        path = "skills-unified/" + path[len("@skills/") :]
    return path


def ingest_session_jsonl(path: Path) -> dict[str, object]:
    items: list[dict[str, str]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                continue
            skill_path = _normalize_skill_path(str(record.get("skill_path", "")))
            if not skill_path.endswith("SKILL.md"):
                continue
            items.append(
                {
                    "alias": str(record.get("alias", "")),
                    "skill_path": skill_path,
                }
            )
    return {"items": items, "count": len(items)}


load_session_jsonl = ingest_session_jsonl
parse_session_jsonl = ingest_session_jsonl
session_inventory_from_jsonl = ingest_session_jsonl
