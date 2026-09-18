#!/usr/bin/env python3

"""Injected SQLite query boundary for the local dashboard."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from scripts.errors import MonitorError


_SHANGHAI = ZoneInfo("Asia/Shanghai")
_REQUIRED_CORE_COLUMNS = {
    "bloggers": frozenset(
        {
            "blogger_id",
            "alias",
            "source_ref",
            "enabled",
            "tags",
            "added_at",
            "updated_at",
        }
    ),
    "videos": frozenset(
        {
            "video_id",
            "blogger_id",
            "title",
            "create_time",
            "share_url",
            "cover",
            "processed",
            "processed_at",
        }
    ),
    "state": frozenset(
        {
            "blogger_id",
            "last_seen_video_id",
            "last_seen_create_time",
            "last_checked_at",
            "last_success_at",
        }
    ),
}
_CORE_TABLES = frozenset(_REQUIRED_CORE_COLUMNS)
_TABLE_INFO_QUERIES = {
    "bloggers": "PRAGMA table_info(bloggers)",
    "videos": "PRAGMA table_info(videos)",
    "state": "PRAGMA table_info(state)",
}


def _decode_tags(value: object) -> list[str]:
    if not isinstance(value, str) or not value:
        return []
    try:
        decoded = json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(decoded, list) or not all(isinstance(tag, str) for tag in decoded):
        return []
    return decoded


def _decode_create_time(value: object, video_id: str) -> tuple[int, datetime] | None:
    """Decode create_time; return None for invalid values instead of crashing."""
    if not isinstance(value, int) or isinstance(value, bool):
        import logging
        logging.getLogger(__name__).warning(
            "Skipping invalid create_time for video %s: %r", video_id, value
        )
        return None
    try:
        created_at = datetime.fromtimestamp(value, tz=_SHANGHAI)
    except (OSError, OverflowError, ValueError):
        import logging
        logging.getLogger(__name__).warning(
            "Skipping unparseable create_time for video %s: %r", video_id, value
        )
        return None
    return value, created_at


def _decode_flag(
    value: object,
    *,
    field: str,
    entity_kind: str,
    entity_id: str,
) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value in ("0", "1"):
        return value == "1"
    raise MonitorError(
        "invalid_stored_data",
        f"Invalid {field} flag for {entity_kind} {entity_id}",
    )


class DashboardDatabase:
    """Provide dashboard schema and read access for one injected database."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        """Open a row-producing connection with relational checks enabled."""
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    def ensure_schema(self) -> None:
        """Validate that the injected database has the core store schema."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = ? AND name IN (?, ?, ?)
                """,
                ("table", *_CORE_TABLES),
            ).fetchall()
            present_tables = {row["name"] for row in rows}
            missing_tables = sorted(_CORE_TABLES - present_tables)
            incompatible_tables: list[str] = []
            if not missing_tables:
                for table_name in sorted(_REQUIRED_CORE_COLUMNS):
                    column_rows = connection.execute(
                        _TABLE_INFO_QUERIES[table_name]
                    ).fetchall()
                    present_columns = {row["name"] for row in column_rows}
                    missing_columns = sorted(
                        _REQUIRED_CORE_COLUMNS[table_name] - present_columns
                    )
                    if missing_columns:
                        incompatible_tables.append(
                            f"{table_name} missing columns: "
                            f"{', '.join(missing_columns)}"
                        )
        if missing_tables:
            raise MonitorError(
                "invalid_schema",
                f"Missing core database tables: {', '.join(missing_tables)}",
            )
        if incompatible_tables:
            raise MonitorError(
                "invalid_schema",
                "Incompatible core database schema: "
                + "; ".join(incompatible_tables),
            )

    def day_bounds(self, date_str: str) -> tuple[int, int]:
        """Return Asia/Shanghai midnight bounds with an exclusive end."""
        try:
            start = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=_SHANGHAI)
        except (TypeError, ValueError):
            raise MonitorError(
                "invalid_date", f"Date must use YYYY-MM-DD: {date_str}"
            ) from None
        if start.strftime("%Y-%m-%d") != date_str:
            raise MonitorError(
                "invalid_date", f"Date must use YYYY-MM-DD: {date_str}"
            )
        end = start + timedelta(days=1)
        return int(start.timestamp()), int(end.timestamp())

    def list_bloggers(self) -> list[dict[str, object]]:
        """Return bloggers ordered by alias, including their video counts."""
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT b.blogger_id, b.alias, b.source_ref, b.enabled, b.tags,
                       b.added_at, b.updated_at, COUNT(v.video_id) AS video_count
                FROM bloggers AS b
                LEFT JOIN videos AS v ON v.blogger_id = b.blogger_id
                GROUP BY b.blogger_id
                ORDER BY b.alias COLLATE NOCASE, b.blogger_id
                """
            ).fetchall()
        return [
            {
                "blogger_id": row["blogger_id"],
                "alias": row["alias"],
                "source_ref": row["source_ref"],
                "enabled": _decode_flag(
                    row["enabled"],
                    field="enabled",
                    entity_kind="blogger",
                    entity_id=row["blogger_id"],
                ),
                "tags": _decode_tags(row["tags"]),
                "added_at": row["added_at"],
                "updated_at": row["updated_at"],
                "video_count": row["video_count"],
            }
            for row in rows
        ]

    def get_blogger(self, blogger_id: str) -> dict[str, object] | None:
        """Return one blogger detail by stable identifier."""
        with closing(self.connect()) as connection:
            row = connection.execute(
                """
                SELECT b.blogger_id, b.alias, b.source_ref, b.enabled, b.tags,
                       b.description, b.added_at, b.updated_at, COUNT(v.video_id) AS video_count,
                       SUM(CASE WHEN v.processed = 1 THEN 1 ELSE 0 END) AS processed_count
                FROM bloggers AS b
                LEFT JOIN videos AS v ON v.blogger_id = b.blogger_id
                WHERE b.blogger_id = ?
                GROUP BY b.blogger_id
                """,
                (blogger_id,),
            ).fetchone()
        if row is None:
            return None
        video_count = row["video_count"] or 0
        processed_count = row["processed_count"] or 0
        return {
            "blogger_id": row["blogger_id"],
            "alias": row["alias"],
            "source_ref": row["source_ref"],
            "enabled": _decode_flag(
                row["enabled"],
                field="enabled",
                entity_kind="blogger",
                entity_id=row["blogger_id"],
            ),
            "tags": _decode_tags(row["tags"]),
            "description": row["description"] or "",
            "added_at": row["added_at"],
            "updated_at": row["updated_at"],
            "video_count": video_count,
            "processed_count": processed_count,
            "unprocessed_count": video_count - processed_count,
            "home_url": f"https://www.douyin.com/user/{row['blogger_id']}",
        }

    def list_videos(
        self,
        *,
        blogger_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        tag: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, object]:
        """Return a deterministic page of videos with blogger metadata."""
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise MonitorError("invalid_limit", "Video limit must be a positive integer")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise MonitorError("invalid_offset", "Video offset must be a non-negative integer")
        effective_limit = min(limit, 500)
        conditions: list[str] = []
        parameters: list[Any] = []
        if blogger_id:
            conditions.append("v.blogger_id = ?")
            parameters.append(blogger_id)
        if start_date:
            start_timestamp, _ = self.day_bounds(start_date)
            conditions.append("v.create_time >= ?")
            parameters.append(start_timestamp)
        if end_date:
            _, end_timestamp = self.day_bounds(end_date)
            conditions.append("v.create_time < ?")
            parameters.append(end_timestamp)
        if tag:
            conditions.append(
                """
                EXISTS (
                    SELECT 1
                    FROM json_each(
                        CASE WHEN json_valid(b.tags) THEN b.tags ELSE '[]' END
                    )
                    WHERE json_each.type = 'text' AND json_each.value = ?
                )
                """
            )
            parameters.append(tag)
        where_clause = ""
        if conditions:
            where_clause = " WHERE " + " AND ".join(conditions)

        with closing(self.connect()) as connection:
            total = connection.execute(
                """
                SELECT COUNT(*)
                FROM videos AS v
                JOIN bloggers AS b ON b.blogger_id = v.blogger_id
                """
                + where_clause,
                parameters,
            ).fetchone()[0]
            rows = connection.execute(
                """
                SELECT v.video_id, v.blogger_id, v.title, v.create_time,
                       v.share_url, v.cover, v.processed, v.processed_at,
                       b.alias AS blogger_alias, b.tags AS blogger_tags
                FROM videos AS v
                JOIN bloggers AS b ON b.blogger_id = v.blogger_id
                """
                + where_clause
                + """
                ORDER BY v.create_time DESC, v.video_id
                LIMIT ? OFFSET ?
                """,
                (*parameters, effective_limit, offset),
            ).fetchall()

        videos: list[dict[str, object]] = []
        for row in rows:
            decoded = _decode_create_time(row["create_time"], row["video_id"])
            if decoded is None:
                continue
            create_time, created_at = decoded
            videos.append(
                {
                    "video_id": row["video_id"],
                    "blogger_id": row["blogger_id"],
                    "blogger_alias": row["blogger_alias"],
                    "title": row["title"],
                    "create_time": create_time,
                    "create_time_str": created_at.strftime("%Y-%m-%d %H:%M"),
                    "create_date": created_at.strftime("%Y-%m-%d"),
                    "share_url": row["share_url"],
                    "cover": row["cover"],
                    "processed": _decode_flag(
                        row["processed"],
                        field="processed",
                        entity_kind="video",
                        entity_id=row["video_id"],
                    ),
                    "processed_at": row["processed_at"],
                    "blogger_tags": _decode_tags(row["blogger_tags"]),
                }
            )
        return {
            "videos": videos,
            "total": total,
            "limit": effective_limit,
            "offset": offset,
        }

    def list_recent_videos(
        self,
        *,
        hours: int = 24,
        now_timestamp: int | None = None,
        blogger_id: str | None = None,
        tag: str | None = None,
        limit: int = 200,
    ) -> dict[str, object]:
        """Return videos inside a rolling Unix-time window.

        Unlike ``list_videos`` date filters, this method is anchored to the
        current instant so 24 hours means exactly the last 86,400 seconds.
        ``now_timestamp`` is injectable to keep API and unit tests deterministic.
        """
        if hours not in (24, 48, 72):
            raise MonitorError("invalid_hours", "Summary hours must be one of 24, 48, or 72")
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise MonitorError("invalid_limit", "Video limit must be a positive integer")
        if now_timestamp is None:
            now_timestamp = int(datetime.now(tz=_SHANGHAI).timestamp())
        if not isinstance(now_timestamp, int) or isinstance(now_timestamp, bool):
            raise MonitorError("invalid_timestamp", "Summary timestamp must be an integer")
        start_time = now_timestamp - hours * 3600
        end_time = now_timestamp
        effective_limit = min(limit, 500)
        conditions = ["v.create_time >= ?", "v.create_time < ?"]
        parameters: list[Any] = [start_time, end_time]
        if blogger_id:
            conditions.append("v.blogger_id = ?")
            parameters.append(blogger_id)
        if tag:
            conditions.append(
                """
                EXISTS (
                    SELECT 1
                    FROM json_each(
                        CASE WHEN json_valid(b.tags) THEN b.tags ELSE '[]' END
                    )
                    WHERE json_each.type = 'text' AND json_each.value = ?
                )
                """
            )
            parameters.append(tag)
        where_clause = " WHERE " + " AND ".join(conditions)
        with closing(self.connect()) as connection:
            rows = connection.execute(
                """
                SELECT v.video_id, v.blogger_id, v.title, v.create_time,
                       v.share_url, v.cover, v.processed, v.processed_at,
                       b.alias AS blogger_alias, b.tags AS blogger_tags
                FROM videos AS v
                JOIN bloggers AS b ON b.blogger_id = v.blogger_id
                """
                + where_clause
                + """
                ORDER BY v.create_time DESC, v.video_id
                LIMIT ?
                """,
                (*parameters, effective_limit),
            ).fetchall()
        videos: list[dict[str, object]] = []
        for row in rows:
            decoded = _decode_create_time(row["create_time"], row["video_id"])
            if decoded is None:
                continue
            create_time, created_at = decoded
            videos.append(
                {
                    "video_id": row["video_id"],
                    "blogger_id": row["blogger_id"],
                    "blogger_alias": row["blogger_alias"],
                    "title": row["title"],
                    "create_time": create_time,
                    "create_time_str": created_at.strftime("%Y-%m-%d %H:%M"),
                    "create_date": created_at.strftime("%Y-%m-%d"),
                    "share_url": row["share_url"],
                    "cover": row["cover"],
                    "processed": _decode_flag(
                        row["processed"],
                        field="processed",
                        entity_kind="video",
                        entity_id=row["video_id"],
                    ),
                    "processed_at": row["processed_at"],
                    "blogger_tags": _decode_tags(row["blogger_tags"]),
                }
            )
        return {
            "videos": videos,
            "total": len(videos),
            "limit": effective_limit,
            "start_time": start_time,
            "end_time": end_time,
        }

    def get_stats(self, *, now_timestamp: int | None = None) -> dict[str, object]:
        """Return dashboard aggregates and seven-day activity statistics."""
        if now_timestamp is None:
            now_timestamp = int(datetime.now(tz=_SHANGHAI).timestamp())
        recent_threshold = now_timestamp - 7 * 86_400

        with closing(self.connect()) as connection:
            total_bloggers = connection.execute(
                "SELECT COUNT(*) FROM bloggers"
            ).fetchone()[0]
            enabled_bloggers = connection.execute(
                "SELECT COUNT(*) FROM bloggers WHERE enabled = ?", (1,)
            ).fetchone()[0]
            total_videos = connection.execute(
                "SELECT COUNT(*) FROM videos"
            ).fetchone()[0]
            processed_videos = connection.execute(
                "SELECT COUNT(*) FROM videos WHERE processed = ?", (1,)
            ).fetchone()[0]
            recent_videos = connection.execute(
                "SELECT COUNT(*) FROM videos WHERE create_time >= ?",
                (recent_threshold,),
            ).fetchone()[0]
            blogger_rows = connection.execute(
                """
                SELECT b.blogger_id, b.alias, b.tags,
                       COUNT(v.video_id) AS video_count
                FROM bloggers AS b
                LEFT JOIN videos AS v ON v.blogger_id = b.blogger_id
                GROUP BY b.blogger_id
                ORDER BY video_count DESC, b.alias COLLATE NOCASE, b.blogger_id
                """
            ).fetchall()

        tag_counts: dict[str, int] = {}
        blogger_stats: list[dict[str, object]] = []
        for row in blogger_rows:
            tags = _decode_tags(row["tags"])
            video_count = row["video_count"]
            blogger_stats.append(
                {
                    "alias": row["alias"],
                    "blogger_id": row["blogger_id"],
                    "video_count": video_count,
                    "tags": tags,
                }
            )
            for tag in tags:
                tag_counts[tag] = tag_counts.get(tag, 0) + video_count

        tag_stats = [
            {"tag": tag, "video_count": video_count}
            for tag, video_count in sorted(
                tag_counts.items(), key=lambda item: (-item[1], item[0])
            )
        ]
        return {
            "total_bloggers": total_bloggers,
            "enabled_bloggers": enabled_bloggers,
            "total_videos": total_videos,
            "processed_videos": processed_videos,
            "recent_videos": recent_videos,
            "blogger_stats": blogger_stats,
            "tag_stats": tag_stats,
        }
