#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Douyin web client for blogger and video resolution."""

from __future__ import annotations

import re

import requests

from scripts.errors import MonitorError
from scripts.models import VideoRecord


DOUYIN_API_BASE = "https://www.douyin.com/aweme/v1/web"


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
