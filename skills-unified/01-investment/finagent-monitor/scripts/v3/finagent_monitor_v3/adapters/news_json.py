from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
from typing import Any

from .base import FetchBatch


TEXT_FIELDS = (
    "text",
    "content",
    "body",
    "summary",
    "description",
    "caption",
    "headline",
    "title",
)

URL_FIELDS = (
    "url",
    "link",
    "canonical_url",
    "story_url",
    "source_url",
    "article_url",
)

PUBLISHED_FIELDS = (
    "published_at",
    "publishedAt",
    "publish_date",
    "published",
    "created_at",
    "timestamp",
    "date",
)

ID_FIELDS = (
    "id",
    "uuid",
    "article_id",
    "post_id",
    "doc_id",
)


def _first_str(entry: dict[str, Any], *candidates: str) -> str | None:
    for key in candidates:
        value = entry.get(key)
        if value:
            return str(value)
    return None


def _ensure_str(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if value is None:
        return ""
    return str(value).strip()


def _make_fallback_id(entry: dict[str, Any], text: str, published: str | None, url: str | None) -> str:
    components = [url or "", published or "", entry.get("title") or "", text or ""]
    base = "|".join(filter(None, (str(c) for c in components)))
    if base:
        return base
    return sha1(json.dumps(entry, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


@dataclass(slots=True)
class NewsJsonAdapter:
    path: Path
    name: str = "news-json"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        if not self.path.exists():
            raise FileNotFoundError(f"news json input not found: {self.path}")

        with self.path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        raw_entries = self._extract_entries(data)
        posts: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        for entry in raw_entries:
            if not isinstance(entry, dict):
                continue
            post = self._map_entry(entry)
            post_id = str(post.get("id", ""))
            if not post_id:
                continue
            if post_id in seen_ids:
                continue
            seen_ids.add(post_id)
            posts.append(post)

        if cursor:
            posts = [p for p in posts if str(p.get("id", "")) > str(cursor)]

        posts.sort(key=lambda p: p.get("createdAt") or "", reverse=True)

        if limit > 0:
            posts = posts[:limit]

        next_cursor = None
        if posts:
            next_cursor = str(posts[0].get("id", "")) or None

        return FetchBatch(source=self.name, posts=posts, next_cursor=next_cursor)

    def _extract_entries(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return payload

        if isinstance(payload, dict):
            for key in ("articles", "posts", "items", "data", "results"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
            for value in payload.values():
                if isinstance(value, list):
                    return value
        return []

    def _map_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        text = self._extract_text(entry)
        url = _first_str(entry, *URL_FIELDS)
        published = _first_str(entry, *PUBLISHED_FIELDS)
        post_id = self._extract_id(entry, text, published, url)
        author = self._build_author(entry)
        entities = self._build_entities(entry, url)

        mapped = {
            "id": post_id,
            "text": text or _first_str(entry, "title", "headline") or "",
            "createdAt": published or "",
            "author": author,
            "entities": entities,
            "url": url,
            "title": _first_str(entry, "title", "headline"),
            "source": _first_str(entry, "source", "publisher", "media"),
        }
        return mapped

    def _extract_text(self, entry: dict[str, Any]) -> str:
        for field in TEXT_FIELDS:
            value = entry.get(field)
            if value:
                return _ensure_str(value)
        return ""

    def _extract_id(self, entry: dict[str, Any], text: str, published: str | None, url: str | None) -> str:
        for field in ID_FIELDS:
            value = entry.get(field)
            if value:
                return str(value)
        return _make_fallback_id(entry, text, published, url)

    def _build_author(self, entry: dict[str, Any]) -> dict[str, Any]:
        raw = entry.get("author")
        if isinstance(raw, dict):
            return {
                "id": _ensure_str(raw.get("id")) or None,
                "username": _ensure_str(raw.get("username")) or None,
                "name": _ensure_str(raw.get("name")) or None,
            }

        name = _ensure_str(raw) or _first_str(entry, "source", "publisher", "media")
        return {"name": name} if name else {}

    def _build_entities(self, entry: dict[str, Any], url: str | None) -> dict[str, list[dict[str, str]]]:
        urls: list[dict[str, str]] = []
        seen: set[str] = set()

        def add(candidate: str | None) -> None:
            if not candidate:
                return
            clean = _ensure_str(candidate)
            if not clean or clean in seen:
                return
            seen.add(clean)
            urls.append({"url": clean, "expanded_url": clean})

        for field in URL_FIELDS:
            add(entry.get(field))
        add(url)

        return {"urls": urls}
