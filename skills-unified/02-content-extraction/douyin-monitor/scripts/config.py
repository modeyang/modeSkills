#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Configuration loading for douyin-monitor."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)


@dataclass(slots=True)
class AppConfig:
    base_dir: Path
    runtime_dir: Path
    config_file: Path
    registry_file: Path
    state_file: Path
    pending_imports_file: Path
    log_file: Path
    cookie_file: Path
    request_timeout_seconds: int
    max_videos_per_blogger: int
    min_check_interval_minutes: int
    log_level: str
    schema_version: str
    cookie: str
    user_agent: str


def load_app_config(base_dir: Path | None = None) -> AppConfig:
    resolved_base_dir = (
        base_dir
        or Path(os.getenv("DOUYIN_MONITOR_HOME", Path(__file__).resolve().parent.parent))
    )
    runtime_dir = resolved_base_dir / "user-data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    config_file = resolved_base_dir / "config.json"
    config_data: dict[str, object] = {}
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as file_obj:
            config_data = json.load(file_obj)

    cookie_file = runtime_dir / "cookie.json"
    cookie = os.getenv("DOUYIN_COOKIE", "").strip()
    if not cookie and cookie_file.exists():
        with open(cookie_file, "r", encoding="utf-8") as file_obj:
            cookie = json.load(file_obj).get("cookie", "").strip()

    return AppConfig(
        base_dir=resolved_base_dir,
        runtime_dir=runtime_dir,
        config_file=config_file,
        registry_file=runtime_dir / "bloggers.json",
        state_file=runtime_dir / "state.json",
        pending_imports_file=runtime_dir / "import-pending.json",
        log_file=runtime_dir / "monitor.log",
        cookie_file=cookie_file,
        request_timeout_seconds=int(config_data.get("request_timeout_seconds", 15)),
        max_videos_per_blogger=int(config_data.get("max_videos_per_blogger", 20)),
        min_check_interval_minutes=int(config_data.get("interval_minutes", 30)),
        log_level=str(config_data.get("log_level", "INFO")),
        schema_version=str(config_data.get("schema_version", "1.0")),
        cookie=cookie,
        user_agent=os.getenv("DOUYIN_USER_AGENT", DEFAULT_USER_AGENT),
    )
