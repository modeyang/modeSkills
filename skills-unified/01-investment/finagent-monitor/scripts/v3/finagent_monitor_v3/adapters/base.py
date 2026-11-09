from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(slots=True)
class FetchBatch:
    source: str
    posts: list[dict[str, Any]]
    next_cursor: str | None


class SourceAdapter(Protocol):
    name: str

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        """Fetch new posts from a source."""
        ...
