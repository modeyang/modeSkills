#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for the browser-backed Douyin channel and the client fallback wiring.

These tests never touch the network or a real browser: bsk subprocess calls and
HTTP sessions are stubbed.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import requests

from scripts import douyin_browser
from scripts.douyin_browser import BskBrowserChannel, resolve_bsk_bin
from scripts.douyin_client import (
    FETCH_MODE_AUTO,
    FETCH_MODE_BROWSER,
    FETCH_MODE_HTTP,
    DouyinClient,
)
from scripts.errors import MonitorError


SEC_UID = "MS4wLjABAAAAtestSecUid"


# --------------------------------------------------------------------- helpers


class DummyResponse:
    def __init__(self, *, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text

    def json(self):
        return self._payload


class DummySession(requests.Session):
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append({"url": url, "kwargs": kwargs})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class RecordingChannel(BskBrowserChannel):
    """Channel whose bsk interactions are stubbed out."""

    def __init__(self, *, urls=None, available=True, **kwargs):
        kwargs.setdefault("bsk_bin", "/usr/bin/true")
        kwargs.setdefault("settle_seconds", 0)
        kwargs.setdefault("page_scrolls", 0)
        super().__init__(**kwargs)
        self._urls = list(urls or [])
        self._available = available
        self.navigated: list[str] = []
        self.scrolls = 0

    def available(self) -> bool:
        return self._available

    def start(self) -> str:
        if not self.session_id:
            self._navigated = False
        self.session_id = "test-session"
        return self.session_id

    def close(self) -> None:
        self.session_id = None

    def _navigate(self, sec_user_id: str) -> None:
        self.navigated.append(sec_user_id)

    def _wheel(self) -> None:
        self.scrolls += 1

    def _baseline_cursor(self) -> int:
        return 0

    def _read_network(self, cursor):
        entries = [{"url": url, "status": 200} for url in self._urls]
        return entries, (cursor or 0) + 1


def _payload(*aweme_ids):
    return {
        "aweme_list": [
            {
                "aweme_id": aweme_id,
                "desc": f"title-{aweme_id}",
                "create_time": 1700000000,
                "share_url": f"https://www.douyin.com/video/{aweme_id}",
                "video": {"cover": {"url_list": ["https://cdn/cover.jpg"]}},
            }
            for aweme_id in aweme_ids
        ]
    }


def _signed_url(sec_uid: str, cursor: int = 0) -> str:
    return (
        "https://www.douyin.com/aweme/v1/web/aweme/post/"
        f"?sec_user_id={sec_uid}&max_cursor={cursor}&count=18&a_bogus=fake"
    )


# ------------------------------------------------------------- bsk resolution


def test_resolve_bsk_bin_prefers_explicit_executable(tmp_path):
    binary = tmp_path / "bsk"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)

    assert resolve_bsk_bin(str(binary)) == str(binary)


def test_resolve_bsk_bin_returns_none_for_missing_explicit(monkeypatch, tmp_path):
    monkeypatch.setenv("DOUYIN_BSK_BIN", "")
    monkeypatch.setattr(douyin_browser.shutil, "which", lambda _name: None)
    monkeypatch.setattr(
        douyin_browser,
        "DEFAULT_BSK_CANDIDATES",
        (str(tmp_path / "definitely-missing"),),
    )

    assert resolve_bsk_bin(str(tmp_path / "nope")) is None


def test_bsk_env_disables_autostart_and_exposes_binary_dir(tmp_path):
    binary = tmp_path / "bin" / "bsk"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)

    env = douyin_browser._bsk_env(str(binary))

    assert env["BSK_AUTO_START"] == "0"
    assert str(binary.parent) in env["PATH"].split(os.pathsep)


# ------------------------------------------------------------------- available


def test_available_false_without_bsk_binary(monkeypatch):
    monkeypatch.setattr(douyin_browser, "resolve_bsk_bin", lambda _explicit=None: None)
    channel = BskBrowserChannel(bsk_bin="/nonexistent/bsk")

    assert channel.bsk_bin is None
    assert channel.available() is False


def test_available_false_when_no_browser_connected(monkeypatch):
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    monkeypatch.setattr(
        channel, "_run_json", lambda *_a, **_k: {"daemon_version": "1", "browsers": []}
    )

    assert channel.available() is False


def test_available_true_when_browser_connected(monkeypatch):
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    monkeypatch.setattr(
        channel,
        "_run_json",
        lambda *_a, **_k: {"browsers": [{"instance_id": "x", "browser_name": "chrome"}]},
    )

    assert channel.available() is True


# -------------------------------------------------------------------- capture


def test_capture_signed_urls_filters_status_and_target(monkeypatch):
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", settle_seconds=0, page_scrolls=0, capture_attempts=1
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    monkeypatch.setattr(channel, "_navigate", lambda _sec: None)
    monkeypatch.setattr(
        channel,
        "_read_network",
        lambda _cursor: ([
            {"url": _signed_url(SEC_UID), "status": 200},
            {"url": _signed_url("MS4w.other"), "status": 200},
            {"url": _signed_url(SEC_UID, cursor=99), "status": 403},
            {"url": "https://www.douyin.com/aweme/v1/web/user/profile/other/", "status": 200},
        ], 0,
    ))

    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID)]


def test_capture_signed_urls_deduplicates(monkeypatch):
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", settle_seconds=0, page_scrolls=0, capture_attempts=1
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    monkeypatch.setattr(channel, "_navigate", lambda _sec: None)
    monkeypatch.setattr(
        channel,
        "_read_network",
        lambda _cursor: ([
            {"url": _signed_url(SEC_UID, cursor=1), "status": 200},
            {"url": _signed_url(SEC_UID, cursor=1), "status": 200},
            {"url": _signed_url(SEC_UID, cursor=2), "status": 200},
        ], 0,
    ))

    assert channel.capture_signed_urls(SEC_UID) == [
        _signed_url(SEC_UID, cursor=1),
        _signed_url(SEC_UID, cursor=2),
    ]


def test_capture_retries_before_giving_up(monkeypatch):
    """主页信息流偶发不重新请求，捕获需要有限次重试。"""
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", capture_attempts=3, retry_wait_seconds=0
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    calls: list[str] = []

    def fake_once(sec_user_id: str):
        calls.append(sec_user_id)
        if len(calls) < 3:
            raise MonitorError("browser_capture_failed", "no request yet")
        return ["signed-url"]

    monkeypatch.setattr(channel, "_capture_once", fake_once)

    assert channel.capture_signed_urls(SEC_UID) == ["signed-url"]
    assert len(calls) == 3


def test_capture_restarts_once_after_failure_and_between_captures(monkeypatch):
    channel = RecordingChannel(urls=[], retry_wait_seconds=0)
    events = []
    monkeypatch.setattr(channel, "close", lambda: (events.append("restart"), setattr(channel, "session_id", None)))
    monkeypatch.setattr(channel, "_navigate", lambda sec: events.append(sec))
    responses = iter([[], [{"url": _signed_url(SEC_UID), "status": 200}],
                      [{"url": _signed_url(SEC_UID), "status": 200}]])
    monkeypatch.setattr(channel, "_read_network", lambda cursor: (next(responses), 0))

    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID)]
    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID)]
    assert events == [SEC_UID, "restart", SEC_UID, "restart", SEC_UID]


@pytest.mark.parametrize("setting,expected", [("", False), ("1", True), ("YES", True)])
def test_capture_blank_reset_setting(monkeypatch, setting, expected):
    monkeypatch.setenv("DOUYIN_BLANK_RESET", setting)
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    calls = []
    monkeypatch.setattr(channel, "_open_blank", lambda: calls.append(True))

    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID)]
    assert bool(calls) is expected


def test_capture_retries_if_restart_fails(monkeypatch):
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)], retry_wait_seconds=0)
    starts = iter([True, False, True])

    def start():
        if channel.session_id:
            return channel.session_id
        if not next(starts):
            raise MonitorError("browser_error", "start failed")
        channel.session_id = "s"
        channel._navigated = False
        return "s"

    monkeypatch.setattr(channel, "start", start)
    attempts = iter([MonitorError("browser_error", "navigation failed"), None])
    def navigate(_sec):
        error = next(attempts)
        if error:
            raise error
    monkeypatch.setattr(channel, "_navigate", navigate)

    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID)]


def test_capture_gives_up_after_max_attempts(monkeypatch):
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", capture_attempts=2, retry_wait_seconds=0
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    calls: list[str] = []

    def always_fail(sec_user_id: str):
        calls.append(sec_user_id)
        raise MonitorError("browser_capture_failed", "nope")

    monkeypatch.setattr(channel, "_capture_once", always_fail)

    with pytest.raises(MonitorError) as excinfo:
        channel.capture_signed_urls(SEC_UID)

    assert excinfo.value.code == "browser_capture_failed"
    assert len(calls) == 2


def test_capture_signed_urls_raises_when_nothing_captured(monkeypatch):
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", settle_seconds=0, page_scrolls=0, capture_attempts=1
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    monkeypatch.setattr(channel, "_navigate", lambda _sec: None)
    monkeypatch.setattr(channel, "_read_network", lambda _cursor: ([], 0))

    with pytest.raises(MonitorError) as excinfo:
        channel.capture_signed_urls(SEC_UID)

    assert excinfo.value.code == "browser_capture_failed"


def test_capture_signed_urls_skips_truncated_urls(monkeypatch):
    """截断的 URL 无法回放（签名绑定完整 query string），必须丢弃。"""
    channel = BskBrowserChannel(
        bsk_bin="/usr/bin/true", settle_seconds=0, page_scrolls=0, capture_attempts=1
    )
    monkeypatch.setattr(channel, "start", lambda: "s")
    monkeypatch.setattr(channel, "_navigate", lambda _sec: None)
    monkeypatch.setattr(
        channel,
        "_read_network",
        lambda _cursor: ([
            {"url": _signed_url(SEC_UID, cursor=1), "status": 200, "truncated": True},
            {"url": _signed_url(SEC_UID, cursor=2), "status": 200, "truncated": False},
        ], 0,
    ))

    assert channel.capture_signed_urls(SEC_UID) == [_signed_url(SEC_UID, cursor=2)]


def test_read_network_raises_text_char_cap(monkeypatch):
    """默认 1000 字符会截断签名 URL，必须显式提高到扩展上限。"""
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    channel.session_id = "s"
    seen: list[list[str]] = []
    monkeypatch.setattr(
        channel,
        "_run_json",
        lambda args, **_k: (seen.append(args), {"entries": [], "next_since": 5})[1],
    )

    entries, cursor = channel._read_network(3)

    assert entries == [] and cursor == 5
    assert "--max-text-chars" in seen[0]
    assert seen[0][seen[0].index("--max-text-chars") + 1] == str(douyin_browser.MAX_TEXT_CHARS)
    # 增量读取必须带 --since，否则签名请求会被后续资源请求挤出窗口。
    assert seen[0][seen[0].index("--since") + 1] == "3"


def test_read_network_falls_back_to_zero_cursor(monkeypatch):
    """空缓冲时 next_since 缺失/为 0，基线游标应为 0 而不是报错。"""
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    channel.session_id = "s"
    monkeypatch.setattr(channel, "_run_json", lambda *_a, **_k: {"entries": []})

    entries, cursor = channel._read_network(None)

    assert entries == [] and cursor == 0


def test_channel_close_is_idempotent(monkeypatch):
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    calls: list[str] = []
    monkeypatch.setattr(channel, "_run", lambda args, **_k: calls.append(args[1]))

    channel.close()
    channel.close()

    assert calls == []


def test_navigate_appends_cache_buster(monkeypatch):
    """重复访问同一博主主页会被浏览器缓存，必须带 _ts 破缓存。"""
    channel = BskBrowserChannel(bsk_bin="/usr/bin/true")
    channel.session_id = "s"
    seen: list[list[str]] = []
    monkeypatch.setattr(channel, "_run", lambda args, **_k: seen.append(args))

    channel._navigate(SEC_UID)

    expected_prefix = douyin_browser.USER_PROFILE_URL.format(sec_user_id=SEC_UID) + "?_ts="
    assert seen and seen[0][0] == "navigate"
    assert seen[0][1].startswith(expected_prefix)
    assert seen[0][1].split("?_ts=")[1].isdigit()


# ----------------------------------------------------------- client fallback


def test_http_mode_does_not_fall_back_to_browser():
    session = DummySession([DummyResponse(status_code=403, text="Blocked by ArgusSecurityPlugin")])
    channel = RecordingChannel()
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_HTTP,
        browser_channel=channel,
    )

    with pytest.raises(MonitorError) as excinfo:
        client.fetch_blogger_videos(SEC_UID, count=10)

    assert excinfo.value.code == "auth_invalid"
    assert channel.navigated == []


def test_auto_mode_falls_back_to_browser_on_argus_block():
    session = DummySession(
        [
            DummyResponse(status_code=403, text="Blocked by ArgusSecurityPlugin Uifid Not Found"),
            DummyResponse(payload=_payload("v1", "v2")),
        ]
    )
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_AUTO,
        browser_channel=channel,
    )

    videos = client.fetch_blogger_videos(SEC_UID, count=10)

    assert [video.video_id for video in videos] == ["v1", "v2"]
    assert videos[0].title == "title-v1"
    assert videos[0].cover == "https://cdn/cover.jpg"
    assert channel.navigated == [SEC_UID]


def test_auto_mode_sticks_to_browser_after_first_block():
    session = DummySession(
        [
            DummyResponse(status_code=403, text="Blocked by ArgusSecurityPlugin"),
            DummyResponse(payload=_payload("v1")),
            DummyResponse(payload=_payload("v9")),
        ]
    )
    channel = RecordingChannel(urls=[])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_AUTO,
        browser_channel=channel,
    )

    # 逐个 URL 提供捕获结果，模拟多博主顺序同步。
    captured: list[str] = []

    def fake_capture(sec_user_id: str):
        captured.append(sec_user_id)
        return [_signed_url(sec_user_id)]

    channel.capture_signed_urls = fake_capture  # type: ignore[method-assign]

    client.fetch_blogger_videos(SEC_UID, count=10)
    client.fetch_blogger_videos("MS4w.second", count=10)

    # 只有第一个博主尝试过未签名的 HTTP 端点；两个博主各回放一次已签名 URL。
    assert captured == [SEC_UID, "MS4w.second"]
    unsigned = [call for call in session.calls if "a_bogus=" not in call["url"]]
    signed = [call for call in session.calls if "a_bogus=" in call["url"]]
    assert len(unsigned) == 1
    assert len(signed) == 2
    assert "sec_user_id=MS4w.second" in signed[1]["url"]


def test_auto_mode_reports_unavailable_browser(monkeypatch):
    def unavailable(*args, **kwargs):
        raise MonitorError("browser_unavailable", "ego unavailable")

    monkeypatch.setattr("scripts.douyin_client.fetch_ego_videos", unavailable)
    session = DummySession([DummyResponse(status_code=403, text="Blocked by ArgusSecurityPlugin")])
    channel = RecordingChannel(available=False, urls=[])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_AUTO,
        browser_channel=channel,
    )

    with pytest.raises(MonitorError) as excinfo:
        client.fetch_blogger_videos(SEC_UID, count=10)

    assert excinfo.value.code == "browser_unavailable"


def test_browser_mode_skips_http_entirely():
    session = DummySession([DummyResponse(payload=_payload("v1"))])
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_BROWSER,
        browser_channel=channel,
    )

    videos = client.fetch_blogger_videos(SEC_UID, count=10)

    assert [video.video_id for video in videos] == ["v1"]
    # 唯一一次 HTTP 调用就是回放签名 URL，没有先打未签名的 API。
    assert session.calls[0]["url"] == _signed_url(SEC_UID)


def test_replay_sends_referer(monkeypatch):
    """回放必须带 Referer：实测缺失时抖音返回 200 但 aweme_list 为空。"""
    session = DummySession([DummyResponse(payload=_payload("v1"))])
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_BROWSER,
        browser_channel=channel,
    )

    client.fetch_blogger_videos(SEC_UID, count=10)

    headers = session.calls[0]["kwargs"]["headers"]
    assert headers["Referer"] == f"https://www.douyin.com/user/{SEC_UID}"


def test_replay_failure_raises_browser_replay_failed():
    session = DummySession([DummyResponse(status_code=200, payload={})])
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_BROWSER,
        browser_channel=channel,
    )

    with pytest.raises(MonitorError) as excinfo:
        client.fetch_blogger_videos(SEC_UID, count=10)

    assert excinfo.value.code == "parse_error"


def test_empty_aweme_list_is_not_an_error():
    """账号作品数为 0 时服务端返回 200 + status_code=0 + aweme_list=[]。

    实测某账号主页显示「作品 0」，此前会被误判为同步失败并告警；现应视为
    合法的空结果（success + 0 条），不抛异常。
    """
    session = DummySession([DummyResponse(status_code=200, payload={"status_code": 0, "aweme_list": []})])
    channel = RecordingChannel(urls=[_signed_url(SEC_UID)])
    client = DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        session=session,
        fetch_mode=FETCH_MODE_BROWSER,
        browser_channel=channel,
    )

    assert client.fetch_blogger_videos(SEC_UID, count=10) == []


def test_auto_mode_can_use_ego_without_cookie(monkeypatch):
    observed = []
    monkeypatch.setattr("scripts.douyin_client.fetch_ego_videos", lambda blogger_id, **kwargs: observed.append(blogger_id) or [])
    channel = RecordingChannel(available=False, urls=[])
    client = DouyinClient(
        cookie="",
        user_agent="ua",
        timeout=10,
        fetch_mode=FETCH_MODE_AUTO,
        browser_channel=channel,
    )

    assert client.fetch_blogger_videos(SEC_UID, count=10) == []
    assert observed == [SEC_UID]
    assert channel.navigated == []


def test_client_close_releases_channel():
    channel = RecordingChannel()
    DouyinClient(
        cookie="sessionid=x",
        user_agent="ua",
        timeout=10,
        fetch_mode=FETCH_MODE_AUTO,
        browser_channel=channel,
    ).close()

    assert channel.session_id is None
