from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

import scripts.sync_from_hermes as sync_module
from scripts.sync_from_hermes import (
    SchemaValidationError,
    build_merge_plan,
    main,
    synchronize,
)


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE bloggers (
    blogger_id TEXT PRIMARY KEY,
    alias TEXT NOT NULL UNIQUE,
    source_ref TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    tags TEXT NOT NULL DEFAULT '[]',
    added_at TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE videos (
    video_id TEXT PRIMARY KEY,
    blogger_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    create_time INTEGER NOT NULL DEFAULT 0,
    share_url TEXT NOT NULL DEFAULT '',
    cover TEXT NOT NULL DEFAULT '',
    processed INTEGER NOT NULL DEFAULT 0,
    processed_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (blogger_id) REFERENCES bloggers(blogger_id) ON DELETE CASCADE
);
CREATE TABLE state (
    blogger_id TEXT PRIMARY KEY,
    last_seen_video_id TEXT NOT NULL DEFAULT '',
    last_seen_create_time INTEGER NOT NULL DEFAULT 0,
    last_checked_at TEXT NOT NULL DEFAULT '',
    last_success_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (blogger_id) REFERENCES bloggers(blogger_id) ON DELETE CASCADE
);
"""


def _create_database(path: Path, *, unique_alias: bool = True) -> None:
    schema = SCHEMA
    if not unique_alias:
        schema = schema.replace("alias TEXT NOT NULL UNIQUE", "alias TEXT NOT NULL")
    with sqlite3.connect(path) as connection:
        connection.executescript(schema)


def _insert_blogger(
    path: Path,
    blogger_id: str,
    alias: str,
    *,
    source_ref: str | None = None,
    tags: str = "[]",
) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO bloggers VALUES (?, ?, ?, 1, ?, '2026-01-01', '2026-01-02')",
            (blogger_id, alias, source_ref or f"https://example.test/{blogger_id}", tags),
        )


def _insert_video(
    path: Path,
    video_id: str,
    blogger_id: str,
    *,
    title: str,
    processed: int = 0,
    processed_at: str = "",
) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO videos VALUES (?, ?, ?, 100, ?, ?, ?, ?)",
            (
                video_id,
                blogger_id,
                title,
                f"https://example.test/video/{video_id}",
                f"https://example.test/cover/{video_id}",
                processed,
                processed_at,
            ),
        )


def _insert_state(path: Path, blogger_id: str, *, last_seen_video_id: str) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO state VALUES (?, ?, 100, '2026-01-03', '2026-01-03')",
            (blogger_id, last_seen_video_id),
        )


@pytest.fixture
def merge_databases(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "source.db"
    destination = tmp_path / "destination.db"
    _create_database(source)
    _create_database(destination)

    for path in (source, destination):
        _insert_blogger(path, "shared", "shared", tags='["one", "two"]')
        _insert_video(path, "video-shared", "shared", title="same")
        _insert_state(path, "shared", last_seen_video_id="video-shared")

    _insert_blogger(source, "conflict", "source-name")
    _insert_blogger(destination, "conflict", "destination-name")
    _insert_video(source, "video-conflict", "conflict", title="source title")
    _insert_video(destination, "video-conflict", "conflict", title="destination title")
    _insert_state(source, "conflict", last_seen_video_id="source-state")
    _insert_state(destination, "conflict", last_seen_video_id="destination-state")

    _insert_blogger(source, "source-only", "source-only", tags='["new"]')
    _insert_video(
        source,
        "video-source-only",
        "source-only",
        title="new video",
        processed=1,
        processed_at="2026-07-26T01:02:03+00:00",
    )
    _insert_state(source, "source-only", last_seen_video_id="video-source-only")

    _insert_blogger(destination, "destination-only", "destination-only")
    _insert_video(
        destination,
        "video-destination-only",
        "destination-only",
        title="local video",
    )
    _insert_state(
        destination,
        "destination-only",
        last_seen_video_id="video-destination-only",
    )

    # The ID is missing but the alias is already owned by a destination row.
    # This source blogger and its dependent rows must be reported, not inserted.
    _insert_blogger(source, "alias-collision", "destination-only")
    _insert_video(
        source,
        "video-blocked",
        "alias-collision",
        title="blocked by parent conflict",
    )
    _insert_state(source, "alias-collision", last_seen_video_id="video-blocked")
    return source, destination


def test_default_plan_mode_reports_counts_without_changing_databases(
    merge_databases: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    source, destination = merge_databases
    source_before = source.read_bytes()
    destination_before = destination.read_bytes()

    assert main(["--source", str(source), "--destination", str(destination)]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "plan"
    assert report["tables"]["bloggers"] == {
        "source_total": 4,
        "destination_total": 3,
        "source_only": 2,
        "destination_only": 1,
        "shared": 2,
        "pending_inserts": 1,
        "inserted": 0,
        "conflicts": 2,
    }
    assert report["tables"]["videos"]["pending_inserts"] == 1
    assert report["tables"]["state"]["pending_inserts"] == 1
    assert report["summary"]["pending_inserts"] == 3
    assert report["summary"]["inserted"] == 0
    assert source.read_bytes() == source_before
    assert destination.read_bytes() == destination_before


def test_apply_backs_up_then_inserts_missing_rows_and_is_idempotent(
    merge_databases: tuple[Path, Path],
) -> None:
    source, destination = merge_databases

    result = synchronize(source, destination, apply=True)

    backup = Path(result["backup_path"])
    assert result["mode"] == "apply"
    assert backup.parent == destination.parent
    assert backup.name.startswith("destination.backup-")
    assert backup.suffix == ".db"
    assert backup.exists()
    assert result["summary"]["inserted"] == 3

    with sqlite3.connect(backup) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM bloggers WHERE blogger_id = 'source-only'"
        ).fetchone()[0] == 0

    with sqlite3.connect(destination) as connection:
        connection.row_factory = sqlite3.Row
        assert connection.execute(
            "SELECT alias FROM bloggers WHERE blogger_id = 'conflict'"
        ).fetchone()["alias"] == "destination-name"
        assert connection.execute(
            "SELECT title FROM videos WHERE video_id = 'video-conflict'"
        ).fetchone()["title"] == "destination title"
        inserted = connection.execute(
            "SELECT processed, processed_at FROM videos WHERE video_id = 'video-source-only'"
        ).fetchone()
        assert dict(inserted) == {
            "processed": 1,
            "processed_at": "2026-07-26T01:02:03+00:00",
        }
        assert connection.execute(
            "SELECT last_seen_video_id FROM state WHERE blogger_id = 'source-only'"
        ).fetchone()[0] == "video-source-only"
        assert connection.execute(
            "SELECT COUNT(*) FROM bloggers WHERE blogger_id = 'alias-collision'"
        ).fetchone()[0] == 0

    second_plan = build_merge_plan(source, destination)
    assert second_plan["summary"]["pending_inserts"] == 0


@pytest.mark.parametrize("invalid_role", ["source", "destination"])
def test_both_schemas_are_validated_before_apply_creates_a_backup(
    tmp_path: Path, invalid_role: str
) -> None:
    source = tmp_path / "bad-source.db"
    destination = tmp_path / "destination.db"
    if invalid_role == "source":
        invalid_path = source
        valid_path = destination
    else:
        invalid_path = destination
        valid_path = source
    with sqlite3.connect(invalid_path) as connection:
        connection.execute("CREATE TABLE bloggers (blogger_id TEXT PRIMARY KEY)")
    _create_database(valid_path)

    with pytest.raises(SchemaValidationError, match=invalid_path.name):
        synchronize(source, destination, apply=True)

    assert list(tmp_path.glob("destination.backup-*.db")) == []


def test_sync_never_reads_or_copies_adjacent_cookie_file(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    destination_dir = tmp_path / "destination"
    source_dir.mkdir()
    destination_dir.mkdir()
    source = source_dir / "monitor.db"
    destination = destination_dir / "monitor.db"
    _create_database(source)
    _create_database(destination)
    cookie_path = source_dir / "cookie.json"
    cookie_path.write_text('{"sentinel": "must stay local"}', encoding="utf-8")

    synchronize(source, destination, apply=True)

    assert cookie_path.read_text(encoding="utf-8") == '{"sentinel": "must stay local"}'
    assert not (destination_dir / "cookie.json").exists()


def test_video_owners_resolve_by_exact_id_then_unique_exact_source_alias(
    tmp_path: Path,
) -> None:
    source = tmp_path / "legacy-source.db"
    destination = tmp_path / "destination.db"
    _create_database(source, unique_alias=False)
    _create_database(destination)

    _insert_blogger(source, "canonical-id", "Legacy Alias")
    _insert_blogger(source, "exact-owner", "canonical exact owner")
    _insert_blogger(source, "ambiguous-one", "duplicate alias")
    _insert_blogger(source, "ambiguous-two", "duplicate alias")
    # This makes "exact-owner" an ambiguous alias too. Exact ID ownership must
    # still win for a video whose owner field is exactly "exact-owner".
    _insert_blogger(source, "alias-shadow-one", "exact-owner")
    _insert_blogger(source, "alias-shadow-two", "exact-owner")
    _insert_blogger(source, "unknown-blogger", "unknown")

    _insert_video(source, "by-alias", "Legacy Alias", title="resolved alias")
    _insert_video(source, "by-id", "exact-owner", title="resolved exact id")
    _insert_video(source, "ambiguous", "duplicate alias", title="must not guess")
    _insert_video(source, "empty", "", title="empty owner")
    _insert_video(source, "unknown", "unknown", title="unknown owner")
    _insert_video(source, "orphan", "missing-blogger-id", title="orphan owner")
    _insert_video(source, "not-fuzzy", "legacy alias", title="case differs")

    plan = build_merge_plan(source, destination)

    assert plan["tables"]["videos"]["source_only"] == 7
    assert plan["tables"]["videos"]["pending_inserts"] == 2
    assert plan["tables"]["videos"]["conflicts"] == 5
    video_conflicts = {
        item["key"]: item["reason"]
        for item in plan["conflict_details"]
        if item["table"] == "videos"
    }
    assert video_conflicts == {
        "ambiguous": "ambiguous_alias:duplicate alias",
        "empty": "empty_owner",
        "not-fuzzy": "orphan_owner:legacy alias",
        "orphan": "orphan_owner:missing-blogger-id",
        "unknown": "unknown_owner",
    }

    result = synchronize(source, destination, apply=True)
    assert result["tables"]["videos"]["inserted"] == 2
    with sqlite3.connect(destination) as connection:
        assert connection.execute(
            "SELECT blogger_id FROM videos WHERE video_id = 'by-alias'"
        ).fetchone()[0] == "canonical-id"
        assert connection.execute(
            "SELECT blogger_id FROM videos WHERE video_id = 'by-id'"
        ).fetchone()[0] == "exact-owner"
        unresolved_ids = {"ambiguous", "empty", "unknown", "orphan", "not-fuzzy"}
        placeholders = ",".join("?" for _ in unresolved_ids)
        assert connection.execute(
            f"SELECT COUNT(*) FROM videos WHERE video_id IN ({placeholders})",
            tuple(unresolved_ids),
        ).fetchone()[0] == 0

    second_plan = build_merge_plan(source, destination)
    assert second_plan["summary"]["pending_inserts"] == 0
    assert second_plan["tables"]["videos"]["pending_inserts"] == 0
    assert second_plan["tables"]["videos"]["conflicts"] == 5


def test_apply_replans_and_backs_up_after_an_intervening_destination_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.db"
    destination = tmp_path / "destination.db"
    _create_database(source)
    _create_database(destination)
    _insert_blogger(source, "source-owner", "raced-alias")
    _insert_video(source, "source-video", "source-owner", title="must be blocked")

    original_writable_connection = sync_module._writable_connection
    injected = False

    def connect_after_concurrent_write(path: Path) -> sqlite3.Connection:
        nonlocal injected
        if not injected:
            injected = True
            _insert_blogger(path, "concurrent-owner", "raced-alias")
        return original_writable_connection(path)

    monkeypatch.setattr(
        sync_module, "_writable_connection", connect_after_concurrent_write
    )

    result = synchronize(source, destination, apply=True)

    assert injected is True
    assert result["summary"]["inserted"] == 0
    assert result["tables"]["bloggers"]["conflicts"] == 1
    assert result["tables"]["videos"]["conflicts"] == 1
    backup = Path(result["backup_path"])
    with sqlite3.connect(backup) as connection:
        assert connection.execute(
            "SELECT alias FROM bloggers WHERE blogger_id = 'concurrent-owner'"
        ).fetchone()[0] == "raced-alias"
        assert connection.execute(
            "SELECT COUNT(*) FROM bloggers WHERE blogger_id = 'source-owner'"
        ).fetchone()[0] == 0
    with sqlite3.connect(destination) as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM bloggers WHERE blogger_id = 'concurrent-owner'"
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM bloggers WHERE blogger_id = 'source-owner'"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM videos WHERE video_id = 'source-video'"
        ).fetchone()[0] == 0
