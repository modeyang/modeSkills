import json
import subprocess
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, cast

import pytest
from scripts.douyin_client import FETCH_MODE_AUTO, DouyinClient
from scripts.errors import MonitorError
from scripts.models import BloggerRecord, BloggerResult, VideoRecord
from scripts.monitor_service import MonitorService

from scripts import ego_browser

SEC_UID = "MS4wLjABAAAA33imF5ErUiLmgLcmlfCf68r9xzob1LeT2dB43MTnn1NzBUmDbOwbuPB7cy6l_k-Z"


def _profile_output(paths):
    return f"DOUYIN_SPACE=7\ndouyin.com/user/x\nDOUYIN_RESULT={json.dumps(paths)}\n"


def test_run_reads_ego_console_from_stderr(monkeypatch):
    monkeypatch.setattr(ego_browser.shutil, "which", lambda name: "/usr/bin/ego-browser")
    monkeypatch.setattr(
        ego_browser.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, "stdout", "DOUYIN_RESULT=[]"),
    )

    assert ego_browser._run("console.log('x')") == "stdout\nDOUYIN_RESULT=[]"


def test_capture_dedupes_and_keeps_video_ids_only(monkeypatch):
    calls = []

    def fake_run(script, timeout=45):
        calls.append(script)
        return _profile_output(["/video/7710991668547259686", "/note/7706431774171160305", "/video/7710991668547259686", "/video/7655621807491337518"])

    monkeypatch.setattr(ego_browser, "_run", fake_run)

    assert ego_browser.capture_video_ids(SEC_UID) == ["7710991668547259686", "7655621807491337518"]
    assert len(calls) == 1
    assert 'await task.finish({keep: []})' in calls[0]


def test_capture_rejects_bad_blogger_id_and_missing_result(monkeypatch):
    with pytest.raises(MonitorError) as excinfo:
        ego_browser.capture_video_ids("../../etc/passwd")
    assert excinfo.value.code == "invalid_input"

    monkeypatch.setattr(ego_browser, "_run", lambda script, timeout=45: "DOUYIN_RESULT=null\n")
    with pytest.raises(MonitorError) as excinfo:
        ego_browser.capture_video_ids(SEC_UID)
    assert excinfo.value.code == "browser_capture_failed"


def test_fetch_videos_verifies_author_and_time(monkeypatch, tmp_path):
    monkeypatch.setattr(ego_browser, "capture_video_ids", lambda blogger_id: ["good", "wrongauthor", "notime"])

    def fake_parser(command, **kwargs):
        video_id = command[-1].rsplit("/", 1)[-1]
        payload = {"status": "success", "video_id": video_id, "author_sec_uid": SEC_UID, "create_time": 1795355166, "title": "朱厚照"}
        if video_id == "wrongauthor":
            payload["author_sec_uid"] = "MS4w.other"
        if video_id == "notime":
            payload["create_time"] = 0
        return subprocess.CompletedProcess(command, 0, json.dumps(payload), "")

    monkeypatch.setattr(ego_browser.subprocess, "run", fake_parser)

    videos = ego_browser.fetch_videos(SEC_UID, count=10, parser_dir=tmp_path)

    assert [video.video_id for video in videos] == ["good"]
    assert videos.reason
    assert videos[0].create_time == 1795355166


def test_fetch_videos_reports_when_nothing_verifies(monkeypatch, tmp_path):
    monkeypatch.setattr(ego_browser, "capture_video_ids", lambda blogger_id: ["v1"])
    monkeypatch.setattr(ego_browser.subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(command, 1, "", "boom"))

    with pytest.raises(MonitorError) as excinfo:
        ego_browser.fetch_videos(SEC_UID, count=10, parser_dir=tmp_path)
    assert excinfo.value.code == "browser_capture_failed"


def test_auto_mode_falls_back_to_ego_when_browser_unavailable(monkeypatch):
    client = DouyinClient(cookie="sessionid=x", user_agent="ua", timeout=10, fetch_mode=FETCH_MODE_AUTO)
    watched = []

    def unavailable(blogger_id):
        raise MonitorError("browser_unavailable", "bsk down")

    monkeypatch.setattr(client, "_fetch_blogger_videos_via_browser", unavailable)
    monkeypatch.setattr("scripts.douyin_client.fetch_ego_videos", lambda blogger_id, **kwargs: watched.append(blogger_id) or [])
    monkeypatch.setattr(client, "_fetch_blogger_videos_via_http", lambda blogger_id, count: [])
    client._http_blocked = True

    client.fetch_blogger_videos(SEC_UID, count=5)

    assert watched == [SEC_UID]


def test_partial_capture_keeps_videos_without_advancing_watermark():
    class DummyState:
        def get(self, blogger_id):
            return {"last_seen_video_id": "old"}

        def update_latest(self, *args, **kwargs):
            raise AssertionError("partial capture must not advance state")

    class DummyClient:
        def fetch_blogger_videos(self, blogger_id, *, count):
            videos = ego_browser.PartialVideos()
            videos.append(VideoRecord(video_id="new", title="t", create_time=1795355166, share_url="u"))
            return videos

    service = MonitorService(
        config=cast(Any, SimpleNamespace(max_videos_per_blogger=20, log_file=None, schema_version="1.0")),
        registry_store=cast(Any, SimpleNamespace()),
        state_store=cast(Any, DummyState()),
        douyin_client=DummyClient(),
    )
    blogger = BloggerRecord(blogger_id=SEC_UID, alias="铭海阅读", source_ref=SEC_UID)

    result = service._monitor_latest_blogger(blogger, dry_run=False)

    assert result.status == "partial"
    assert result.error is not None
    assert result.error["code"] == "incomplete_capture"
    assert [video.video_id for video in result.new_videos] == ["new"]
    assert result.state == {"updated": False}


def test_run_summary_counts_partial_separately():
    from scripts.models import RunResult

    result = RunResult(
        schema_version="1.0",
        mode="latest",
        requested_at="now",
        bloggers=[BloggerResult(blogger_id=SEC_UID, alias="铭海阅读", status="partial", error={"code": "incomplete_capture", "message": "partial"})],
    )

    assert result.to_dict()["summary"]["partial"] == 1
    assert result.to_dict()["summary"]["failed"] == 0


def test_sample_video_timestamp_is_in_recent_date_window():
    video = VideoRecord(video_id="7710991668547259686", title="朱厚照", create_time=1795355166, share_url="u")
    created = datetime.fromtimestamp(video.create_time, timezone(timedelta(hours=8)))

    assert created.isoformat() == "2026-11-22T21:46:06+08:00"
