#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""File-backed blogger registry store."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from scripts.errors import MonitorError
from scripts.models import BloggerRecord
from scripts.store_utils import advisory_lock, read_json, write_json_atomic


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat()


class RegistryStore:
    """Manage tracked blogger records."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.lock_path = self.file_path.with_suffix(self.file_path.suffix + ".lock")

    def _deserialize_record(self, item: dict[str, object]) -> BloggerRecord | None:
        blogger_id = item.get("blogger_id")
        alias = item.get("alias")
        source_ref = item.get("source_ref")
        if not isinstance(blogger_id, str) or not isinstance(alias, str) or not isinstance(source_ref, str):
            return None

        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            enabled = True

        tags = item.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            tags = []

        added_at = item.get("added_at", "")
        if not isinstance(added_at, str):
            added_at = ""

        updated_at = item.get("updated_at", "")
        if not isinstance(updated_at, str):
            updated_at = ""

        return BloggerRecord(
            blogger_id=blogger_id,
            alias=alias,
            source_ref=source_ref,
            enabled=enabled,
            tags=tags,
            added_at=added_at,
            updated_at=updated_at,
        )

    def _read_unlocked(self) -> list[BloggerRecord]:
        data = read_json(self.file_path, [])
        if not isinstance(data, list):
            write_json_atomic(self.file_path, [])
            return []
        valid_items = [item for item in data if isinstance(item, dict)]
        needs_rewrite = len(valid_items) != len(data)
        records: list[BloggerRecord] = []
        normalized_items: list[dict[str, object]] = []
        for item in valid_items:
            record = self._deserialize_record(item)
            if record is None:
                needs_rewrite = True
                continue
            records.append(record)
            normalized_items.append(record.to_dict())
            if item != record.to_dict():
                needs_rewrite = True
        if needs_rewrite:
            write_json_atomic(self.file_path, normalized_items)
        return records

    def _write_unlocked(self, records: list[BloggerRecord]) -> None:
        write_json_atomic(self.file_path, [record.to_dict() for record in records])

    def _read(self) -> list[BloggerRecord]:
        with advisory_lock(self.lock_path):
            return self._read_unlocked()

    def clear(self) -> None:
        with advisory_lock(self.lock_path):
            self._write_unlocked([])

    def export(self) -> list[dict]:
        return [record.to_dict() for record in self._read()]

    def list(self, *, enabled_only: bool = False) -> list[BloggerRecord]:
        records = self._read()
        if enabled_only:
            return [record for record in records if record.enabled]
        return records

    def find(self, key: str) -> BloggerRecord | None:
        for record in self._read():
            if key in {record.alias, record.blogger_id, record.source_ref}:
                return record
        return None

    def add(
        self,
        *,
        blogger_id: str,
        alias: str,
        source_ref: str,
        tags: list[str] | None = None,
    ) -> BloggerRecord:
        with advisory_lock(self.lock_path):
            records = self._read_unlocked()
            for record in records:
                if record.alias == alias:
                    raise MonitorError("duplicate_alias", f"Alias already exists: {alias}")
                if record.blogger_id == blogger_id:
                    raise MonitorError("duplicate_blogger", f"Blogger already exists: {blogger_id}")

            now = _now_iso()
            new_record = BloggerRecord(
                blogger_id=blogger_id,
                alias=alias,
                source_ref=source_ref,
                enabled=True,
                tags=tags or [],
                added_at=now,
                updated_at=now,
            )
            records.append(new_record)
            self._write_unlocked(records)
            return new_record

    def import_batch(
        self,
        items: list[dict[str, object]],
        *,
        replace: bool = False,
    ) -> dict[str, int]:
        """Apply a resolved import payload in one locked write."""
        with advisory_lock(self.lock_path):
            records = [] if replace else self._read_unlocked()
            alias_set = {record.alias for record in records}
            blogger_set = {record.blogger_id for record in records}
            imported = 0
            skipped = 0

            for item in items:
                blogger_id = str(item["blogger_id"])
                alias = str(item["alias"])
                source_ref = str(item["source_ref"])
                tags = item.get("tags", [])
                enabled = bool(item.get("enabled", True))

                if alias in alias_set or blogger_id in blogger_set:
                    skipped += 1
                    continue

                now = _now_iso()
                records.append(
                    BloggerRecord(
                        blogger_id=blogger_id,
                        alias=alias,
                        source_ref=source_ref,
                        enabled=enabled,
                        tags=list(tags) if isinstance(tags, list) else [],
                        added_at=now,
                        updated_at=now,
                    )
                )
                alias_set.add(alias)
                blogger_set.add(blogger_id)
                imported += 1

            self._write_unlocked(records)

        return {"imported": imported, "skipped": skipped}

    def remove(self, key: str) -> BloggerRecord:
        with advisory_lock(self.lock_path):
            records = self._read_unlocked()
            remaining: list[BloggerRecord] = []
            removed: BloggerRecord | None = None
            for record in records:
                if removed is None and key in {record.alias, record.blogger_id, record.source_ref}:
                    removed = record
                    continue
                remaining.append(record)
            if removed is None:
                raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
            self._write_unlocked(remaining)
            return removed

    def set_enabled(self, key: str, enabled: bool) -> BloggerRecord:
        with advisory_lock(self.lock_path):
            records = self._read_unlocked()
            target: BloggerRecord | None = None
            for record in records:
                if key in {record.alias, record.blogger_id, record.source_ref}:
                    record.enabled = enabled
                    record.updated_at = _now_iso()
                    target = record
                    break
            if target is None:
                raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
            self._write_unlocked(records)
            return target

    def resolve_many(self, keys: list[str] | None = None, *, enabled_only: bool = False) -> tuple[list[BloggerRecord], list[str]]:
        records = self.list(enabled_only=enabled_only)
        if not keys:
            return records, []

        selected: list[BloggerRecord] = []
        missing: list[str] = []
        for key in keys:
            record = next(
                (item for item in records if key in {item.alias, item.blogger_id, item.source_ref}),
                None,
            )
            if record is None:
                missing.append(key)
                continue
            selected.append(record)
        return selected, missing
