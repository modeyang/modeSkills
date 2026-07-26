#!/usr/bin/env python3
"""Plan or apply an insert-only merge between two douyin-monitor databases."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


SKILL_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = (
    Path.home() / ".hermes" / "skills" / "media" / "douyin-monitor" / "user-data" / "monitor.db"
)
DEFAULT_DESTINATION = SKILL_ROOT / "user-data" / "monitor.db"

TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "bloggers": (
        "blogger_id",
        "alias",
        "source_ref",
        "enabled",
        "tags",
        "added_at",
        "updated_at",
    ),
    "videos": (
        "video_id",
        "blogger_id",
        "title",
        "create_time",
        "share_url",
        "cover",
        "processed",
        "processed_at",
    ),
    "state": (
        "blogger_id",
        "last_seen_video_id",
        "last_seen_create_time",
        "last_checked_at",
        "last_success_at",
    ),
}
PRIMARY_KEYS = {"bloggers": "blogger_id", "videos": "video_id", "state": "blogger_id"}


class SyncError(RuntimeError):
    """Base error for a controlled synchronization failure."""


class SchemaValidationError(SyncError):
    """Raised when a source or destination is not a compatible monitor database."""


def _readonly_connection(path: Path) -> sqlite3.Connection:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise SyncError(f"Database does not exist: {resolved}")
    connection = sqlite3.connect(f"{resolved.as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def _writable_connection(path: Path) -> sqlite3.Connection:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise SyncError(f"Database does not exist: {resolved}")
    connection = sqlite3.connect(resolved, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _validate_connection_schema(connection: sqlite3.Connection, path: Path) -> None:
    errors: list[str] = []
    for table, required_columns in TABLE_COLUMNS.items():
        exists = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
        ).fetchone()
        if exists is None:
            errors.append(f"missing table {table}")
            continue

        column_rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        columns = {str(row["name"]): row for row in column_rows}
        missing = [column for column in required_columns if column not in columns]
        if missing:
            errors.append(f"table {table} missing columns: {', '.join(missing)}")
            continue

        primary_key = PRIMARY_KEYS[table]
        if int(columns[primary_key]["pk"]) != 1:
            errors.append(f"table {table} must use {primary_key} as its primary key")

    if errors:
        joined = "; ".join(errors)
        raise SchemaValidationError(f"Invalid monitor schema in {path}: {joined}")


def validate_schema(path: Path) -> None:
    """Validate the required merge schema without modifying the database."""
    with closing(_readonly_connection(path)) as connection:
        _validate_connection_schema(connection, path)


def _read_snapshot(connection: sqlite3.Connection) -> dict[str, dict[str, dict[str, Any]]]:
    snapshot: dict[str, dict[str, dict[str, Any]]] = {}
    for table, columns in TABLE_COLUMNS.items():
        selected = ", ".join(columns)
        key = PRIMARY_KEYS[table]
        rows = connection.execute(f"SELECT {selected} FROM {table}").fetchall()
        snapshot[table] = {str(row[key]): dict(row) for row in rows}
    return snapshot


def _normalize_tags(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return value


def _normalized_row(table: str, row: dict[str, Any]) -> dict[str, Any]:
    normalized = {column: row[column] for column in TABLE_COLUMNS[table]}
    if table == "bloggers":
        normalized["enabled"] = int(bool(normalized["enabled"]))
        normalized["tags"] = _normalize_tags(normalized["tags"])
    elif table == "videos":
        normalized["processed"] = int(bool(normalized["processed"]))
    return normalized


def _table_counts(
    source_rows: dict[str, dict[str, Any]], destination_rows: dict[str, dict[str, Any]]
) -> dict[str, int]:
    source_keys = set(source_rows)
    destination_keys = set(destination_rows)
    return {
        "source_total": len(source_keys),
        "destination_total": len(destination_keys),
        "source_only": len(source_keys - destination_keys),
        "destination_only": len(destination_keys - source_keys),
        "shared": len(source_keys & destination_keys),
        "pending_inserts": 0,
        "inserted": 0,
        "conflicts": 0,
    }


def _conflict(table: str, key: str, reason: str) -> dict[str, str]:
    return {"table": table, "key": key, "reason": reason}


def _bloggers_by_alias(
    bloggers: dict[str, dict[str, Any]],
) -> dict[str, list[str]]:
    aliases: dict[str, list[str]] = {}
    for blogger_id, row in bloggers.items():
        aliases.setdefault(str(row["alias"]), []).append(blogger_id)
    return {alias: sorted(blogger_ids) for alias, blogger_ids in aliases.items()}


def _resolve_video_owner(
    value: Any,
    *,
    known_blogger_ids: set[str],
    source_bloggers_by_alias: dict[str, list[str]],
) -> tuple[str | None, str | None]:
    owner = "" if value is None else str(value)
    if not owner.strip():
        return None, "empty_owner"
    if owner.casefold() == "unknown":
        return None, "unknown_owner"

    # IDs are authoritative even if the same text happens to be an alias.
    if owner in known_blogger_ids:
        return owner, None

    matching_ids = source_bloggers_by_alias.get(owner, [])
    if len(matching_ids) == 1:
        return matching_ids[0], None
    if len(matching_ids) > 1:
        return None, f"ambiguous_alias:{owner}"
    return None, f"orphan_owner:{owner}"


def _plan_from_snapshots(
    source: dict[str, dict[str, dict[str, Any]]],
    destination: dict[str, dict[str, dict[str, Any]]],
) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    table_reports = {
        table: _table_counts(source[table], destination[table]) for table in TABLE_COLUMNS
    }
    pending: dict[str, list[dict[str, Any]]] = {table: [] for table in TABLE_COLUMNS}
    conflicts: list[dict[str, str]] = []

    for table in ("bloggers", "state"):
        shared_keys = set(source[table]) & set(destination[table])
        for key in sorted(shared_keys):
            if _normalized_row(table, source[table][key]) != _normalized_row(
                table, destination[table][key]
            ):
                conflicts.append(_conflict(table, key, "different_values"))
                table_reports[table]["conflicts"] += 1

    source_bloggers_by_alias = _bloggers_by_alias(source["bloggers"])
    destination_bloggers_by_alias = _bloggers_by_alias(destination["bloggers"])
    insertable_bloggers: set[str] = set()
    source_only_bloggers = set(source["bloggers"]) - set(destination["bloggers"])
    for blogger_id in sorted(source_only_bloggers):
        row = source["bloggers"][blogger_id]
        alias = str(row["alias"])
        source_alias_owners = source_bloggers_by_alias[alias]
        if len(source_alias_owners) > 1:
            conflicts.append(
                _conflict("bloggers", blogger_id, f"ambiguous_source_alias:{alias}")
            )
            table_reports["bloggers"]["conflicts"] += 1
            continue
        destination_alias_owners = destination_bloggers_by_alias.get(alias, [])
        if destination_alias_owners:
            owners = ",".join(destination_alias_owners)
            conflicts.append(_conflict("bloggers", blogger_id, f"alias_owned_by:{owners}"))
            table_reports["bloggers"]["conflicts"] += 1
            continue
        pending["bloggers"].append(row)
        insertable_bloggers.add(blogger_id)

    available_bloggers = set(destination["bloggers"]) | insertable_bloggers
    known_blogger_ids = set(source["bloggers"]) | set(destination["bloggers"])
    destination_video_ids = set(destination["videos"])
    for video_id in sorted(source["videos"]):
        source_row = source["videos"][video_id]
        resolved_owner, owner_error = _resolve_video_owner(
            source_row["blogger_id"],
            known_blogger_ids=known_blogger_ids,
            source_bloggers_by_alias=source_bloggers_by_alias,
        )
        if owner_error is not None:
            conflicts.append(_conflict("videos", video_id, owner_error))
            table_reports["videos"]["conflicts"] += 1
            continue
        if resolved_owner not in available_bloggers:
            conflicts.append(
                _conflict("videos", video_id, f"blogger_unavailable:{resolved_owner}")
            )
            table_reports["videos"]["conflicts"] += 1
            continue

        normalized_source_row = dict(source_row)
        normalized_source_row["blogger_id"] = resolved_owner
        if video_id in destination_video_ids:
            if _normalized_row("videos", normalized_source_row) != _normalized_row(
                "videos", destination["videos"][video_id]
            ):
                conflicts.append(_conflict("videos", video_id, "different_values"))
                table_reports["videos"]["conflicts"] += 1
            continue
        pending["videos"].append(normalized_source_row)

    source_only_states = set(source["state"]) - set(destination["state"])
    for blogger_id in sorted(source_only_states):
        row = source["state"][blogger_id]
        if blogger_id not in available_bloggers:
            conflicts.append(
                _conflict("state", blogger_id, f"blogger_unavailable:{blogger_id}")
            )
            table_reports["state"]["conflicts"] += 1
            continue
        pending["state"].append(row)

    for table, rows in pending.items():
        table_reports[table]["pending_inserts"] = len(rows)

    report: dict[str, Any] = {
        "mode": "plan",
        "tables": table_reports,
        "summary": {
            "pending_inserts": sum(len(rows) for rows in pending.values()),
            "inserted": 0,
            "conflicts": len(conflicts),
        },
        "conflict_details": conflicts,
    }
    return report, pending


def _load_and_validate(path: Path) -> dict[str, dict[str, dict[str, Any]]]:
    with closing(_readonly_connection(path)) as connection:
        connection.execute("BEGIN")
        _validate_connection_schema(connection, path)
        return _read_snapshot(connection)


def _check_distinct_paths(source: Path, destination: Path) -> tuple[Path, Path]:
    source = source.expanduser().resolve()
    destination = destination.expanduser().resolve()
    if source == destination:
        raise SyncError("Source and destination must be different databases")
    return source, destination


def build_merge_plan(source: Path, destination: Path) -> dict[str, Any]:
    """Return an insert-only merge plan, opening both inputs read-only."""
    source, destination = _check_distinct_paths(source, destination)
    source_snapshot = _load_and_validate(source)
    destination_snapshot = _load_and_validate(destination)
    report, _ = _plan_from_snapshots(source_snapshot, destination_snapshot)
    report["source"] = str(source)
    report["destination"] = str(destination)
    return report


def _backup_path(destination: Path) -> Path:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return destination.with_name(f"{destination.stem}.backup-{timestamp}.db")


def _create_backup(locked_connection: sqlite3.Connection, destination: Path) -> Path:
    if not locked_connection.in_transaction:
        raise SyncError("Destination backup requires an active write transaction")
    backup_path = _backup_path(destination)
    try:
        # Python's SQLite backup API cannot copy from the same connection while
        # that connection owns a write transaction. BEGIN IMMEDIATE prevents
        # other writers, so a separate read-only handle sees the exact locked,
        # committed pre-apply state without weakening the write lock.
        with closing(_readonly_connection(destination)) as backup_source:
            with closing(sqlite3.connect(backup_path)) as backup_connection:
                backup_source.backup(backup_connection)
                integrity = backup_connection.execute("PRAGMA integrity_check").fetchone()
                if integrity is None or integrity[0] != "ok":
                    raise SyncError(f"Backup integrity check failed: {backup_path}")
    except Exception:
        backup_path.unlink(missing_ok=True)
        raise
    return backup_path


def _insert_rows(
    connection: sqlite3.Connection, table: str, rows: Iterable[dict[str, Any]]
) -> int:
    columns = TABLE_COLUMNS[table]
    placeholders = ", ".join("?" for _ in columns)
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders}) "
        "ON CONFLICT DO NOTHING"
    )
    inserted = 0
    for row in rows:
        cursor = connection.execute(sql, tuple(row[column] for column in columns))
        inserted += max(cursor.rowcount, 0)
    return inserted


def synchronize(source: Path, destination: Path, *, apply: bool = False) -> dict[str, Any]:
    """Plan a merge or apply it after creating a consistent destination backup."""
    source, destination = _check_distinct_paths(source, destination)
    if not apply:
        return build_merge_plan(source, destination)

    source_snapshot = _load_and_validate(source)
    initial_destination_snapshot = _load_and_validate(destination)
    # This preliminary result is advisory only. No pending row from it is used;
    # the authoritative plan is rebuilt after the destination write lock.
    _plan_from_snapshots(source_snapshot, initial_destination_snapshot)

    with closing(_writable_connection(destination)) as destination_connection:
        try:
            destination_connection.execute("BEGIN IMMEDIATE")
            _validate_connection_schema(destination_connection, destination)
            locked_destination_snapshot = _read_snapshot(destination_connection)
            report, pending = _plan_from_snapshots(
                source_snapshot, locked_destination_snapshot
            )
            backup_path = _create_backup(destination_connection, destination)
            inserted_by_table: dict[str, int] = {}
            for table in ("bloggers", "videos", "state"):
                inserted_by_table[table] = _insert_rows(
                    destination_connection, table, pending[table]
                )
            destination_connection.commit()
        except Exception:
            if destination_connection.in_transaction:
                destination_connection.rollback()
            raise

    report["mode"] = "apply"
    report["source"] = str(source)
    report["destination"] = str(destination)
    report["backup_path"] = str(backup_path)
    for table, inserted in inserted_by_table.items():
        report["tables"][table]["inserted"] = inserted
    report["summary"]["inserted"] = sum(inserted_by_table.values())
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Plan or apply an insert-only merge from a Hermes monitor database."
    )
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Create a destination backup, then insert missing rows.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        report = synchronize(args.source, args.destination, apply=args.apply)
    except (SyncError, sqlite3.Error, OSError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
