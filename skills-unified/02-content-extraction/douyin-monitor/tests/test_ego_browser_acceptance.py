"""Opt-in live acceptance for the ego-browser fallback; writes only to tmp_path."""

import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from scripts.ego_browser import capture_video_ids

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BLOGGER_ID = "MS4wLjABAAAA33imF5ErUiLmgLcmlfCf68r9xzob1LeT2dB43MTnn1NzBUmDbOwbuPB7cy6l_k-Z"
TARGET_VIDEO_ID = "7710991668547259686"

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_EGO_BROWSER_ACCEPTANCE") != "1",
    reason="live Ego Browser acceptance is opt-in",
)


def test_minghai_live_ego_fallback_persists_partial_videos(tmp_path):
    visible_ids = capture_video_ids(BLOGGER_ID)
    assert TARGET_VIDEO_ID in visible_ids

    (tmp_path / "config.json").write_text(
        json.dumps({"fetch_mode": "auto", "max_videos_per_blogger": 5}),
        encoding="utf-8",
    )
    env = {
        **os.environ,
        "DOUYIN_MONITOR_HOME": str(tmp_path),
        "DOUYIN_COOKIE": "",
        "DOUYIN_COOKIE_AUTO": "0",
        "DOUYIN_FETCH_MODE": "auto",
    }

    def run(*args):
        completed = subprocess.run(
            [sys.executable, "scripts/main.py", *args],
            cwd=PROJECT_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr + completed.stdout
        return json.loads(completed.stdout)

    added = run("blogger", "add", f"https://www.douyin.com/user/{BLOGGER_ID}", "--alias", "ego-live-acceptance", "--sync-days", "0")
    assert added["blogger"]["blogger_id"] == BLOGGER_ID

    result = run("monitor", "latest", "--blogger", "ego-live-acceptance")
    assert result["summary"]["partial"] == 1
    assert result["summary"]["failed"] == 0
    assert result["bloggers"][0]["error"]["code"] == "incomplete_capture"
    assert any(video["video_id"] == TARGET_VIDEO_ID for video in result["bloggers"][0]["matched_videos"])

    with sqlite3.connect(tmp_path / "user-data" / "monitor.db") as connection:
        stored = connection.execute(
            "SELECT video_id FROM videos WHERE blogger_id = ?", (BLOGGER_ID,)
        ).fetchall()
        watermark = connection.execute(
            "SELECT last_seen_video_id FROM state WHERE blogger_id = ?", (BLOGGER_ID,)
        ).fetchone()

    assert len(stored) == 5
    assert TARGET_VIDEO_ID in {row[0] for row in stored}
    assert watermark is None or watermark[0] == ""
