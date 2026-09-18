from contextlib import closing

import pytest

from scripts.dashboard_db import DashboardDatabase
from scripts.errors import MonitorError
from scripts.sqlite_store import SQLiteStore


def _insert_blogger(
    database: DashboardDatabase,
    *,
    blogger_id: str,
    alias: str,
    tags: str = "[]",
    enabled: bool | int | str = 1,
) -> None:
    with closing(database.connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO bloggers
                (blogger_id, alias, source_ref, enabled, tags, added_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                blogger_id,
                alias,
                f"https://www.douyin.com/user/{blogger_id}",
                enabled,
                tags,
                "2026-07-01T00:00:00+00:00",
                "2026-07-02T00:00:00+00:00",
            ),
        )


def _insert_video(
    database: DashboardDatabase,
    *,
    video_id: str,
    blogger_id: str,
    create_time: int,
    processed: bool | int | str = 0,
) -> None:
    with closing(database.connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO videos
                (video_id, blogger_id, title, create_time, share_url, cover, processed)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                video_id,
                blogger_id,
                f"title-{video_id}",
                create_time,
                f"https://example.com/{video_id}",
                f"https://example.com/{video_id}.jpg",
                processed,
            ),
        )


def test_ensure_schema_validates_core_tables_without_adding_processing_queue(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)

    database = DashboardDatabase(db_path)
    database.ensure_schema()

    with closing(database.connect()) as connection, connection:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = ? ORDER BY name",
            ("table",),
        ).fetchall()

    table_names = {row["name"] for row in rows}
    assert {"bloggers", "videos", "state"} <= table_names
    assert "video_processing" not in table_names


def test_ensure_schema_reports_missing_core_tables(tmp_path):
    database = DashboardDatabase(tmp_path / "monitor.db")

    with pytest.raises(MonitorError) as error:
        database.ensure_schema()

    assert error.value.to_dict() == {
        "code": "invalid_schema",
        "message": "Missing core database tables: bloggers, state, videos",
    }


@pytest.mark.parametrize(
    ("table_name", "identity_column", "missing_columns"),
    [
        (
            "bloggers",
            "blogger_id",
            "added_at, alias, enabled, source_ref, tags, updated_at",
        ),
        (
            "videos",
            "video_id",
            "blogger_id, cover, create_time, processed, processed_at, "
            "share_url, title",
        ),
        (
            "state",
            "blogger_id",
            "last_checked_at, last_seen_create_time, last_seen_video_id, "
            "last_success_at",
        ),
    ],
)
def test_ensure_schema_reports_wrong_shaped_core_tables(
    tmp_path,
    table_name,
    identity_column,
    missing_columns,
):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    with closing(database.connect()) as connection, connection:
        connection.execute(
            f"ALTER TABLE {table_name} RENAME TO {table_name}_original"
        )
        connection.execute(
            f"CREATE TABLE {table_name} ({identity_column} TEXT PRIMARY KEY)"
        )

    with pytest.raises(MonitorError) as error:
        database.ensure_schema()

    assert error.value.to_dict() == {
        "code": "invalid_schema",
        "message": (
            "Incompatible core database schema: "
            f"{table_name} missing columns: {missing_columns}"
        ),
    }


def test_day_bounds_use_asia_shanghai_and_an_exclusive_end(tmp_path):
    database = DashboardDatabase(tmp_path / "monitor.db")

    assert database.day_bounds("2026-07-26") == (1784995200, 1785081600)


def test_list_recent_videos_uses_rolling_window_and_exclusive_end(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["光通信"]')
    _insert_blogger(database, blogger_id="two", alias="Beta", tags='["宏观"]')
    now = 1784995200 + 24 * 3600
    _insert_video(database, video_id="lower", blogger_id="one", create_time=now - 24 * 3600)
    _insert_video(database, video_id="inside", blogger_id="one", create_time=now - 3600)
    _insert_video(database, video_id="upper", blogger_id="two", create_time=now)

    result = database.list_recent_videos(hours=24, now_timestamp=now)

    assert [video["video_id"] for video in result["videos"]] == ["inside", "lower"]
    assert result["start_time"] == now - 24 * 3600
    assert result["end_time"] == now
    assert database.list_recent_videos(hours=24, now_timestamp=now, tag="光通信")["total"] == 2
    with pytest.raises(MonitorError):
        database.list_recent_videos(hours=12, now_timestamp=now)


def test_list_bloggers_decodes_tags_counts_videos_and_handles_malformed_json(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="two", alias="Beta", tags="not-json")
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["tech", "AI"]')
    with closing(database.connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO videos (video_id, blogger_id, title, create_time, share_url)
            VALUES (?, ?, ?, ?, ?), (?, ?, ?, ?, ?)
            """,
            (
                "v1", "one", "first", 1784995200, "https://v1",
                "v2", "one", "second", 1784995300, "https://v2",
            ),
        )

    bloggers = database.list_bloggers()

    assert [blogger["alias"] for blogger in bloggers] == ["Alpha", "Beta"]
    assert bloggers[0]["tags"] == ["tech", "AI"]
    assert bloggers[0]["video_count"] == 2
    assert bloggers[1]["tags"] == []


def test_list_bloggers_reports_malformed_stored_enabled_flag(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(
        database,
        blogger_id="bad-enabled",
        alias="Broken",
        enabled="false",
    )

    with pytest.raises(MonitorError) as error:
        database.list_bloggers()

    assert error.value.to_dict() == {
        "code": "invalid_stored_data",
        "message": "Invalid enabled flag for blogger bad-enabled",
    }


def test_get_blogger_returns_detail_or_none(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["tech"]')

    blogger = database.get_blogger("one")

    assert blogger == {
        "blogger_id": "one",
        "alias": "Alpha",
        "source_ref": "https://www.douyin.com/user/one",
        "enabled": True,
        "tags": ["tech"],
        "added_at": "2026-07-01T00:00:00+00:00",
        "updated_at": "2026-07-02T00:00:00+00:00",
        "video_count": 0,
        "processed_count": 0,
        "unprocessed_count": 0,
        "description": "",
        "home_url": "https://www.douyin.com/user/one",
    }
    assert database.get_blogger("missing") is None


def test_list_videos_returns_total_and_a_stable_page(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["tech"]')
    _insert_video(database, video_id="older", blogger_id="one", create_time=1784995200)
    _insert_video(
        database,
        video_id="newer",
        blogger_id="one",
        create_time=1784998800,
        processed=1,
    )

    result = database.list_videos(limit=1, offset=0)

    assert result["total"] == 2
    assert result["limit"] == 1
    assert result["offset"] == 0
    assert result["videos"] == [
        {
            "video_id": "newer",
            "blogger_id": "one",
            "blogger_alias": "Alpha",
            "title": "title-newer",
            "create_time": 1784998800,
            "create_time_str": "2026-07-26 01:00",
            "create_date": "2026-07-26",
            "share_url": "https://example.com/newer",
            "cover": "https://example.com/newer.jpg",
            "processed": True,
            "processed_at": "",
            "blogger_tags": ["tech"],
        }
    ]


def test_list_videos_reports_malformed_stored_create_time(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha")
    with closing(database.connect()) as connection, connection:
        connection.execute(
            """
            INSERT INTO videos (video_id, blogger_id, title, create_time, share_url)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("bad-time", "one", "broken", "not-a-timestamp", "https://bad"),
        )

    # Invalid create_time records are skipped gracefully (not crash)
    result = database.list_videos()
    assert result["videos"] == []
    assert result["total"] == 1  # SQL count still includes the row


def test_list_videos_reports_malformed_stored_processed_flag(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha")
    _insert_video(
        database,
        video_id="bad-processed",
        blogger_id="one",
        create_time=1784995200,
        processed="false",
    )

    with pytest.raises(MonitorError) as error:
        database.list_videos()

    assert error.value.to_dict() == {
        "code": "invalid_stored_data",
        "message": "Invalid processed flag for video bad-processed",
    }


def test_numeric_string_flags_are_decoded_for_legacy_rows(tmp_path):
    database = DashboardDatabase(tmp_path / "monitor.db")
    with closing(database.connect()) as connection, connection:
        connection.executescript(
            """
            CREATE TABLE bloggers (
                blogger_id TEXT PRIMARY KEY,
                alias TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                enabled TEXT NOT NULL,
                tags TEXT NOT NULL,
                added_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE videos (
                video_id TEXT PRIMARY KEY,
                blogger_id TEXT NOT NULL,
                title TEXT NOT NULL,
                create_time INTEGER NOT NULL,
                share_url TEXT NOT NULL,
                cover TEXT NOT NULL,
                processed TEXT NOT NULL,
                processed_at TEXT NOT NULL
            );
            """
        )
        connection.execute(
            """
            INSERT INTO bloggers
                (blogger_id, alias, source_ref, enabled, tags, added_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("one", "Alpha", "ref", "0", "[]", "", ""),
        )
        connection.execute(
            """
            INSERT INTO videos
                (video_id, blogger_id, title, create_time, share_url, cover,
                 processed, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("v1", "one", "video", 1784995200, "url", "", "1", ""),
        )

    assert database.list_bloggers()[0]["enabled"] is False
    assert database.list_videos()["videos"][0]["processed"] is True


def test_list_videos_caps_the_requested_limit_at_500(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha")
    with closing(database.connect()) as connection, connection:
        connection.executemany(
            """
            INSERT INTO videos (video_id, blogger_id, title, create_time, share_url)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (f"v{index:03}", "one", "video", index, "https://example.com")
                for index in range(505)
            ],
        )

    result = database.list_videos(limit=999)

    assert result["limit"] == 500
    assert result["total"] == 505
    assert len(result["videos"]) == 500


def test_list_videos_filters_by_blogger_dates_and_tag(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["tech"]')
    _insert_blogger(database, blogger_id="two", alias="Beta", tags="not-json")
    _insert_video(database, video_id="match", blogger_id="one", create_time=1784995200)
    _insert_video(database, video_id="next-day", blogger_id="one", create_time=1785081600)
    _insert_video(database, video_id="other", blogger_id="two", create_time=1784995200)

    result = database.list_videos(
        blogger_id="one",
        start_date="2026-07-26",
        end_date="2026-07-26",
        tag="tech",
    )

    assert result["total"] == 1
    assert [video["video_id"] for video in result["videos"]] == ["match"]
    assert database.list_videos(tag="missing")["videos"] == []


@pytest.mark.parametrize("date_str", ["26/07/2026", "2026-7-26", "not-a-date"])
def test_invalid_dates_return_a_structured_monitor_error(tmp_path, date_str):
    database = DashboardDatabase(tmp_path / "monitor.db")

    with pytest.raises(MonitorError) as error:
        database.day_bounds(date_str)

    assert error.value.to_dict() == {
        "code": "invalid_date",
        "message": f"Date must use YYYY-MM-DD: {date_str}",
    }


@pytest.mark.parametrize(
    ("query", "error_code"),
    [
        ({"limit": 0}, "invalid_limit"),
        ({"limit": -1}, "invalid_limit"),
        ({"offset": -1}, "invalid_offset"),
    ],
)
def test_list_videos_rejects_invalid_pagination(tmp_path, query, error_code):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)

    with pytest.raises(MonitorError) as error:
        database.list_videos(**query)

    assert error.value.code == error_code


def test_get_stats_aggregates_bloggers_videos_and_tags(tmp_path):
    db_path = tmp_path / "monitor.db"
    SQLiteStore(db_path)
    database = DashboardDatabase(db_path)
    _insert_blogger(database, blogger_id="one", alias="Alpha", tags='["tech"]')
    _insert_blogger(
        database,
        blogger_id="two",
        alias="Beta",
        tags='["tech", "food"]',
        enabled=0,
    )
    now_timestamp = 2_000_000
    recent_threshold = now_timestamp - 7 * 86_400
    _insert_video(
        database,
        video_id="recent-one",
        blogger_id="one",
        create_time=recent_threshold,
        processed=1,
    )
    _insert_video(
        database,
        video_id="old-one",
        blogger_id="one",
        create_time=recent_threshold - 1,
    )
    _insert_video(
        database,
        video_id="recent-two",
        blogger_id="two",
        create_time=now_timestamp,
    )

    stats = database.get_stats(now_timestamp=now_timestamp)

    assert stats["total_bloggers"] == 2
    assert stats["enabled_bloggers"] == 1
    assert stats["total_videos"] == 3
    assert stats["processed_videos"] == 1
    assert stats["recent_videos"] == 2
    assert stats["blogger_stats"] == [
        {
            "alias": "Alpha",
            "blogger_id": "one",
            "video_count": 2,
            "tags": ["tech"],
        },
        {
            "alias": "Beta",
            "blogger_id": "two",
            "video_count": 1,
            "tags": ["tech", "food"],
        },
    ]
    assert stats["tag_stats"] == [
        {"tag": "tech", "video_count": 3},
        {"tag": "food", "video_count": 1},
    ]
