#!/usr/bin/env python3
"""
Monitor state handling.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def default_state_dir() -> Path:
    """Return the default monitor state directory."""
    return Path(__file__).resolve().parents[1] / "user-data" / "monitor"


def state_file_for(fakeid: str, state_dir: str | Path | None = None) -> Path:
    """Return the state file path for a given fakeid."""
    base_dir = Path(state_dir) if state_dir else default_state_dir()
    return base_dir / f"{fakeid}.json"


def load_state(fakeid: str, state_dir: str | Path | None = None) -> dict[str, Any]:
    """Load monitor state, returning an empty record if it does not exist."""
    path = state_file_for(fakeid, state_dir)
    if not path.exists():
        return {}

    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}


def save_state(
    fakeid: str,
    payload: dict[str, Any],
    state_dir: str | Path | None = None,
) -> Path:
    """Persist monitor state to disk."""
    path = state_file_for(fakeid, state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return path
