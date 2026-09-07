#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""SQLite-backed store for bloggers, videos, and runtime state.

Provides full-text search, time-range queries, and relational integrity
that the JSON stores cannot offer. Fully compatible with the JSON store
API surface so callers don't need to change.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from scripts.errors import MonitorError
from scripts.models import BloggerRecord, VideoRecord

# 同一视频作品提取失败达到该次数后停止解析，不再进入重试队列（节省 token）。
DEFAULT_MAX_EXTRACT_FAIL = 3


# ---------------------------------------------------------------------------
# Connection helpers
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _conn(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Yield a row-making connection; commits on success, rolls back on error."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.Connection(db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Schema management
# ---------------------------------------------------------------------------

INIT_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS bloggers (
    blogger_id  TEXT PRIMARY KEY,
    alias       TEXT NOT NULL UNIQUE,
    source_ref  TEXT NOT NULL,
    enabled     INTEGER NOT NULL DEFAULT 1,
    tags        TEXT NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT '',
    added_at    TEXT NOT NULL DEFAULT '',
    updated_at  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS videos (
    video_id    TEXT PRIMARY KEY,
    blogger_id  TEXT NOT NULL,
    title       TEXT NOT NULL DEFAULT '',
    create_time INTEGER NOT NULL DEFAULT 0,
    share_url   TEXT NOT NULL DEFAULT '',
    cover       TEXT NOT NULL DEFAULT '',
    processed   INTEGER NOT NULL DEFAULT 0,
    processed_at TEXT NOT NULL DEFAULT '',
    extract_fail_count INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (blogger_id) REFERENCES bloggers(blogger_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS state (
    blogger_id             TEXT PRIMARY KEY,
    last_seen_video_id    TEXT NOT NULL DEFAULT '',
    last_seen_create_time INTEGER NOT NULL DEFAULT 0,
    last_checked_at       TEXT NOT NULL DEFAULT '',
    last_success_at       TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (blogger_id) REFERENCES bloggers(blogger_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_videos_blogger_time
    ON videos(blogger_id, create_time DESC);
CREATE INDEX IF NOT EXISTS idx_videos_create_time
    ON videos(create_time);
CREATE INDEX IF NOT EXISTS idx_videos_blogger_id
    ON videos(blogger_id);
"""

UPSERT_BLOGGER = """
INSERT INTO bloggers (blogger_id, alias, source_ref, enabled, tags, description, added_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(blogger_id) DO UPDATE SET
    alias      = excluded.alias,
    source_ref = excluded.source_ref,
    enabled    = excluded.enabled,
    tags       = excluded.tags,
    description = excluded.description,
    updated_at = excluded.updated_at
WHERE excluded.updated_at > bloggers.updated_at
    OR excluded.alias != bloggers.alias
    OR excluded.source_ref != bloggers.source_ref
    OR excluded.enabled != bloggers.enabled
    OR excluded.tags != bloggers.tags;
"""

UPSERT_VIDEO = """
INSERT INTO videos (video_id, blogger_id, title, create_time, share_url, cover, processed, processed_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(video_id) DO UPDATE SET
    title       = excluded.title,
    create_time = excluded.create_time,
    share_url   = excluded.share_url,
    cover       = excluded.cover
WHERE excluded.create_time != videos.create_time
    OR excluded.title != videos.title
    OR excluded.share_url != videos.share_url
    OR excluded.cover != videos.cover;
"""

UPSERT_STATE = """
INSERT INTO state (blogger_id, last_seen_video_id, last_seen_create_time, last_checked_at, last_success_at)
VALUES (?, ?, ?, ?, ?)
ON CONFLICT(blogger_id) DO UPDATE SET
    last_seen_video_id    = excluded.last_seen_video_id,
    last_seen_create_time = excluded.last_seen_create_time,
    last_checked_at       = excluded.last_checked_at,
    last_success_at       = excluded.last_success_at;
"""


# ---------------------------------------------------------------------------
# SQLiteStore
# ---------------------------------------------------------------------------

class SQLiteStore:
    """All-in-one store: bloggers, videos, and runtime state in SQLite."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._init_db()

    # --- private ------------------------------------------------------------

    def _init_db(self) -> None:
        with _conn(self.db_path) as conn:
            conn.executescript(INIT_SQL)
            # Migrate: add description column for older databases
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(bloggers)")]
            if "description" not in cols:
                conn.execute("ALTER TABLE bloggers ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            # Migrate: add extract_fail_count column for older databases
            video_cols = [r["name"] for r in conn.execute("PRAGMA table_info(videos)")]
            if "extract_fail_count" not in video_cols:
                conn.execute(
                    "ALTER TABLE videos ADD COLUMN extract_fail_count INTEGER NOT NULL DEFAULT 0"
                )

    def _row_to_blogger(self, row: sqlite3.Row) -> BloggerRecord:
        tags_raw = row["tags"]
        tags: list[str] = []
        try:
            tags = json.loads(tags_raw) if tags_raw else []
        except (json.JSONDecodeError, TypeError):
            pass
        return BloggerRecord(
            blogger_id=row["blogger_id"],
            alias=row["alias"],
            source_ref=row["source_ref"],
            enabled=bool(row["enabled"]),
            tags=tags,
            description=row["description"] if "description" in row.keys() else "",
            added_at=row["added_at"] or "",
            updated_at=row["updated_at"] or "",
        )

    def _row_to_video(self, row: sqlite3.Row) -> VideoRecord:
        return VideoRecord(
            video_id=row["video_id"],
            title=row["title"],
            create_time=row["create_time"],
            share_url=row["share_url"],
            cover=row["cover"],
        )

    # --- blogger -------------------------------------------------------------

    def blogger_add(
        self,
        *,
        blogger_id: str,
        alias: str,
        source_ref: str,
        tags: list[str] | None = None,
        description: str = "",
    ) -> BloggerRecord:
        """Add a new blogger. Raises MonitorError on duplicate alias/id."""
        with _conn(self.db_path) as conn:
            # check duplicate
            cur = conn.execute(
                "SELECT 1 FROM bloggers WHERE alias = ? OR blogger_id = ?",
                (alias, blogger_id),
            )
            if cur.fetchone():
                existing = conn.execute(
                    "SELECT alias, blogger_id FROM bloggers WHERE alias = ? OR blogger_id = ?",
                    (alias, blogger_id),
                ).fetchone()
                if existing["alias"] == alias:
                    raise MonitorError("duplicate_alias", f"Alias already exists: {alias}")
                raise MonitorError("duplicate_blogger", f"Blogger already exists: {blogger_id}")

            now = _now_iso()
            tags_json = json.dumps(tags or [], ensure_ascii=False)
            conn.execute(
                UPSERT_BLOGGER,
                (blogger_id, alias, source_ref, 1, tags_json, description, now, now),
            )
            return BloggerRecord(
                blogger_id=blogger_id,
                alias=alias,
                source_ref=source_ref,
                enabled=True,
                tags=tags or [],
                description=description,
                added_at=now,
                updated_at=now,
            )

    def blogger_list(self, *, enabled_only: bool = False) -> list[BloggerRecord]:
        sql = "SELECT * FROM bloggers" + (" WHERE enabled = 1" if enabled_only else "")
        with _conn(self.db_path) as conn:
            rows = conn.execute(sql).fetchall()
            return [self._row_to_blogger(r) for r in rows]

    def blogger_find(self, key: str) -> BloggerRecord | None:
        with _conn(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM bloggers WHERE blogger_id = ? OR alias = ? OR source_ref = ?",
                (key, key, key),
            ).fetchone()
            return self._row_to_blogger(row) if row else None

    def resolve_many(
        self, keys: list[str] | None = None, *, enabled_only: bool = False
    ) -> tuple[list[BloggerRecord], list[str]]:
        """Resolve multiple blogger keys; return (matched, missing)."""
        records = self.blogger_list(enabled_only=enabled_only)
        if not keys:
            return records, []
        selected: list[BloggerRecord] = []
        missing: list[str] = []
        for key in keys:
            record = next(
                (r for r in records if key in {r.alias, r.blogger_id, r.source_ref}),
                None,
            )
            if record is None:
                missing.append(key)
            else:
                selected.append(record)
        return selected, missing

    def blogger_remove(self, key: str) -> BloggerRecord:
        """Remove a blogger and all their videos (CASCADE)."""
        record = self.blogger_find(key)
        if record is None:
            raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
        with _conn(self.db_path) as conn:
            conn.execute("DELETE FROM bloggers WHERE blogger_id = ?", (record.blogger_id,))
        return record

    def blogger_update(
        self,
        blogger_id: str,
        *,
        alias: str | None = None,
        tags: list[str] | None = None,
        enabled: bool | None = None,
        description: str | None = None,
    ) -> BloggerRecord:
        """Partially update a blogger and return the persisted record."""
        with _conn(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM bloggers WHERE blogger_id = ?", (blogger_id,)
            ).fetchone()
            if row is None:
                raise MonitorError(
                    "blogger_not_found", f"Blogger not found: {blogger_id}"
                )

            next_alias = row["alias"] if alias is None else alias
            if next_alias != row["alias"]:
                duplicate = conn.execute(
                    "SELECT 1 FROM bloggers WHERE alias = ? AND blogger_id != ?",
                    (next_alias, blogger_id),
                ).fetchone()
                if duplicate is not None:
                    raise MonitorError(
                        "duplicate_alias", f"Alias already exists: {next_alias}"
                    )

            if tags is None:
                next_tags_json = row["tags"]
            else:
                if not isinstance(tags, list) or not all(
                    isinstance(tag, str) for tag in tags
                ):
                    raise MonitorError(
                        "invalid_tags", "Tags must be provided as an array of strings"
                    )
                next_tags_json = json.dumps(
                    tags, ensure_ascii=False, separators=(",", ":")
                )
            next_enabled = row["enabled"] if enabled is None else int(enabled)
            next_description = row["description"] if description is None else description
            now = _now_iso()
            try:
                conn.execute(
                    """
                    UPDATE bloggers
                    SET alias = ?, tags = ?, enabled = ?, description = ?, updated_at = ?
                    WHERE blogger_id = ?
                    """,
                    (
                        next_alias,
                        next_tags_json,
                        next_enabled,
                        next_description,
                        now,
                        blogger_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise MonitorError(
                    "duplicate_alias", f"Alias already exists: {next_alias}"
                ) from exc
            updated = conn.execute(
                "SELECT * FROM bloggers WHERE blogger_id = ?", (blogger_id,)
            ).fetchone()
            return self._row_to_blogger(updated)

    def blogger_set_enabled(self, key: str, enabled: bool) -> BloggerRecord:
        record = self.blogger_find(key)
        if record is None:
            raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
        now = _now_iso()
        with _conn(self.db_path) as conn:
            conn.execute(
                "UPDATE bloggers SET enabled = ?, updated_at = ? WHERE blogger_id = ?",
                (int(enabled), now, record.blogger_id),
            )
        record.enabled = enabled
        record.updated_at = now
        return record

    def blogger_export(self) -> list[dict[str, Any]]:
        with _conn(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM bloggers").fetchall()
            return [self._row_to_blogger(r).to_dict() for r in rows]

    def blogger_import_batch(
        self, items: list[dict[str, Any]], *, replace: bool = False
    ) -> dict[str, int]:
        """Import a batch of bloggers. Returns {imported, skipped}."""
        if replace:
            with _conn(self.db_path) as conn:
                conn.execute("DELETE FROM bloggers")
        imported = 0
        skipped = 0
        now = _now_iso()
        with _conn(self.db_path) as conn:
            for item in items:
                blogger_id = str(item["blogger_id"])
                alias = str(item["alias"])
                source_ref = str(item["source_ref"])
                tags = item.get("tags", [])
                enabled = bool(item.get("enabled", True))
                tags_json = json.dumps(tags, ensure_ascii=False)
                description = str(item.get("description", ""))
                try:
                    conn.execute(
                        UPSERT_BLOGGER,
                        (blogger_id, alias, source_ref, int(enabled), tags_json, description, now, now),
                    )
                    imported += 1
                except sqlite3.IntegrityError:
                    skipped += 1
        return {"imported": imported, "skipped": skipped}

    # --- videos -------------------------------------------------------------

    def video_upsert(self, blogger_id: str, video: VideoRecord) -> None:
        """Insert or replace a video record."""
        with _conn(self.db_path) as conn:
            conn.execute(
                UPSERT_VIDEO,
                (
                    video.video_id,
                    blogger_id,
                    video.title,
                    video.create_time,
                    video.share_url,
                    video.cover,
                    0,
                    "",
                ),
            )

    def video_upsert_batch(self, blogger_id: str, videos: list[VideoRecord]) -> int:
        """Insert/replace many videos. Returns count of rows affected."""
        count = 0
        with _conn(self.db_path) as conn:
            for video in videos:
                # Validate create_time is a non-negative integer
                create_time = video.create_time
                if not isinstance(create_time, int) or isinstance(create_time, bool) or create_time < 0:
                    create_time = 0
                conn.execute(
                    UPSERT_VIDEO,
                    (
                        video.video_id,
                        blogger_id,
                        video.title,
                        create_time,
                        video.share_url,
                        video.cover,
                        0,
                        "",
                    ),
                )
                count += 1
        return count

    def video_mark_processed(self, video_id: str) -> None:
        """Mark a video as processed (content extracted locally)."""
        now = _now_iso()
        with _conn(self.db_path) as conn:
            conn.execute(
                "UPDATE videos SET processed = 1, processed_at = ? WHERE video_id = ?",
                (now, video_id),
            )

    def video_increment_extract_fail(self, video_id: str) -> int:
        """Increment a video's extraction failure counter; returns the new count.

        Used to stop retrying videos that keep failing (e.g. anti-crawl),
        so repeated extraction attempts do not burn tokens forever.
        """
        with _conn(self.db_path) as conn:
            conn.execute(
                "UPDATE videos SET extract_fail_count = extract_fail_count + 1 WHERE video_id = ?",
                (video_id,),
            )
            row = conn.execute(
                "SELECT extract_fail_count FROM videos WHERE video_id = ?",
                (video_id,),
            ).fetchone()
            return int(row["extract_fail_count"]) if row else 0

    def video_reset_extract_fail(self, video_id: str) -> None:
        """Reset a video's extraction failure counter (on success)."""
        with _conn(self.db_path) as conn:
            conn.execute(
                "UPDATE videos SET extract_fail_count = 0 WHERE video_id = ?",
                (video_id,),
            )

    def video_init_extract_fail_counts(self, extracted_dir: Path) -> int:
        """Backfill extract_fail_count=1 for videos whose on-disk metadata
        shows a previously failed extraction (parse/transcribe error).

        Runs once during migration so historical failures are counted toward
        the retry limit instead of silently resetting to zero.
        """
        extracted_dir = Path(extracted_dir)
        touched = 0
        if not extracted_dir.is_dir():
            return touched
        with _conn(self.db_path) as conn:
            for entry in extracted_dir.iterdir():
                if not entry.is_dir():
                    continue
                metadata_path = entry / "metadata.json"
                if not metadata_path.exists():
                    continue
                if not self._metadata_is_success(metadata_path):
                    cur = conn.execute(
                        "UPDATE videos SET extract_fail_count = MAX(extract_fail_count, 1) "
                        "WHERE video_id = ? AND processed = 0",
                        (entry.name,),
                    )
                    touched += cur.rowcount
        return touched

    @staticmethod
    def _metadata_is_success(metadata_path: Path) -> bool:
        """A metadata.json represents a successful extraction only when the
        parse step succeeded and transcription did not error out."""
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return False
        parse_status = metadata.get("parse", {}).get("status")
        transcribe_status = metadata.get("transcribe", {}).get("status")
        return parse_status == "success" and transcribe_status != "error"

    def reconcile_processed(self, extracted_dir: Path) -> dict[str, int]:
        """Sync processed flags with actual extracted files on disk.

        Videos marked processed without local metadata are unmarked;
        videos with successful local metadata but no flag are marked.

        Note: only *successful* extractions (parse ok + transcribe not error)
        are marked processed. Failed attempts (anti-crawl / broken source) keep
        processed=0 so the extract_fail_count retry-limit logic can count them,
        instead of being silently treated as done.
        """
        extracted_dir = Path(extracted_dir)
        disk_any: set[str] = set()       # any metadata.json exists on disk
        disk_success: set[str] = set()   # metadata.json is a successful extraction
        if extracted_dir.is_dir():
            for entry in extracted_dir.iterdir():
                if not entry.is_dir():
                    continue
                metadata_path = entry / "metadata.json"
                if not metadata_path.exists():
                    continue
                disk_any.add(entry.name)
                if self._metadata_is_success(metadata_path):
                    disk_success.add(entry.name)
        with _conn(self.db_path) as conn:
            db_processed = {
                row[0]
                for row in conn.execute(
                    "SELECT video_id FROM videos WHERE processed = 1"
                ).fetchall()
            }
            all_video_ids = {
                row[0]
                for row in conn.execute("SELECT video_id FROM videos").fetchall()
            }
            # Unmark only when there is no on-disk metadata at all; failed
            # attempts keep a metadata.json and must not be resurrected into
            # the extraction queue (their fail counter already reached the cap).
            to_unmark = db_processed - disk_any
            to_mark = (disk_success & all_video_ids) - db_processed
            now = _now_iso()
            for video_id in to_unmark:
                conn.execute(
                    "UPDATE videos SET processed = 0, processed_at = '' WHERE video_id = ?",
                    (video_id,),
                )
            for video_id in to_mark:
                conn.execute(
                    "UPDATE videos SET processed = 1, processed_at = ? WHERE video_id = ?",
                    (now, video_id),
                )
        return {"unmarked": len(to_unmark), "marked": len(to_mark)}

    def video_get(self, video_id: str) -> dict[str, Any] | None:
        """Return a single video record as dict, or None."""
        with _conn(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM videos WHERE video_id = ?", (video_id,)
            ).fetchone()
            if row is None:
                return None
            return self._row_to_video(row).to_dict()

    def videos_by_blogger(
        self,
        blogger_id: str,
        *,
        since_timestamp: int | None = None,
        limit: int | None = None,
    ) -> list[VideoRecord]:
        """Fetch videos for a blogger, optionally filtered by create_time >= since_timestamp."""
        sql = "SELECT * FROM videos WHERE blogger_id = ?"
        params: list[Any] = [blogger_id]
        if since_timestamp is not None:
            sql += " AND create_time >= ?"
            params.append(since_timestamp)
        sql += " ORDER BY create_time DESC"
        if limit:
            sql += f" LIMIT {limit}"
        with _conn(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_video(r) for r in rows]

    def videos_in_range(
        self,
        start_timestamp: int,
        end_timestamp: int,
        *,
        blogger_ids: list[str] | None = None,
    ) -> list[VideoRecord]:
        """Fetch all videos published between start (inclusive) and end (exclusive)."""
        sql = "SELECT * FROM videos WHERE create_time >= ? AND create_time < ?"
        params: list[Any] = [start_timestamp, end_timestamp]
        if blogger_ids:
            placeholders = ",".join("?" * len(blogger_ids))
            sql += f" AND blogger_id IN ({placeholders})"
            params.extend(blogger_ids)
        sql += " ORDER BY create_time DESC"
        with _conn(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_video(r) for r in rows]

    def unprocessed_videos(
        self,
        *,
        blogger_ids: list[str] | None = None,
        since_timestamp: int | None = None,
        limit: int | None = None,
        max_fail_count: int = 3,
    ) -> list[dict[str, Any]]:
        """Return unprocessed videos with blogger alias, for content extraction.

        Videos whose extract_fail_count has reached max_fail_count are excluded
        so persistently failing videos (anti-crawl, broken source) stop being
        re-attempted every run, saving tokens.
        """
        sql = """
            SELECT v.*, b.alias, b.tags
            FROM videos v
            JOIN bloggers b ON v.blogger_id = b.blogger_id
            WHERE v.processed = 0
              AND v.extract_fail_count < ?
        """
        params: list[Any] = [max_fail_count]
        if since_timestamp is not None:
            sql += " AND v.create_time >= ?"
            params.append(since_timestamp)
        if blogger_ids:
            placeholders = ",".join("?" * len(blogger_ids))
            sql += f" AND v.blogger_id IN ({placeholders})"
            params.extend(blogger_ids)
        sql += " ORDER BY v.create_time DESC"
        if limit is not None and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)
        with _conn(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
            return [
                {
                    **self._row_to_video(r).to_dict(),
                    "alias": r["alias"],
                    "tags": json.loads(r["tags"]) if r["tags"] else [],
                }
                for r in rows
            ]

    # --- state --------------------------------------------------------------

    def state_get(self, blogger_id: str) -> dict[str, Any]:
        with _conn(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM state WHERE blogger_id = ?", (blogger_id,)
            ).fetchone()
            if row is None:
                return {}
            return {
                "last_seen_video_id": row["last_seen_video_id"],
                "last_seen_create_time": row["last_seen_create_time"],
                "last_checked_at": row["last_checked_at"],
                "last_success_at": row["last_success_at"],
            }

    def state_list_all(self) -> dict[str, dict[str, Any]]:
        with _conn(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM state").fetchall()
            return {
                r["blogger_id"]: {
                    "last_seen_video_id": r["last_seen_video_id"],
                    "last_seen_create_time": r["last_seen_create_time"],
                    "last_checked_at": r["last_checked_at"],
                    "last_success_at": r["last_success_at"],
                }
                for r in rows
            }

    def state_update_latest(
        self, blogger_id: str, latest_video: VideoRecord, *, dry_run: bool = False
    ) -> dict[str, Any]:
        previous = self.state_get(blogger_id)
        current = {
            "last_seen_video_id": latest_video.video_id,
            "last_seen_create_time": latest_video.create_time,
            "last_checked_at": _now_iso(),
            "last_success_at": _now_iso(),
        }
        if not dry_run:
            with _conn(self.db_path) as conn:
                conn.execute(UPSERT_STATE, (blogger_id, current["last_seen_video_id"],
                                           current["last_seen_create_time"],
                                           current["last_checked_at"],
                                           current["last_success_at"]))
        return {
            "previous_last_seen_video_id": previous.get("last_seen_video_id"),
            "current_last_seen_video_id": latest_video.video_id,
            "updated": not dry_run and previous.get("last_seen_video_id") != latest_video.video_id,
        }

    def state_clear(self, blogger_id: str | None = None) -> None:
        with _conn(self.db_path) as conn:
            if blogger_id is None:
                conn.execute("DELETE FROM state")
            else:
                conn.execute("DELETE FROM state WHERE blogger_id = ?", (blogger_id,))

    # --- analytics ---------------------------------------------------------

    def stats(self) -> dict[str, Any]:
        """Return aggregate statistics."""
        with _conn(self.db_path) as conn:
            blogger_count = conn.execute("SELECT COUNT(*) FROM bloggers").fetchone()[0]
            enabled_count = conn.execute("SELECT COUNT(*) FROM bloggers WHERE enabled = 1").fetchone()[0]
            video_count = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]
            processed_count = conn.execute("SELECT COUNT(*) FROM videos WHERE processed = 1").fetchone()[0]
            state_count = conn.execute("SELECT COUNT(*) FROM state").fetchone()[0]
        return {
            "total_bloggers": blogger_count,
            "enabled_bloggers": enabled_count,
            "total_videos": video_count,
            "processed_videos": processed_count,
            "tracked_states": state_count,
        }
