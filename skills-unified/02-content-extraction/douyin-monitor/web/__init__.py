"""Local dashboard web application."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from web.server import create_app

__all__ = ["create_app"]


def __getattr__(name: str) -> Any:
    """Load public application helpers without pre-importing the server module."""
    if name != "create_app":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    from web.server import create_app

    globals()[name] = create_app
    return create_app
