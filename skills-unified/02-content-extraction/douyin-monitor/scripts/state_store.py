#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Runtime state persistence for douyin-monitor."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from scripts.models import VideoRecord
from scripts.store_utils import advisory_lock, read_json, write_json_atomic


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat()


class StateStore:
    """Persist last-seen video state by blogger id."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path
        self.lock_path = self.file_path.with_suffix(self.file_path.suffix + ".lock")

    def _read_unlocked(self) -> dict[str, dict[str, object]]:
        return read_json(self.file_path, {})

    def _write_unlocked(self, state: dict[str, dict[str, object]]) -> None:
        write_json_atomic(self.file_path, state)

    def _read(self) -> dict[str, dict[str, object]]:
        with advisory_lock(self.lock_path):
            return self._read_unlocked()

    def _normalize_entry(self, entry: dict[str, object]) -> dict[str, object]:
        normalized = dict(entry)
        if "last_seen_video_id" not in normalized and "last_video_id" in normalized:
            normalized["last_seen_video_id"] = normalized.get("last_video_id")
        if "last_checked_at" not in normalized and "last_check" in normalized:
            normalized["last_checked_at"] = normalized.get("last_check")
        if "last_success_at" not in normalized and "last_check" in normalized:
            normalized["last_success_at"] = normalized.get("last_check")
        return normalized

    def get(self, blogger_id: str) -> dict[str, object]:
        entry = self._read().get(blogger_id, {})
        return self._normalize_entry(entry)

    def list_all(self) -> dict[str, dict[str, object]]:
        return {
            blogger_id: self._normalize_entry(entry)
            for blogger_id, entry in self._read().items()
        }

    def migrate_legacy(self, *, apply: bool = False) -> dict[str, object]:
        """Normalize legacy state keys and optionally write back to disk."""
        original = self._read()
        migrated = {
            blogger_id: self._normalize_entry(entry)
            for blogger_id, entry in original.items()
        }
        changed_ids = [
            blogger_id
            for blogger_id, entry in original.items()
            if migrated.get(blogger_id) != entry
        ]
        if apply and changed_ids:
            with advisory_lock(self.lock_path):
                self._write_unlocked(migrated)
        return {
            "total_entries": len(original),
            "changed_entries": len(changed_ids),
            "changed_blogger_ids": changed_ids,
            "applied": apply,
        }

    def clear(self, blogger_id: str | None = None) -> None:
        with advisory_lock(self.lock_path):
            if blogger_id is None:
                self._write_unlocked({})
                return
            state = self._read_unlocked()
            state.pop(blogger_id, None)
            self._write_unlocked(state)

    def update_latest(self, blogger_id: str, latest_video: VideoRecord, *, dry_run: bool = False) -> dict[str, object]:
        previous = self.get(blogger_id)
        current = {
            "last_seen_video_id": latest_video.video_id,
            "last_seen_create_time": latest_video.create_time,
            "last_checked_at": _now_iso(),
            "last_success_at": _now_iso(),
        }
        if not dry_run:
            with advisory_lock(self.lock_path):
                state = self._read_unlocked()
                state[blogger_id] = current
                self._write_unlocked(state)
        return {
            "previous_last_seen_video_id": previous.get("last_seen_video_id"),
            "current_last_seen_video_id": latest_video.video_id,
            "updated": not dry_run and previous.get("last_seen_video_id") != latest_video.video_id,
        }
