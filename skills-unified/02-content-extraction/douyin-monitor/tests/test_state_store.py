from scripts.models import VideoRecord
from scripts.state_store import StateStore


def test_state_store_updates_latest_and_supports_dry_run(tmp_path):
    store = StateStore(tmp_path / "state.json")
    video = VideoRecord(
        video_id="video-1",
        title="hello",
        create_time=123,
        share_url="https://example.com",
    )

    dry_run_state = store.update_latest("blogger-1", video, dry_run=True)
    assert dry_run_state["updated"] is False
    assert store.get("blogger-1") == {}

    saved_state = store.update_latest("blogger-1", video, dry_run=False)
    assert saved_state["current_last_seen_video_id"] == "video-1"
    assert store.get("blogger-1")["last_seen_video_id"] == "video-1"


def test_state_store_reads_legacy_keys(tmp_path):
    state_path = tmp_path / "state.json"
    state_path.write_text(
        '{"blogger-1":{"last_video_id":"video-1","last_check":"2026-03-28T12:00:00+08:00"}}',
        encoding="utf-8",
    )
    store = StateStore(state_path)

    entry = store.get("blogger-1")
    assert entry["last_seen_video_id"] == "video-1"
    assert entry["last_checked_at"] == "2026-03-28T12:00:00+08:00"


def test_state_store_migrate_legacy_apply(tmp_path):
    state_path = tmp_path / "state.json"
    state_path.write_text(
        '{"blogger-1":{"last_video_id":"video-1","last_check":"2026-03-28T12:00:00+08:00"}}',
        encoding="utf-8",
    )
    store = StateStore(state_path)

    summary = store.migrate_legacy(apply=True)
    assert summary["changed_entries"] == 1
    assert summary["applied"] is True

    migrated = store.get("blogger-1")
    assert migrated["last_seen_video_id"] == "video-1"


def test_state_store_normalize_keys_apply(tmp_path):
    state_path = tmp_path / "state.json"
    state_path.write_text(
        '{"https://v.douyin.com/foo/":{"last_video_id":"video-1","last_check":"2026-03-28T12:00:00+08:00"}}',
        encoding="utf-8",
    )
    store = StateStore(state_path)

    summary = store.normalize_keys(
        resolve_key=lambda key: "MS4w.normalized" if key.startswith("http") else key,
        apply=True,
    )
    assert summary["changed_entries"] == 1

    state = store.list_all()
    assert "MS4w.normalized" in state
    assert "https://v.douyin.com/foo/" not in state
