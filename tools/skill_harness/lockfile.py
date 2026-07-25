from __future__ import annotations

import hashlib
import json
from pathlib import Path


def build_lock(path: Path) -> dict[str, object]:
    root = Path(path)
    entries: list[dict[str, str]] = []
    for file_path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative_path = str(file_path.relative_to(root))
        sha256 = hashlib.sha256(file_path.read_bytes()).hexdigest()
        entries.append({"path": relative_path, "sha256": sha256})
    lock_hash = hashlib.sha256(
        json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {"entries": entries, "lock_hash": lock_hash}


generate_lock = build_lock
create_lock = build_lock
lock_inventory = build_lock
