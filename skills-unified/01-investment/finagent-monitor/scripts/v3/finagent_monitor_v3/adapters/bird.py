"""Backward-compatible bird adapters.

New X multi-channel adapters live in `x_twitter.py`. This module keeps the
legacy BirdAdapter / BirdUserTweetsAdapter surface and re-exports runtime helpers
used by existing unit tests.
"""

from __future__ import annotations

from dataclasses import dataclass

from .base import FetchBatch
from . import x_runtime as xr
from .x_twitter import XAuthorAdapter, XListAdapter

# Re-exports for tests / external imports
_parse_bird_json_posts = xr.parse_bird_json_posts
_resolve_cookie_sources = xr.resolve_cookie_sources
_resolve_tokens = xr.resolve_tokens
_extract_jsonish_string = xr.extract_jsonish_string
_resolve_bird_binary = xr.resolve_bird_binary
_normalize_opencli_post = xr.normalize_opencli_post


def _run_opencli_list(list_id: str, limit: int) -> list[dict[str, object]]:
    return xr.run_opencli_json(
        ["twitter", "list-tweets", list_id, "--limit", str(limit), "-f", "json"],
        timeout=60.0,
    )


@dataclass(slots=True)
class BirdAdapter:
    list_id: str
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    name: str = "bird"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        inner = XListAdapter(
            list_id=self.list_id,
            cookie_source=self.cookie_source,
            auth_token=self.auth_token,
            ct0=self.ct0,
            name=self.name,
            post_source=self.name,
            backend=xr.x_backend_mode(),
        )
        batch = inner.fetch(cursor=cursor, limit=limit)
        return FetchBatch(source=self.name, posts=batch.posts, next_cursor=batch.next_cursor)


@dataclass(slots=True)
class BirdUserTweetsAdapter:
    username: str
    count: int = 50
    max_pages: int = 1
    sync_lookback_hours: int = 72
    delay_ms: int = 1000
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    post_source: str = "bird"

    @property
    def name(self) -> str:
        return f"bird:user:{self.username}"

    @property
    def sync_username(self) -> str:
        return self.username.lstrip("@").strip().lower()

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        del limit
        inner = XAuthorAdapter(
            username=self.username,
            count=self.count,
            max_pages=self.max_pages,
            sync_lookback_hours=self.sync_lookback_hours,
            delay_ms=self.delay_ms,
            cookie_source=self.cookie_source,
            auth_token=self.auth_token,
            ct0=self.ct0,
            backend=xr.x_backend_mode(),
            post_source=self.post_source,
        )
        batch = inner.fetch(cursor=cursor, limit=self.count)
        # Legacy: FetchBatch.source mirrors post_source ("bird"); cursor key uses adapter.name
        return FetchBatch(source=self.post_source, posts=batch.posts, next_cursor=batch.next_cursor)


def _append_auth_args(
    cmd: list[str],
    *,
    cookie_source: str,
    auth_token: str | None,
    ct0: str | None,
) -> None:
    xr.append_auth_args(cmd, cookie_source=cookie_source, auth_token=auth_token, ct0=ct0)


def _run_bird_json(cmd: list[str]) -> list[dict[str, object]]:
    return xr.run_subprocess_json(cmd, timeout=90.0, label="bird")
