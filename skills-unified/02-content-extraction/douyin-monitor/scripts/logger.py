#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Simple stderr/file logger for douyin-monitor."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path


def log(message: str, *, log_file: Path | None = None, level: str = "INFO") -> None:
    """Write a timestamped log line to stderr and optionally a file."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {level} {message}"
    print(line, file=sys.stderr)
    if log_file is None:
        return
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with open(log_file, "a", encoding="utf-8") as file_obj:
        file_obj.write(line + "\n")
