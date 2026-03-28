#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""File-backed blogger registry store."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from scripts.errors import MonitorError
from scripts.models import BloggerRecord


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat()


class RegistryStore:
    """Manage tracked blogger records."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path

    def _read(self) -> list[BloggerRecord]:
        if not self.file_path.exists():
            return []
        with open(self.file_path, "r", encoding="utf-8") as file_obj:
            data = json.load(file_obj)
        return [BloggerRecord(**item) for item in data]

    def _write(self, records: list[BloggerRecord]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file_path, "w", encoding="utf-8") as file_obj:
            json.dump([record.to_dict() for record in records], file_obj, ensure_ascii=False, indent=2)

    def clear(self) -> None:
        self._write([])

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
        records = self._read()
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
        self._write(records)
        return new_record

    def remove(self, key: str) -> BloggerRecord:
        records = self._read()
        remaining: list[BloggerRecord] = []
        removed: BloggerRecord | None = None
        for record in records:
            if removed is None and key in {record.alias, record.blogger_id, record.source_ref}:
                removed = record
                continue
            remaining.append(record)
        if removed is None:
            raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
        self._write(remaining)
        return removed

    def set_enabled(self, key: str, enabled: bool) -> BloggerRecord:
        records = self._read()
        target: BloggerRecord | None = None
        for record in records:
            if key in {record.alias, record.blogger_id, record.source_ref}:
                record.enabled = enabled
                record.updated_at = _now_iso()
                target = record
                break
        if target is None:
            raise MonitorError("blogger_not_found", f"Blogger not found: {key}")
        self._write(records)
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
