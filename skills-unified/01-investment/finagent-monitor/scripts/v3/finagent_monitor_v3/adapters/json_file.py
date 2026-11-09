from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .base import FetchBatch


@dataclass(slots=True)
class JsonFileAdapter:
    path: Path
    name: str = "json-file"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        if not self.path.exists():
            raise FileNotFoundError(f"json input not found: {self.path}")

        with self.path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict) and isinstance(data.get("posts"), list):
            posts = data["posts"]
        elif isinstance(data, list):
            posts = data
        else:
            posts = []

        if cursor:
            posts = [p for p in posts if str(p.get("id", "")) > str(cursor)]

        if limit > 0:
            posts = posts[:limit]

        max_id = None
        if posts:
            max_id = str(posts[0].get("id", ""))

        return FetchBatch(source=self.name, posts=posts, next_cursor=max_id)
