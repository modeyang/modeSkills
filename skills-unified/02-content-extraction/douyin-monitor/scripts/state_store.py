#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Runtime state persistence for douyin-monitor."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from scripts.models import VideoRecord


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat()


class StateStore:
    """Persist last-seen video state by blogger id."""

    def __init__(self, file_path: Path) -> None:
        self.file_path = file_path

    def _read(self) -> dict[str, dict[str, object]]:
        if not self.file_path.exists():
            return {}
        with open(self.file_path, "r", encoding="utf-8") as file_obj:
            return json.load(file_obj)

    def _write(self, state: dict[str, dict[str, object]]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file_path, "w", encoding="utf-8") as file_obj:
            json.dump(state, file_obj, ensure_ascii=False, indent=2)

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
            self._write(migrated)
        return {
            "total_entries": len(original),
            "changed_entries": len(changed_ids),
            "changed_blogger_ids": changed_ids,
            "applied": apply,
        }

    def clear(self, blogger_id: str | None = None) -> None:
        if blogger_id is None:
            self._write({})
            return
        state = self._read()
        state.pop(blogger_id, None)
        self._write(state)

    def update_latest(self, blogger_id: str, latest_video: VideoRecord, *, dry_run: bool = False) -> dict[str, object]:
        previous = self.get(blogger_id)
        current = {
            "last_seen_video_id": latest_video.video_id,
            "last_seen_create_time": latest_video.create_time,
            "last_checked_at": _now_iso(),
            "last_success_at": _now_iso(),
        }
        if not dry_run:
            state = self._read()
            state[blogger_id] = current
            self._write(state)
        return {
            "previous_last_seen_video_id": previous.get("last_seen_video_id"),
            "current_last_seen_video_id": latest_video.video_id,
            "updated": not dry_run and previous.get("last_seen_video_id") != latest_video.video_id,
        }
