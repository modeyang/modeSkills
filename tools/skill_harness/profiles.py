from __future__ import annotations

from typing import Any


def resolve_profile(core: dict[str, Any], override: dict[str, Any], budgets: dict[str, Any]) -> dict[str, Any]:
    resolved = dict(core)
    resolved.update(override)
    resolved.update(budgets)
    return resolved


select_profile = resolve_profile
merge_profile = resolve_profile
build_profile = resolve_profile
