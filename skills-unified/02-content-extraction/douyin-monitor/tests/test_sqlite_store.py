import json
import sqlite3
from contextlib import closing

import pytest

from scripts.errors import MonitorError
from scripts.models import VideoRecord
from scripts.sqlite_store import SQLiteStore


def _seed_bloggers(store: SQLiteStore) -> None:
    store.blogger_add(
        blogger_id="one",
        alias="Alpha",
        source_ref="https://www.douyin.com/user/one",
        tags=["old"],
    )
    store.blogger_add(
        blogger_id="two",
        alias="Beta",
        source_ref="https://www.douyin.com/user/two",
        tags=["other"],
    )


def test_blogger_update_replaces_all_mutable_fields_and_normalizes_tags(
    monkeypatch, tmp_path
):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    monkeypatch.setattr("scripts.sqlite_store._now_iso", lambda: "2026-07-26T12:00:00+00:00")

    updated = store.blogger_update(
        "one", alias="Renamed", tags=["tech", "AI"], enabled=False
    )

    assert updated.to_dict() == {
        "blogger_id": "one",
        "alias": "Renamed",
        "source_ref": "https://www.douyin.com/user/one",
        "enabled": False,
        "tags": ["tech", "AI"],
        "description": "",
        "added_at": store.blogger_find("one").added_at,
        "updated_at": "2026-07-26T12:00:00+00:00",
    }
    with closing(sqlite3.connect(store.db_path)) as connection:
        raw_tags = connection.execute(
            "SELECT tags FROM bloggers WHERE blogger_id = ?", ("one",)
        ).fetchone()[0]
    assert raw_tags == '["tech","AI"]'
    assert json.loads(raw_tags) == ["tech", "AI"]


def test_blogger_update_preserves_unspecified_fields(monkeypatch, tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    before = store.blogger_find("one")
    monkeypatch.setattr("scripts.sqlite_store._now_iso", lambda: "2026-07-26T13:00:00+00:00")

    updated = store.blogger_update("one", enabled=False)

    assert updated.alias == before.alias
    assert updated.source_ref == before.source_ref
    assert updated.tags == before.tags
    assert updated.enabled is False
    assert updated.updated_at == "2026-07-26T13:00:00+00:00"


def test_blogger_update_rejects_missing_blogger_and_duplicate_alias(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)

    with pytest.raises(MonitorError) as missing:
        store.blogger_update("missing", alias="Nobody")
    assert missing.value.code == "blogger_not_found"

    with pytest.raises(MonitorError) as duplicate:
        store.blogger_update("one", alias="Beta")
    assert duplicate.value.code == "duplicate_alias"
    assert store.blogger_find("one").alias == "Alpha"


def test_blogger_remove_cascades_videos(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    store.video_upsert(
        "one",
        VideoRecord(
            video_id="video-one",
            title="A video",
            create_time=1,
            share_url="https://example.com/video-one",
        ),
    )

    store.blogger_remove("one")

    assert store.videos_by_blogger("one") == []


# ---------------------------------------------------------------------------
# extract_fail_count: retry-limit mechanism (stop after N failures)
# ---------------------------------------------------------------------------


def _seed_video(store: SQLiteStore, blogger_id: str, video_id: str, *, create_time: int = 10) -> None:
    store.video_upsert(
        blogger_id,
        VideoRecord(
            video_id=video_id,
            title=f"title-{video_id}",
            create_time=create_time,
            share_url=f"https://example.com/{video_id}",
        ),
    )


def test_extract_fail_count_increment_and_reset(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    _seed_video(store, "one", "v1")

    assert store.video_increment_extract_fail("v1") == 1
    assert store.video_increment_extract_fail("v1") == 2
    assert store.video_increment_extract_fail("v1") == 3

    store.video_reset_extract_fail("v1")
    assert store.video_increment_extract_fail("v1") == 1


def test_unprocessed_videos_excludes_fail_capped_videos(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    _seed_video(store, "one", "v-ok")
    _seed_video(store, "one", "v-fail3", create_time=20)
    _seed_video(store, "one", "v-fail2", create_time=15)

    store.video_increment_extract_fail("v-fail3")
    store.video_increment_extract_fail("v-fail3")
    store.video_increment_extract_fail("v-fail3")  # reaches cap
    store.video_increment_extract_fail("v-fail2")
    store.video_increment_extract_fail("v-fail2")  # below cap

    unprocessed = store.unprocessed_videos(blogger_ids=["one"])
    ids = {v["video_id"] for v in unprocessed}
    assert "v-ok" in ids
    assert "v-fail2" in ids      # 2 < 3, still retried
    assert "v-fail3" not in ids  # 3 >= 3, excluded

    # Custom cap: with cap=2, v-fail2 is also excluded
    unprocessed2 = store.unprocessed_videos(blogger_ids=["one"], max_fail_count=2)
    ids2 = {v["video_id"] for v in unprocessed2}
    assert "v-fail2" not in ids2


def test_reconcile_processed_only_marks_successful_metadata(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    _seed_video(store, "one", "v-success")
    _seed_video(store, "one", "v-failed")
    _seed_video(store, "one", "v-partial")

    extracted = tmp_path / "extracted"
    for vid, parse_status, transcribe_status in [
        ("v-success", "success", "success"),
        ("v-failed", "error", "error"),
        ("v-partial", "success", "error"),
    ]:
        d = extracted / vid
        d.mkdir(parents=True)
        (d / "metadata.json").write_text(
            json.dumps(
                {
                    "parse": {"status": parse_status},
                    "transcribe": {"status": transcribe_status},
                }
            ),
            encoding="utf-8",
        )

    result = store.reconcile_processed(extracted)

    assert result["marked"] == 1
    with closing(sqlite3.connect(store.db_path)) as connection:
        processed_map = dict(
            connection.execute(
                "SELECT video_id, processed FROM videos WHERE video_id IN (?, ?, ?)",
                ("v-success", "v-failed", "v-partial"),
            ).fetchall()
        )
    assert processed_map["v-success"] == 1
    assert processed_map["v-failed"] == 0
    assert processed_map["v-partial"] == 0


def test_video_init_extract_fail_counts_backfills_failed_metadata(tmp_path):
    store = SQLiteStore(tmp_path / "monitor.db")
    _seed_bloggers(store)
    _seed_video(store, "one", "v-failed-once")
    _seed_video(store, "one", "v-success")

    extracted = tmp_path / "extracted"
    (extracted / "v-failed-once").mkdir(parents=True)
    (extracted / "v-failed-once" / "metadata.json").write_text(
        json.dumps({"parse": {"status": "error"}, "transcribe": {"status": "error"}}),
        encoding="utf-8",
    )
    (extracted / "v-success").mkdir(parents=True)
    (extracted / "v-success" / "metadata.json").write_text(
        json.dumps({"parse": {"status": "success"}, "transcribe": {"status": "success"}}),
        encoding="utf-8",
    )

    touched = store.video_init_extract_fail_counts(extracted)

    assert touched == 1
    # Failed video gets fail count >= 1; success video untouched
    with sqlite3.connect(store.db_path) as connection:
        failed_count = connection.execute(
            "SELECT extract_fail_count FROM videos WHERE video_id = ?", ("v-failed-once",)
        ).fetchone()[0]
        success_count = connection.execute(
            "SELECT extract_fail_count FROM videos WHERE video_id = ?", ("v-success",)
        ).fetchone()[0]
    assert failed_count >= 1
    assert success_count == 0
