#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Shared helpers for file-backed stores."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

import fcntl


@contextmanager
def advisory_lock(lock_path: Path):
    """Acquire an exclusive advisory lock for a file path."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _clone_default(default: Any) -> Any:
    return copy.deepcopy(default)


def _build_corrupt_backup_path(path: Path) -> Path:
    timestamp = datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%f%z")
    return path.with_name(f"{path.name}.corrupt.{timestamp}")


def recover_corrupted_json(path: Path, default: Any) -> tuple[Any, str]:
    """Backup a corrupted file and restore it to a safe default payload."""
    backup_path = _build_corrupt_backup_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(path, backup_path)
    safe_default = _clone_default(default)
    write_json_atomic(path, safe_default)
    return safe_default, str(backup_path)


def read_json(path: Path, default: Any) -> Any:
    """Read JSON from disk and return a default value if missing or corrupted."""
    if not path.exists():
        return _clone_default(default)
    with open(path, "r", encoding="utf-8") as file_obj:
        try:
            return json.load(file_obj)
        except (json.JSONDecodeError, UnicodeDecodeError):
            recovered, _ = recover_corrupted_json(path, default)
            return recovered


def write_json_atomic(path: Path, payload: Any) -> None:
    """Write JSON atomically by replacing the destination file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as temp_file:
            json.dump(payload, temp_file, ensure_ascii=False, indent=2)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
