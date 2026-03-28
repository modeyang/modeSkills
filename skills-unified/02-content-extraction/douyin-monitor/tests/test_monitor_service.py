from pathlib import Path
from types import SimpleNamespace

from scripts.models import BloggerRecord, VideoRecord
from scripts.monitor_service import MonitorService


def _video(video_id: str, create_time: int) -> VideoRecord:
    return VideoRecord(
        video_id=video_id,
        title=video_id,
        create_time=create_time,
        share_url=f"https://example.com/{video_id}",
    )


def test_monitor_latest_updates_state_with_latest_create_time():
    captured = {"video_id": None}

    class DummyStateStore:
        def get(self, blogger_id):
            return {}

        def update_latest(self, blogger_id, latest_video, *, dry_run):
            captured["video_id"] = latest_video.video_id
            return {"updated": True}

    class DummyClient:
        def fetch_blogger_videos(self, blogger_id, *, count):
            return [
                _video("pinned-old", 100),
                _video("newest", 300),
                _video("middle", 200),
            ]

    service = MonitorService(
        config=SimpleNamespace(
            max_videos_per_blogger=20,
            log_file=Path("user-data/monitor.log"),
            schema_version="1.0",
        ),
        registry_store=SimpleNamespace(),
        state_store=DummyStateStore(),
        douyin_client=DummyClient(),
    )

    blogger = BloggerRecord(
        blogger_id="MS4w.test",
        alias="test",
        source_ref="https://v.douyin.com/test/",
        enabled=True,
        tags=[],
        added_at="",
        updated_at="",
    )

    result = service._monitor_latest_blogger(blogger, dry_run=True)
    assert captured["video_id"] == "newest"
    assert [video.video_id for video in result.new_videos] == ["newest"]
