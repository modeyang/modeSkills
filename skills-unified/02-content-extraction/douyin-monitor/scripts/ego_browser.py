"""Best-effort Ego Browser collection of visible Douyin profile videos."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from scripts.errors import MonitorError
from scripts.models import VideoRecord


class PartialVideos(list):
    """Observed videos whose coverage cannot be established."""

    reason = "ego-browser observed only part of the profile; pagination and date coverage are unverified"


def _run(script: str, timeout: int = 45) -> str:
    binary = shutil.which("ego-browser")
    if not binary:
        raise MonitorError("browser_unavailable", "ego-browser is not installed")
    try:
        result = subprocess.run([binary, "nodejs"], input=script, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MonitorError("browser_unavailable", f"ego-browser failed: {type(exc).__name__}") from exc
    if result.returncode:
        raise MonitorError("browser_unavailable", "ego-browser could not complete the profile capture")
    # ego-browser routes Node console output to stderr when its stdin/stdout are piped.
    return result.stdout + "\n" + result.stderr


def capture_video_ids(blogger_id: str) -> list[str]:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", blogger_id):
        raise MonitorError("invalid_input", "invalid blogger id")
    name = json.dumps("douyin-monitor-" + uuid.uuid4().hex)
    url = json.dumps("https://www.douyin.com/user/" + blogger_id)
    script = f'''
const task = await taskSpace({name});
console.log("DOUYIN_SPACE=" + task.spaceId);
try {{
  const page = task.page("p1");
  await page.goto({url});
  await page.waitForSelector('a[href^="/video/"], a[href^="/note/"]', {{timeout: 15000}});
  const result = await page.evaluate(() => {{
    const heading = [...document.querySelectorAll('h1,h2,h3')].find(e => e.innerText.includes('作品'));
    const first = document.querySelector('a[href^="/video/"], a[href^="/note/"]');
    const list = first?.closest('ul');
    if (!heading || !list) return null;
    return [...list.querySelectorAll('a[href^="/video/"]')].map(e => e.getAttribute('href'));
  }});
  console.log("DOUYIN_RESULT=" + JSON.stringify(result));
}} finally {{
  await task.finish({{keep: []}});
}}
'''
    output = _run(script)
    match = re.search(r"^DOUYIN_RESULT=(.*)$", output, re.MULTILINE)
    if not match:
        raise MonitorError("browser_capture_failed", "ego-browser returned no profile result")
    try:
        paths = json.loads(match.group(1))
    except (ValueError, TypeError) as exc:
        raise MonitorError("browser_capture_failed", "ego-browser returned invalid profile data") from exc
    if not isinstance(paths, list):
        raise MonitorError("browser_capture_failed", "ego-browser could not identify the profile list")
    return list(dict.fromkeys(m.group(1) for path in paths if isinstance(path, str) and (m := re.fullmatch(r"/video/(\d+)", path))))


def fetch_videos(blogger_id: str, *, count: int, parser_dir: Path) -> PartialVideos:
    ids = capture_video_ids(blogger_id)[:count]
    if not ids:
        raise MonitorError("browser_capture_failed", "ego-browser found no video links; profile may be empty or unavailable")
    videos = PartialVideos()
    for video_id in ids:
        try:
            result = subprocess.run(
                ["uv", "run", "video-parser", "parse", "--json", "douyin", f"https://www.douyin.com/video/{video_id}"],
                cwd=parser_dir, capture_output=True, text=True, timeout=40,
                env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"},
            )
            data = json.loads(result.stdout)
            if (result.returncode or data.get("status") != "success" or data.get("video_id") != video_id
                    or data.get("author_sec_uid") != blogger_id or not isinstance(data.get("create_time"), int)
                    or data["create_time"] <= 0):
                continue
            videos.append(VideoRecord(video_id=video_id, title=data.get("title") or "无标题", create_time=data["create_time"], share_url=f"https://www.douyin.com/video/{video_id}"))
        except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
            continue
    if not videos:
        raise MonitorError("browser_capture_failed", "ego-browser found links but no videos could be verified")
    return videos
