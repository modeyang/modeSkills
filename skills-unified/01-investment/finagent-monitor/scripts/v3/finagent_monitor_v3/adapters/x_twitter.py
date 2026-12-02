from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any

from ..utils import backend_health
from . import twittercli as tc
from . import x_runtime as xr
from .base import FetchBatch
from .kaze import CollectorError, classify_error, fetch_list


def _capability_order(backend: str, capability: str) -> list[str]:
    """Capability-first backend chain; explicit bird/opencli/kaze stay pinned."""
    mode = (backend or xr.x_backend_mode()).strip().lower()
    if mode in {"auto", "twittercli"}:
        if capability == "timeline":
            return ["opencli"]
        return ["twittercli", "bird", "opencli"]
    return [mode]


def _collect(
    fetchers: dict[str, Callable[[], list[dict[str, Any]]]],
    *,
    capability: str,
    backend: str,
    label: str,
) -> list[dict[str, Any]]:
    """Try each backend in capability order; one dead channel must not end the round."""
    errors: list[str] = []
    for name in _capability_order(backend, capability):
        fetcher = fetchers.get(name)
        if fetcher is None:
            continue
        try:
            posts = fetcher()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}:{exc}")
            backend_health.note_failure(name, exc)
            continue
        if not posts:
            errors.append(f"{name}:empty_result")
            backend_health.note_failure(name, "empty_result")
            continue
        backend_health.note_success(name)
        for post in posts:
            post.setdefault("via", name)
        return posts
    raise RuntimeError(f"{label}: all backends failed ({'; '.join(errors)})")


@dataclass(slots=True)
class XListAdapter:
    """X List timeline — twitter-cli, then bird, then opencli."""

    list_id: str
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    name: str = "x-list"
    post_source: str = "x-list"
    backend: str = "auto"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        backend = (self.backend or xr.x_backend_mode()).lower()
        if backend in {"kaze", "opencli"}:
            try:
                if backend == "kaze":
                    posts = [self._normalize_kaze(row) for row in fetch_list(self.list_id, limit)]
                else:
                    posts = self._fetch_opencli(limit)
                if not posts:
                    raise CollectorError("empty_result: fetched=0")
                for post in posts:
                    post["via"] = backend
                    self._validate_post(post)
                backend_health.note_success(backend)
                return FetchBatch(source=self.name, posts=posts, next_cursor=xr.max_post_id(posts))
            except CollectorError as exc:
                backend_health.note_failure(backend, exc)
                raise
            except Exception as exc:
                backend_health.note_failure(backend, exc)
                raise CollectorError(f"{classify_error(exc)}: {backend} collection failed") from exc

        posts = _collect(
            {
                "twittercli": lambda: self._fetch_twittercli(limit),
                "bird": lambda: self._fetch_bird(limit),
                "opencli": lambda: self._fetch_opencli(limit),
            },
            capability="list",
            backend=backend,
            label=f"x-list {self.list_id}",
        )
        posts = xr.filter_posts_after_cursor(posts, cursor)
        return FetchBatch(source=self.name, posts=posts, next_cursor=xr.max_post_id(posts))

    @staticmethod
    def _normalize_kaze(row: dict[str, object]) -> dict[str, object]:
        post = {**row, **xr.normalize_opencli_post({**row, "media_urls": row.get("media", [])})}
        if isinstance(row.get("author"), dict):
            post["author"] = row["author"]
        return post

    @staticmethod
    def _validate_post(post: dict[str, object]) -> None:
        created = str(post.get("createdAt") or "")
        if not str(post.get("id") or "").isdigit() or not created:
            raise CollectorError("adapter_missing: post lacks id or created_at")
        try:
            datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            try:
                parsedate_to_datetime(created)
            except (TypeError, ValueError, IndexError) as exc:
                raise CollectorError("adapter_missing: invalid post date") from exc

    def _fetch_twittercli(self, limit: int) -> list[dict[str, Any]]:
        return [tc.normalize_post(row) for row in tc.fetch_list(self.list_id, limit)]

    def _fetch_bird(self, limit: int) -> list[dict[str, object]]:
        cmd = [
            xr.resolve_bird_binary(prefer_real=False),
            "list-timeline",
            self.list_id,
            "--json",
            "--count",
            str(limit),
        ]
        xr.append_auth_args(
            cmd,
            cookie_source=self.cookie_source,
            auth_token=self.auth_token,
            ct0=self.ct0,
        )
        return xr.run_subprocess_json(cmd, timeout=90.0, label="bird list-timeline")

    def _fetch_opencli(self, limit: int) -> list[dict[str, object]]:
        return xr.run_opencli_json(
            ["twitter", "list-tweets", self.list_id, "--limit", str(limit), "-f", "json"],
            timeout=90.0,
        )


@dataclass(slots=True)
class XSearchAdapter:
    """Live keyword/topic search — twitter-cli, then bird, then opencli."""

    query: str
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    count: int = 30
    backend: str = "auto"
    name: str = "x-search"
    post_source: str = "x-search"

    def __post_init__(self) -> None:
        slug = re_slug(self.query)
        object.__setattr__(self, "name", f"x-search:{slug}")

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        del limit
        backend = (self.backend or xr.x_backend_mode()).lower()
        posts = _collect(
            {
                "twittercli": self._fetch_twittercli,
                "bird": self._fetch_bird,
                "opencli": self._fetch_opencli,
            },
            capability="search",
            backend=backend,
            label=f"x-search {self.query}",
        )
        posts = xr.filter_posts_after_cursor(posts, cursor)
        return FetchBatch(source=self.name, posts=posts, next_cursor=xr.max_post_id(posts))

    def _fetch_twittercli(self) -> list[dict[str, Any]]:
        return [tc.normalize_post(row) for row in tc.fetch_search(self.query, self.count)]

    def _fetch_bird(self) -> list[dict[str, object]]:
        cmd = [
            xr.resolve_bird_binary(prefer_real=True),
            "search",
            self.query,
            "--json",
            "--count",
            str(self.count),
        ]
        xr.append_auth_args(
            cmd,
            cookie_source=self.cookie_source,
            auth_token=self.auth_token,
            ct0=self.ct0,
        )
        return xr.run_subprocess_json(cmd, timeout=90.0, label="bird search")

    def _fetch_opencli(self) -> list[dict[str, object]]:
        return xr.run_opencli_json(
            [
                "twitter",
                "search",
                self.query,
                "--product",
                "live",
                "--exclude",
                "replies",
                "--limit",
                str(self.count),
                "-f",
                "json",
            ],
            timeout=120.0,
        )


@dataclass(slots=True)
class XAuthorAdapter:
    """Priority author timeline with an overlapping recovery window.

    Unlike the other live feeds, author timelines deliberately do not pass the
    local high-water ID to X as a pagination cursor or filter returned posts by
    that ID.  Every successful run rescans a recent time window, allowing a post
    missed during a transient network failure to be inserted on a later run.
    SQLite cross-channel dedup makes the overlap safe.
    """

    username: str
    count: int = 100
    max_pages: int = 3
    sync_lookback_hours: int = 72
    delay_ms: int = 1000
    cookie_source: str = "chrome"
    auth_token: str | None = None
    ct0: str | None = None
    backend: str = "auto"
    post_source: str = "x-authors"

    @property
    def name(self) -> str:
        return f"x-authors:{self.username.lstrip('@')}"

    @property
    def sync_username(self) -> str:
        return self.username.lstrip("@").strip().lower()

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        # `cursor` is a local high-water ID for observability only.  X pagination
        # tokens are opaque, so passing this ID would skip the exact historical
        # posts that this recovery sync is meant to repair.
        del cursor, limit
        backend = (self.backend or xr.x_backend_mode()).lower()
        user = self.username.lstrip("@")
        posts = _collect(
            {
                "twittercli": lambda: self._fetch_twittercli(user),
                "bird": lambda: self._fetch_bird(user),
                "opencli": lambda: self._fetch_opencli(user),
            },
            capability="authors",
            backend=backend,
            label=f"x-authors {user}",
        )
        posts = xr.filter_posts_within_lookback(posts, self.sync_lookback_hours)
        return FetchBatch(source=self.name, posts=posts, next_cursor=xr.max_post_id(posts))

    def _fetch_twittercli(self, user: str) -> list[dict[str, Any]]:
        rows = tc.fetch_search("", self.count, from_user=user)
        return [tc.normalize_post(row) for row in rows]

    def _fetch_bird(self, user: str) -> list[dict[str, object]]:
        cmd = [
            xr.resolve_bird_binary(prefer_real=True),
            "user-tweets",
            user,
            "--json",
            "--count",
            str(self.count),
            "--max-pages",
            str(self.max_pages),
            "--delay",
            str(self.delay_ms),
        ]
        xr.append_auth_args(
            cmd,
            cookie_source=self.cookie_source,
            auth_token=self.auth_token,
            ct0=self.ct0,
        )
        return xr.run_subprocess_json(cmd, timeout=120.0, label="bird user-tweets")

    def _fetch_opencli(self, user: str) -> list[dict[str, object]]:
        return xr.run_opencli_json(
            [
                "twitter",
                "tweets",
                user,
                "--limit",
                str(self.count),
                "--page-delay",
                str(max(self.delay_ms, 0) / 1000),
                "-f",
                "json",
            ],
            timeout=120.0,
        )


@dataclass(slots=True)
class XTimelineAdapter:
    """Home timeline via opencli (following / for-you)."""

    timeline_type: str = "following"
    count: int = 50
    name: str = "x-timeline"
    post_source: str = "x-timeline"

    def fetch(self, cursor: str | None, limit: int) -> FetchBatch:
        del limit
        t = (self.timeline_type or "following").strip().lower()
        if t in {"off", "none", "0", "false"}:
            return FetchBatch(source=self.name, posts=[], next_cursor=None)
        if t not in {"following", "for-you", "foryou"}:
            t = "following"
        if t == "foryou":
            t = "for-you"

        posts = xr.run_opencli_json(
            [
                "twitter",
                "timeline",
                "--type",
                t,
                "--limit",
                str(self.count),
                "-f",
                "json",
            ],
            timeout=120.0,
        )
        for post in posts:
            post.setdefault("via", "opencli")
        posts = xr.filter_posts_after_cursor(posts, cursor)
        return FetchBatch(source=self.name, posts=posts, next_cursor=xr.max_post_id(posts))


def re_slug(text: str, max_len: int = 40) -> str:
    raw = (text or "").strip().lower()
    cleaned = []
    for ch in raw:
        if ch.isalnum() or ch in {"-", "_"}:
            cleaned.append(ch)
        elif ch.isspace() or ch in {":", "/", ".", ",", "|"}:
            cleaned.append("-")
    slug = "".join(cleaned).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return (slug or "query")[:max_len]


def build_x_adapters(config: Any) -> list[Any]:
    """Build X channel adapters from PipelineConfig-like object."""
    adapters: list[Any] = []
    backend = getattr(config, "x_backend", "auto") or "auto"
    cookie_source = getattr(config, "cookie_source", "chrome")
    auth_token = getattr(config, "auth_token", None)
    ct0 = getattr(config, "ct0", None)

    for source_name in getattr(config, "source_names", ()):
        name = (source_name or "").strip().lower()
        if backend == "kaze" and name in {"x-search", "x_search", "x-authors", "x_authors", "x-author", "x_author", "x-timeline", "x_timeline"}:
            raise ValueError("kaze backend supports the X list source only")
        if name in {"bird", "x-list", "x_list"}:
            adapters.append(
                XListAdapter(
                    list_id=getattr(config, "list_id", ""),
                    cookie_source=cookie_source,
                    auth_token=auth_token,
                    ct0=ct0,
                    backend=backend,
                    name="x-list" if name != "bird" else "bird",
                    post_source="x-list" if name != "bird" else "bird",
                )
            )
        elif name in {"x-search", "x_search"}:
            queries: tuple[str, ...] = tuple(getattr(config, "x_search_queries", ()) or ())
            if not queries:
                print("[WARN] x-search requested but FINAGENT_X_SEARCH_QUERIES empty", file=sys.stderr)
                continue
            for query in queries:
                adapters.append(
                    XSearchAdapter(
                        query=query,
                        cookie_source=cookie_source,
                        auth_token=auth_token,
                        ct0=ct0,
                        count=int(getattr(config, "x_search_limit", 30) or 30),
                        backend=backend,
                    )
                )
        elif name in {"x-authors", "x_authors", "x-author", "x_author"}:
            authors: tuple[str, ...] = tuple(getattr(config, "x_priority_authors", ()) or ())
            # Also support enable_author_sync legacy path via caller
            if not authors:
                print("[WARN] x-authors requested but FINAGENT_X_PRIORITY_AUTHORS empty", file=sys.stderr)
                continue
            for username in authors:
                adapters.append(
                    XAuthorAdapter(
                        username=username,
                        count=int(getattr(config, "x_author_limit", 100) or 100),
                        max_pages=int(getattr(config, "x_author_sync_max_pages", 3) or 3),
                        sync_lookback_hours=int(
                            getattr(config, "x_author_sync_lookback_hours", 72) or 72
                        ),
                        delay_ms=int(getattr(config, "author_sync_delay_ms", 1000) or 1000),
                        cookie_source=cookie_source,
                        auth_token=auth_token,
                        ct0=ct0,
                        backend=backend,
                    )
                )
        elif name in {"x-timeline", "x_timeline"}:
            timeline = str(getattr(config, "x_timeline", "following") or "following")
            adapters.append(
                XTimelineAdapter(
                    timeline_type=timeline,
                    count=int(getattr(config, "x_timeline_limit", 50) or 50),
                )
            )
    return adapters
