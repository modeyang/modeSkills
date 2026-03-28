from scripts.models import VideoRecord
from scripts.video_filters import detect_new_videos, filter_videos_by_range, resolve_date_window


def _video(video_id: str, create_time: int) -> VideoRecord:
    return VideoRecord(
        video_id=video_id,
        title=video_id,
        create_time=create_time,
        share_url="https://example.com",
    )


def test_detect_new_videos_stops_at_last_seen():
    videos = [_video("new-1", 200), _video("new-2", 150), _video("old-1", 100)]
    new_videos = detect_new_videos(videos, "old-1")
    assert [video.video_id for video in new_videos] == ["new-1", "new-2"]


def test_detect_new_videos_prioritizes_latest_create_time_for_unordered_input():
    videos = [
        _video("pinned-old", 100),
        _video("newest", 300),
        _video("middle", 200),
        _video("last-seen", 150),
    ]
    new_videos = detect_new_videos(videos, "last-seen")
    assert [video.video_id for video in new_videos] == ["newest", "middle"]


def test_detect_new_videos_returns_newest_when_no_last_seen():
    videos = [
        _video("pinned-old", 100),
        _video("newest", 300),
        _video("middle", 200),
    ]
    new_videos = detect_new_videos(videos, None)
    assert [video.video_id for video in new_videos] == ["newest"]


def test_filter_videos_by_range_uses_inclusive_start_exclusive_end():
    videos = [_video("v1", 1711584000), _video("v2", 1711670400)]
    start_date, end_date = resolve_date_window(date_str="2024-03-28")
    filtered = filter_videos_by_range(videos, start_date=start_date, end_date=end_date)
    assert [video.video_id for video in filtered] == ["v1"]
