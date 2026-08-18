#!/usr/bin/env python3

"""Safe, injected video URL resolution and streaming for the local dashboard."""

from __future__ import annotations

import html as html_module
import json
import logging
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Literal, Protocol, TypedDict
from urllib.parse import unquote, urlparse

import requests


LOGGER = logging.getLogger(__name__)
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
    "Mobile/15E148 Safari/604.1"
)
_ALLOWED_VIDEO_HOST_SUFFIXES = (
    ".douyin.com",
    ".douyinvod.com",
    ".douyinpic.com",
    ".ixigua.com",
    ".bytecdn.cn",
    ".byteimg.com",
    ".snssdk.com",
)


class ResponseLike(Protocol):
    status_code: int
    text: str
    headers: Mapping[str, str]

    def iter_content(self, chunk_size: int) -> Iterator[bytes]: ...

    def close(self) -> None: ...


class SessionLike(Protocol):
    def get(self, url: str, **kwargs: object) -> ResponseLike: ...

    def close(self) -> None: ...


class PreviewSuccess(TypedDict):
    status: Literal["success"]
    video_id: str
    video_url: str
    stream_url: str
    title: str
    cover: str


class ProxyError(TypedDict):
    status: Literal["error"]
    code: str
    message: str


class StreamSuccess(TypedDict):
    status: Literal["success"]
    status_code: int
    content_type: str
    content_length: str | None
    content_range: str | None
    accept_ranges: str
    chunks: Iterator[bytes]


PreviewResult = PreviewSuccess | ProxyError
StreamResult = StreamSuccess | ProxyError


class VideoMetadata(TypedDict):
    video_id: str
    title: str
    share_url: str
    cover: str


class _CacheEntry(TypedDict):
    url: str
    expires_at: float


def _error(code: str, message: str) -> ProxyError:
    return {"status": "error", "code": code, "message": message}


def _is_allowed_video_url(raw_url: str) -> bool:
    parsed = urlparse(raw_url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not hostname:
        return False
    return any(hostname.endswith(suffix) for suffix in _ALLOWED_VIDEO_HOST_SUFFIXES)


def _is_douyin_resolution_url(raw_url: str) -> bool:
    parsed = urlparse(raw_url)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not hostname:
        return False
    return any(
        hostname == domain or hostname.endswith(f".{domain}")
        for domain in ("douyin.com", "iesdouyin.com")
    )


def _normalize_video_url(raw_url: str) -> str | None:
    candidate = html_module.unescape(raw_url).replace("\\u002F", "/")
    if candidate.startswith("//"):
        candidate = f"https:{candidate}"
    return candidate if _is_allowed_video_url(candidate) else None


def _walk_play_urls(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        play_address = value.get("play_addr")
        if isinstance(play_address, dict):
            uri = play_address.get("uri")
            urls = play_address.get("url_list")
            if (
                isinstance(uri, str)
                and not uri.startswith(("http://", "https://"))
                and isinstance(urls, list)
            ):
                for raw_url in urls:
                    if isinstance(raw_url, str):
                        normalized = _normalize_video_url(raw_url)
                        if normalized:
                            yield normalized

        play_api = value.get("playApi")
        if isinstance(play_api, str):
            normalized = _normalize_video_url(play_api)
            if normalized:
                yield normalized

        for nested in value.values():
            yield from _walk_play_urls(nested)
    elif isinstance(value, list):
        for nested in value:
            yield from _walk_play_urls(nested)


def _decode_script_payload(raw_payload: str) -> object | None:
    cleaned = raw_payload.strip().removesuffix(";").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return None


def extract_play_url(page_html: str) -> str | None:
    """Extract an allowlisted HTTPS video URL from known Douyin page payloads."""
    router_match = re.search(
        r"window\._ROUTER_DATA\s*=\s*(.*?)</script>",
        page_html,
        re.DOTALL,
    )
    if router_match:
        payload = _decode_script_payload(router_match.group(1))
        if payload is not None:
            return next(_walk_play_urls(payload), None)

    render_match = re.search(
        r'<script\s+id=["\']RENDER_DATA["\'][^>]*>(.*?)</script>',
        page_html,
        re.DOTALL,
    )
    if render_match:
        payload = _decode_script_payload(unquote(render_match.group(1)))
        if payload is not None:
            return next(_walk_play_urls(payload), None)
    return None


class VideoProxy:
    """Resolve short-lived playback URLs and proxy streams without leaking auth."""

    def __init__(
        self,
        *,
        db_path: Path,
        cookie_loader: Callable[[], str],
        session_factory: Callable[[], SessionLike] = requests.Session,
        timeout: float = 15,
        cache_ttl: float = 600,
        max_cache_entries: int = 128,
        clock: Callable[[], float] = time.monotonic,
        user_agent: str = DEFAULT_USER_AGENT,
        chunk_size: int = 64 * 1024,
        fallback_resolver: Callable[[str], str | None] | None = None,
    ) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if cache_ttl <= 0:
            raise ValueError("cache_ttl must be positive")
        if max_cache_entries <= 0:
            raise ValueError("max_cache_entries must be positive")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")

        self.db_path = Path(db_path)
        self._cookie_loader = cookie_loader
        self._session_factory = session_factory
        self.timeout = timeout
        self.cache_ttl = cache_ttl
        self.max_cache_entries = max_cache_entries
        self._clock = clock
        self.user_agent = user_agent
        self.chunk_size = chunk_size
        self._fallback_resolver = fallback_resolver
        self._cache: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._cache_lock = threading.Lock()

    @property
    def cache_size(self) -> int:
        with self._cache_lock:
            self._purge_expired_locked(self._clock())
            return len(self._cache)

    def _purge_expired_locked(self, now: float) -> None:
        expired = [
            video_id
            for video_id, entry in self._cache.items()
            if entry["expires_at"] <= now
        ]
        for video_id in expired:
            self._cache.pop(video_id, None)

    def _get_cached_url(self, video_id: str) -> str | None:
        now = self._clock()
        with self._cache_lock:
            self._purge_expired_locked(now)
            entry = self._cache.get(video_id)
            if entry is None:
                return None
            self._cache.move_to_end(video_id)
            return entry["url"]

    def _cache_url(self, video_id: str, url: str) -> None:
        now = self._clock()
        with self._cache_lock:
            self._purge_expired_locked(now)
            self._cache[video_id] = {
                "url": url,
                "expires_at": now + self.cache_ttl,
            }
            self._cache.move_to_end(video_id)
            while len(self._cache) > self.max_cache_entries:
                self._cache.popitem(last=False)

    def _load_video(self, video_id: str) -> VideoMetadata | None:
        try:
            with sqlite3.connect(self.db_path) as connection:
                connection.row_factory = sqlite3.Row
                row = connection.execute(
                    """
                    SELECT video_id, title, share_url, cover
                    FROM videos
                    WHERE video_id = ?
                    """,
                    (video_id,),
                ).fetchone()
        except sqlite3.Error:
            LOGGER.warning("Video metadata lookup failed")
            return None
        if row is None:
            return None
        return {
            "video_id": str(row["video_id"]),
            "title": str(row["title"] or ""),
            "share_url": str(row["share_url"] or ""),
            "cover": str(row["cover"] or ""),
        }

    def _stream_headers(self) -> dict[str, str]:
        """Return public headers safe to forward to the playback CDN."""
        return {
            "User-Agent": self.user_agent,
            "Referer": "https://www.douyin.com/",
        }

    def _resolution_headers(self, share_url: str) -> dict[str, str]:
        """Return headers for the Douyin share page, including local auth."""
        headers = self._stream_headers()
        if not _is_douyin_resolution_url(share_url):
            return headers
        try:
            cookie = self._cookie_loader().strip()
        except Exception:
            LOGGER.warning("Douyin cookie loader failed")
            cookie = ""
        if cookie:
            headers["Cookie"] = cookie
        return headers

    def _resolve_url(self, metadata: VideoMetadata) -> str | ProxyError:
        if not _is_douyin_resolution_url(metadata["share_url"]):
            LOGGER.warning("Stored video share URL is not a trusted Douyin URL")
            return _error(
                "video_unavailable",
                "Video URL is unavailable.",
            )

        cached_url = self._get_cached_url(metadata["video_id"])
        if cached_url:
            return cached_url

        session: SessionLike | None = None
        response: ResponseLike | None = None
        try:
            session = self._session_factory()
            response = session.get(
                metadata["share_url"],
                headers=self._resolution_headers(metadata["share_url"]),
                timeout=self.timeout,
                allow_redirects=True,
            )
            if response.status_code != 200:
                LOGGER.warning("Douyin video page returned a non-success status")
                return _error(
                    "upstream_error",
                    "Douyin video request failed.",
                )
            play_url = extract_play_url(response.text)
            if not play_url and self._fallback_resolver is not None:
                LOGGER.info("HTML extraction failed, trying fallback resolver")
                try:
                    resolved_by_fallback = self._fallback_resolver(metadata["share_url"])
                except Exception:
                    LOGGER.warning("Fallback resolver raised an exception")
                    resolved_by_fallback = None
                if resolved_by_fallback and _is_allowed_video_url(resolved_by_fallback):
                    play_url = resolved_by_fallback
            if not play_url:
                return _error(
                    "video_unavailable",
                    "Video URL is unavailable.",
                )
            self._cache_url(metadata["video_id"], play_url)
            return play_url
        except requests.Timeout:
            LOGGER.warning("Douyin video page request timed out")
            return _error(
                "upstream_timeout",
                "Douyin video request timed out.",
            )
        except requests.RequestException:
            LOGGER.warning("Douyin video page request failed")
            return _error(
                "upstream_error",
                "Douyin video request failed.",
            )
        finally:
            if response is not None:
                response.close()
            if session is not None:
                session.close()

    def preview(self, video_id: str) -> PreviewResult:
        metadata = self._load_video(video_id)
        if metadata is None:
            return _error("video_not_found", "Video not found.")
        resolved = self._resolve_url(metadata)
        if isinstance(resolved, dict):
            return resolved
        return {
            "status": "success",
            "video_id": metadata["video_id"],
            "video_url": resolved,
            "stream_url": f"/api/video_stream/{metadata['video_id']}",
            "title": metadata["title"],
            "cover": metadata["cover"],
        }

    def open_stream(self, video_id: str, range_header: str | None = None) -> StreamResult:
        metadata = self._load_video(video_id)
        if metadata is None:
            return _error("video_not_found", "Video not found.")
        resolved = self._resolve_url(metadata)
        if isinstance(resolved, dict):
            return resolved

        stream_headers = self._stream_headers()
        if range_header:
            stream_headers["Range"] = range_header

        session: SessionLike | None = None
        response: ResponseLike | None = None
        handed_off = False
        try:
            session = self._session_factory()
            response = session.get(
                resolved,
                headers=stream_headers,
                timeout=self.timeout,
                allow_redirects=False,
                stream=True,
            )
            if 300 <= response.status_code < 400:
                location = response.headers.get("Location") or response.headers.get("location") or ""
                response.close()
                if location and _is_allowed_video_url(location):
                    LOGGER.info("Following validated stream redirect")
                    response = session.get(
                        location,
                        headers=stream_headers,
                        timeout=self.timeout,
                        allow_redirects=False,
                        stream=True,
                    )
                    if 300 <= response.status_code < 400:
                        LOGGER.warning("Douyin video stream chained redirect was rejected")
                        return _error(
                            "video_unavailable",
                            "Video URL is unavailable.",
                        )
                else:
                    LOGGER.warning("Douyin video stream redirect was rejected")
                    return _error(
                        "video_unavailable",
                        "Video URL is unavailable.",
                    )
            if response.status_code not in (200, 206):
                LOGGER.warning("Douyin video stream returned a non-success status")
                return _error(
                    "upstream_error",
                    "Douyin video request failed.",
                )

            content_type = response.headers.get("content-type", "").strip()
            media_type = content_type.partition(";")[0].strip().lower()
            if not media_type.startswith("video/"):
                LOGGER.warning("Douyin video stream returned non-video content")
                return _error(
                    "video_unavailable",
                    "Video URL is unavailable.",
                )
            content_length = response.headers.get("content-length")
            content_range = response.headers.get("content-range")
            result: StreamSuccess = {
                "status": "success",
                "status_code": response.status_code,
                "content_type": content_type,
                "content_length": content_length,
                "content_range": content_range,
                "accept_ranges": "bytes",
                "chunks": self._iter_chunks(response, session),
            }
            handed_off = True
            return result
        except requests.Timeout:
            LOGGER.warning("Douyin video stream request timed out")
            return _error(
                "upstream_timeout",
                "Douyin video request timed out.",
            )
        except requests.RequestException:
            LOGGER.warning("Douyin video stream request failed")
            return _error(
                "upstream_error",
                "Douyin video request failed.",
            )
        finally:
            if not handed_off:
                if response is not None:
                    response.close()
                if session is not None:
                    session.close()

    def _iter_chunks(
        self,
        response: ResponseLike,
        session: SessionLike,
    ) -> Iterator[bytes]:
        try:
            for chunk in response.iter_content(chunk_size=self.chunk_size):
                if chunk:
                    yield chunk
        except requests.RequestException:
            LOGGER.warning("Douyin video stream ended before completion")
        finally:
            response.close()
            session.close()
