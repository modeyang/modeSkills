#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Douyin web client for blogger and video resolution."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import requests

from scripts.douyin_browser import BskBrowserChannel, resolve_bsk_bin
from scripts.ego_browser import fetch_videos as fetch_ego_videos
from scripts.errors import MonitorError
from scripts.models import VideoRecord


DOUYIN_API_BASE = "https://www.douyin.com/aweme/v1/web"

# 取数模式：
#   http    - 只用 requests（历史行为，签名失效时必然失败）
#   browser - 只用浏览器通道（用户已登录 Chrome + bsk）
#   auto    - 先试 http，命中 Argus 签名拦截后本run内改用浏览器通道
FETCH_MODE_HTTP = "http"
FETCH_MODE_BROWSER = "browser"
FETCH_MODE_AUTO = "auto"
VALID_FETCH_MODES = (FETCH_MODE_HTTP, FETCH_MODE_BROWSER, FETCH_MODE_AUTO)

# Argus 拦截响应体的特征片段，用于区分「签名/反爬拦截」与普通 401/403。
_ARGUS_BLOCK_MARKERS = ("ArgusSecurityPlugin", "Blocked by", "Uifid Not Found")


def _parse_aweme_items(items: list[dict[str, Any]]) -> list[VideoRecord]:
    """Map raw Douyin ``aweme`` objects to :class:`VideoRecord`."""
    videos: list[VideoRecord] = []
    for aweme in items:
        if not isinstance(aweme, dict):
            continue
        video = aweme.get("video") or {}
        cover_list = ((video.get("cover") or {}) if isinstance(video, dict) else {}).get("url_list") or []
        videos.append(
            VideoRecord(
                video_id=str(aweme.get("aweme_id", "") or ""),
                title=str(aweme.get("desc") or "无标题"),
                create_time=int(aweme.get("create_time") or 0),
                share_url=str(aweme.get("share_url") or ""),
                cover=str(cover_list[0]) if cover_list else "",
            )
        )
    return videos


def _is_argus_block(status_code: int, body: str) -> bool:
    """True when the response is an Argus/WAF block rather than an auth problem."""
    if status_code not in {401, 403}:
        return False
    return any(marker in body for marker in _ARGUS_BLOCK_MARKERS)


def _resolve_douyin_parser_dir(project_root: Path | None = None) -> Path:
    """Return the first available douyin-parser directory in discovery order."""
    home = Path.home()
    resolved_project_root = project_root or Path(__file__).resolve().parents[1]
    candidates: list[Path] = []
    configured_dir = os.environ.get("DOUYIN_PARSER_DIR")
    if configured_dir:
        candidates.append(Path(configured_dir).expanduser())
    candidates.extend(
        [
            # Sibling directory in the same workspace (development layout)
            resolved_project_root.parent / "douyin-parser",
            home / ".hermes" / "skills" / "media" / "douyin-parser",
            home / ".hermes" / "skills" / "openclaw-imports" / "douyin-parser",
        ]
    )

    for candidate in candidates:
        if candidate.is_dir():
            return candidate

    checked_paths = ", ".join(str(candidate) for candidate in candidates)
    raise MonitorError(
        "configuration_error",
        f"douyin-parser directory not found. Checked: {checked_paths}",
    )


class DouyinClient:
    """Minimal requests-based Douyin client."""

    def __init__(
        self,
        *,
        cookie: str,
        user_agent: str,
        timeout: int,
        session: requests.Session | None = None,
        fetch_mode: str = FETCH_MODE_HTTP,
        bsk_bin: str | None = None,
        browser_channel: BskBrowserChannel | None = None,
    ) -> None:
        self.cookie = cookie
        self.user_agent = user_agent
        self.timeout = timeout
        self.session = session or requests.Session()
        resolved_mode = (fetch_mode or FETCH_MODE_HTTP).strip().lower()
        self.fetch_mode = resolved_mode if resolved_mode in VALID_FETCH_MODES else FETCH_MODE_HTTP
        self.bsk_bin = bsk_bin
        self._browser_channel = browser_channel
        # 同一 run 内一旦确认被 Argus 拦截，后续博主直接走浏览器通道，避免重复无效请求。
        self._http_blocked = False

    # --------------------------------------------------------------- browser side

    def _browser(self) -> BskBrowserChannel:
        if self._browser_channel is None:
            self._browser_channel = BskBrowserChannel(bsk_bin=self.bsk_bin or resolve_bsk_bin())
        return self._browser_channel

    def _replay(self, url: str) -> list[VideoRecord]:
        """Replay a browser-captured, already-signed URL and parse the aweme list.

        ``Referer`` is mandatory: replaying the same signed URL without it makes
        Douyin return a 200 payload with ``status_code=0`` but no ``aweme_list``
        (verified by A/B test — with Referer 21 items, without it 0).
        """
        query = dict(parse_qsl(urlsplit(url).query, keep_blank_values=True))
        sec_user_id = query.get("sec_user_id") or ""
        referer = (
            f"https://www.douyin.com/user/{sec_user_id}"
            if sec_user_id
            else "https://www.douyin.com/"
        )
        try:
            response = self.session.get(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                    "Referer": referer,
                    "Cookie": self.cookie.encode("utf-8").decode("latin-1"),
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise MonitorError("network_error", f"Failed to replay signed url: {exc}") from exc

        if response.status_code != 200:
            raise MonitorError(
                "browser_replay_failed",
                f"Signed url replay returned status {response.status_code}.",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise MonitorError("parse_error", "Signed url replay returned invalid JSON.") from exc

        aweme_list = payload.get("aweme_list")
        if aweme_list is None:
            # 抖音在签名过期/被风控时会返回 200 但无 aweme_list（常带 status_code）。
            raise MonitorError(
                "parse_error",
                (
                    "Douyin response did not include aweme_list "
                    f"(status_code={payload.get('status_code')}, "
                    f"status_msg={payload.get('status_msg')!r})."
                ),
            )
        return _parse_aweme_items(aweme_list)

    def _fetch_blogger_videos_via_browser(self, blogger_id: str) -> list[VideoRecord]:
        channel = self._browser()
        if not channel.available():
            raise MonitorError(
                "browser_unavailable",
                (
                    "browser channel unavailable: bsk daemon not running or no browser connected. "
                    "Open Chrome with the browser-skill extension, or set DOUYIN_FETCH_MODE=http."
                ),
            )

        urls = channel.capture_signed_urls(blogger_id)
        merged: dict[str, VideoRecord] = {}
        last_error: MonitorError | None = None
        replayed = 0
        for url in urls:
            try:
                videos = self._replay(url)
            except MonitorError as exc:
                last_error = exc
                continue
            # 回放成功即计数：用于区分「服务端明确返回空作品列表」与「全部回放失败」。
            replayed += 1
            for video in videos:
                if video.video_id and video.video_id not in merged:
                    merged[video.video_id] = video

        if not merged:
            if replayed:
                # 至少一次回放成功但没有作品：账号当前作品数为 0（实测某账号主页显示
                # 「作品 0」，服务端返回 200 + status_code=0 + aweme_list=[]）。
                # 这是数据现状而非同步故障，返回空列表让上层记为 success，避免每小时
                # 把「无作品」误判为失败并触发告警。
                return []
            if last_error is not None:
                raise last_error
            raise MonitorError("browser_replay_failed", f"No videos replayed for {blogger_id}.")
        return list(merged.values())

    def close(self) -> None:
        """Release the underlying browser session, if one was opened."""
        if self._browser_channel is not None:
            self._browser_channel.close()

    def _fetch_browser_with_fallback(self, blogger_id: str, *, count: int) -> list[VideoRecord]:
        try:
            return self._fetch_blogger_videos_via_browser(blogger_id)
        except MonitorError as exc:
            if exc.code not in {"browser_unavailable", "browser_capture_failed", "browser_replay_failed"}:
                raise
            return fetch_ego_videos(blogger_id, count=count, parser_dir=_resolve_douyin_parser_dir())

    def fetch_blogger_videos(self, blogger_id: str, *, count: int) -> list[VideoRecord]:
        """Fetch latest posted videos for a blogger.

        ``auto`` mode tries the signed HTTP endpoint first and transparently falls
        back to the browser channel once Douyin's Argus signature check rejects us.
        """
        if not self.cookie:
            if self.fetch_mode == FETCH_MODE_AUTO:
                return self._fetch_browser_with_fallback(blogger_id, count=count)
            raise MonitorError(
                "auth_missing",
                (
                    "Missing Douyin cookie. "
                    "Set DOUYIN_COOKIE, or enable browser-cookie-helper auto loading "
                    "(~/.agents/skills/browser-cookie-helper)."
                ),
            )

        if self.fetch_mode == FETCH_MODE_BROWSER:
            return self._fetch_blogger_videos_via_browser(blogger_id)
        if self.fetch_mode == FETCH_MODE_AUTO and self._http_blocked:
            return self._fetch_browser_with_fallback(blogger_id, count=count)

        try:
            return self._fetch_blogger_videos_via_http(blogger_id, count=count)
        except MonitorError as exc:
            if self.fetch_mode != FETCH_MODE_AUTO or exc.code != "auth_invalid":
                raise
            self._http_blocked = True
            return self._fetch_browser_with_fallback(blogger_id, count=count)

    def _fetch_blogger_videos_via_http(self, blogger_id: str, *, count: int) -> list[VideoRecord]:
        """Fetch latest posted videos for a blogger through the signed HTTP endpoint."""
        response = None
        try:
            response = self.session.get(
                f"{DOUYIN_API_BASE}/aweme/post/",
                params={
                    "sec_user_id": blogger_id,
                    "count": count,
                    "max_cursor": 0,
                    "locate_query": "false",
                    "show_live_replay_strategy": "1",
                    "need_time_list": "1",
                    "time_list_query": "0",
                    "pull_item_type": "2",
                    "aid": "6383",
                },
                headers={
                    "User-Agent": self.user_agent,
                    "Referer": f"https://www.douyin.com/user/{blogger_id}",
                    "Cookie": self.cookie.encode("utf-8").decode("latin-1"),
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise MonitorError("network_error", f"Failed to fetch videos: {exc}") from exc

        if response.status_code in {401, 403}:
            body = ""
            try:
                body = response.text[:200]
            except Exception:
                body = ""
            if _is_argus_block(response.status_code, body):
                raise MonitorError(
                    "auth_invalid",
                    f"Douyin blocked the request (Argus signature check): {body.strip() or 'no body'}",
                )
            raise MonitorError("auth_invalid", "Douyin cookie is invalid or expired.")
        if response.status_code != 200:
            raise MonitorError("upstream_error", f"Douyin returned status {response.status_code}.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise MonitorError("parse_error", "Douyin returned invalid JSON.") from exc

        aweme_list = payload.get("aweme_list")
        if aweme_list is None:
            raise MonitorError("parse_error", "Douyin response did not include aweme_list.")

        return _parse_aweme_items(aweme_list)

    def resolve_blogger_id(self, url_or_id: str) -> str:
        """Resolve a share URL or passthrough a sec_user_id."""
        if not url_or_id.startswith("http"):
            return url_or_id

        match = re.search(r"/user/([^/?]+)", url_or_id)
        if match:
            return match.group(1)

        try:
            response = self.session.get(url_or_id, allow_redirects=True, timeout=self.timeout)
        except requests.RequestException as exc:
            raise MonitorError("network_error", f"Failed to resolve blogger url: {exc}") from exc

        match = re.search(r"/user/([^/?]+)", response.url)
        if match:
            return match.group(1)

        raise MonitorError("invalid_input", f"Unable to resolve blogger id from: {url_or_id}")


    def resolve_blogger_from_video(self, video_link: str) -> dict[str, Any]:
        """Resolve blogger info (sec_uid + nickname) from a video link using douyin-parser.

        Handles:
        - Short links:  https://v.douyin.com/xxx
        - Video pages:  https://www.douyin.com/video/xxx
        - Share text:   arbitrary text containing a douyin URL

        Raises MonitorError on failure.
        """
        parser_dir = _resolve_douyin_parser_dir()
        cmd = [
            "uv", "run", "video-parser", "parse", "--json", "douyin", video_link,
        ]

        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=40,
                cwd=parser_dir,
                # 清除继承的 VIRTUAL_ENV，避免 douyin-parser 项目内 uv run 环境错乱
                env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"},
            )
        except subprocess.TimeoutExpired as exc:
            raise MonitorError(
                "network_error",
                f"douyin-parser timed out resolving video link: {exc}",
            ) from exc
        except OSError as exc:
            raise MonitorError(
                "network_error",
                f"Failed to invoke douyin-parser: {exc}",
            ) from exc

        if completed.returncode != 0:
            raise MonitorError(
                "parse_error",
                f"douyin-parser failed (exit {completed.returncode}): {completed.stderr.strip()}",
            )

        try:
            parsed = json.loads(completed.stdout.strip())
        except json.JSONDecodeError as exc:
            raise MonitorError(
                "parse_error",
                f"douyin-parser returned invalid JSON: {exc}",
            ) from exc

        status = parsed.get("status")
        if status == "error":
            raise MonitorError(
                "parse_error",
                f"douyin-parser error: {parsed.get('error', 'unknown')}",
            )

        sec_uid = parsed.get("author_sec_uid")
        if not sec_uid:
            raise MonitorError(
                "parse_error",
                "douyin-parser did not return author_sec_uid — link may not be a video",
            )

        return {
            "sec_uid": sec_uid,
            "nickname": parsed.get("author_nickname") or "",
            "video_id": parsed.get("video_id") or "",
            "title": parsed.get("title") or "",
        }

    def fetch_blogger_nickname(self, sec_user_id: str) -> str:
        """Fetch blogger nickname from profile API. Returns empty string on failure."""
        profile = self.fetch_blogger_profile(sec_user_id)
        return profile.get("nickname", "")

    def fetch_blogger_profile(self, sec_user_id: str) -> dict[str, str]:
        """Fetch blogger profile (nickname, signature) from API. Returns empty dict on failure."""
        if not self.cookie:
            return {}
        try:
            resp = self.session.get(
                f"{DOUYIN_API_BASE}/user/profile/other/",
                params={"sec_user_id": sec_user_id, "aid": "6383"},
                headers={
                    "User-Agent": self.user_agent,
                    "Referer": f"https://www.douyin.com/user/{sec_user_id}",
                    "Cookie": self.cookie.encode("utf-8").decode("latin-1"),
                },
                timeout=self.timeout,
            )
            if resp.status_code == 200:
                user = resp.json().get("user", {})
                return {
                    "nickname": user.get("nickname", ""),
                    "signature": user.get("signature", ""),
                }
        except Exception:
            pass
        return {}
