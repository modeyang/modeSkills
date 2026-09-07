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

import requests

from scripts.errors import MonitorError
from scripts.models import VideoRecord


DOUYIN_API_BASE = "https://www.douyin.com/aweme/v1/web"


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

    def __init__(self, *, cookie: str, user_agent: str, timeout: int, session: requests.Session | None = None) -> None:
        self.cookie = cookie
        self.user_agent = user_agent
        self.timeout = timeout
        self.session = session or requests.Session()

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

    def fetch_blogger_videos(self, blogger_id: str, *, count: int) -> list[VideoRecord]:
        """Fetch latest posted videos for a blogger."""
        if not self.cookie:
            raise MonitorError(
                "auth_missing",
                (
                    "Missing Douyin cookie. "
                    "Set DOUYIN_COOKIE, or enable browser-cookie-helper auto loading "
                    "(~/.agents/skills/browser-cookie-helper)."
                ),
            )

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

        videos: list[VideoRecord] = []
        for aweme in aweme_list:
            videos.append(
                VideoRecord(
                    video_id=aweme.get("aweme_id", ""),
                    title=aweme.get("desc", "无标题"),
                    create_time=aweme.get("create_time", 0),
                    share_url=aweme.get("share_url", ""),
                    cover=(
                        aweme.get("video", {})
                        .get("cover", {})
                        .get("url_list", [""])[0]
                        if aweme.get("video")
                        else ""
                    ),
                )
            )
        return videos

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
