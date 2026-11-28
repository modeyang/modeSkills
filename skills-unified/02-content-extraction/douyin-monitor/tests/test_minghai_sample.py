"""Offline monitoring checks using IDs observed on the 铭海阅读 profile.

Timestamps are synthetic; these tests do not exercise ego-browser or Douyin.
"""

import json
from datetime import datetime

from scripts.errors import MonitorError
from scripts.models import VideoRecord

from scripts import cli

PROFILE = (
    "https://www.douyin.com/user/"
    "MS4wLjABAAAA33imF5ErUiLmgLcmlfCf68r9xzob1LeT2dB43MTnn1NzBUmDbOwbuPB7cy6l_k-Z"
)
PINNED = "7655621807491337518"
TARGET = "7710991668547259686"


def test_sample_latest_and_date_ignore_pinned_position(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "test-cookie")
    videos = [
        VideoRecord(video_id=PINNED, title="置顶", create_time=int(datetime(2026, 10, 1).timestamp()), share_url=f"https://www.douyin.com/video/{PINNED}"),
        VideoRecord(video_id=TARGET, title="朱厚照", create_time=int(datetime(2026, 11, 22, 12).timestamp()), share_url=f"https://www.douyin.com/video/{TARGET}"),
    ]
    monkeypatch.setattr(cli.DouyinClient, "fetch_blogger_videos", lambda self, blogger_id, count: videos)

    assert cli.run_cli(["monitor", "latest", "--ref", PROFILE, "--dry-run"]) == 0
    latest = json.loads(capsys.readouterr().out)
    assert latest["summary"]["succeeded"] == 1
    assert [v["video_id"] for v in latest["bloggers"][0]["new_videos"]] == [TARGET]
    assert latest["summary"]["state_updated"] == 0

    assert cli.run_cli(["monitor", "date", "--date", "2026-11-22", "--ref", PROFILE]) == 0
    by_date = json.loads(capsys.readouterr().out)
    assert [v["video_id"] for v in by_date["bloggers"][0]["matched_videos"]] == [TARGET]


def test_sample_capture_failure_is_reported_without_state_update(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "test-cookie")

    def fail(self, blogger_id, *, count):
        raise MonitorError("browser_unavailable", "采集未完成")

    monkeypatch.setattr(cli.DouyinClient, "fetch_blogger_videos", fail)
    assert cli.run_cli(["monitor", "latest", "--ref", PROFILE]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["summary"]["failed"] == 1
    assert result["summary"]["state_updated"] == 0
    assert result["bloggers"][0]["error"]["code"] == "browser_unavailable"
