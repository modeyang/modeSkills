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
