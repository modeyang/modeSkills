#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Configuration loading for douyin-monitor."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any


DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
DEFAULT_COOKIE_HELPER_DIR = "~/.agents/skills/browser-cookie-helper"
DEFAULT_COOKIE_DOMAIN = "douyin.com"
# 取数模式默认 auto：先走 http，命中抖音 Argus 签名拦截后自动切浏览器通道（bsk）。
DEFAULT_FETCH_MODE = "auto"
VALID_FETCH_MODES = ("http", "browser", "auto")


def _load_dotenv_file(dotenv_path: Path, *, override: bool = False) -> None:
    """Load simple KEY=VALUE entries without requiring python-dotenv."""
    if not dotenv_path.exists():
        return
    try:
        lines = dotenv_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or (not override and os.environ.get(key)):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        os.environ[key] = value


@dataclass(slots=True)
class AppConfig:
    base_dir: Path
    runtime_dir: Path
    config_file: Path
    registry_file: Path
    state_file: Path
    sqlite_file: Path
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
    fetch_mode: str
    bsk_bin: str


def _is_truthy(raw_value: str) -> bool:
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _cookie_pairs_to_header(cookies: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, value in cookies.items():
        if not isinstance(key, str) or not isinstance(value, str):
            continue
        clean_key = key.strip()
        if not clean_key:
            continue
        parts.append(f"{clean_key}={value}")
    return "; ".join(parts)


def _read_cookie_file(cookie_file: Path) -> str:
    if not cookie_file.exists():
        return ""
    with open(cookie_file, "r", encoding="utf-8") as file_obj:
        payload = json.load(file_obj)
    cookie = payload.get("cookie", "") if isinstance(payload, dict) else ""
    return cookie.strip() if isinstance(cookie, str) else ""


def _write_cookie_file(cookie_file: Path, cookie: str) -> None:
    cookie_file.parent.mkdir(parents=True, exist_ok=True)
    with open(cookie_file, "w", encoding="utf-8") as file_obj:
        json.dump({"cookie": cookie}, file_obj, ensure_ascii=False, indent=2)


def _load_cookie_from_browser_helper(runtime_dir: Path) -> str:
    auto_cookie = os.getenv("DOUYIN_COOKIE_AUTO", "1")
    if not _is_truthy(auto_cookie):
        return ""

    helper_dir = Path(
        os.getenv("DOUYIN_COOKIE_HELPER_DIR", DEFAULT_COOKIE_HELPER_DIR)
    ).expanduser()
    helper_module_path = helper_dir / "browser_cookie_helper.py"
    if not helper_module_path.exists():
        return ""

    helper_spec = spec_from_file_location(
        "douyin_monitor_browser_cookie_helper",
        helper_module_path,
    )
    if helper_spec is None or helper_spec.loader is None:
        return ""

    try:
        helper_module = module_from_spec(helper_spec)
        helper_spec.loader.exec_module(helper_module)
        get_cookies = getattr(helper_module, "get_cookies", None)
        if not callable(get_cookies):
            return ""

        domain = os.getenv("DOUYIN_COOKIE_DOMAIN", DEFAULT_COOKIE_DOMAIN).strip() or DEFAULT_COOKIE_DOMAIN
        browser = os.getenv("DOUYIN_COOKIE_BROWSER", "chrome").strip() or "chrome"
        force_refresh = _is_truthy(os.getenv("DOUYIN_COOKIE_FORCE_REFRESH", "0"))
        helper_cache_dir = os.getenv("DOUYIN_COOKIE_HELPER_CACHE_DIR", "").strip()

        helper_kwargs: dict[str, Any] = {
            "domain": domain,
            "browser": browser,
            "force_refresh": force_refresh,
        }
        if helper_cache_dir:
            helper_kwargs["cookie_dir"] = helper_cache_dir

        cookies = get_cookies(**helper_kwargs)
        if not isinstance(cookies, dict):
            return ""
        cookie_header = _cookie_pairs_to_header(cookies)
        if not cookie_header:
            return ""
        _write_cookie_file(runtime_dir / "cookie.json", cookie_header)
        return cookie_header
    except Exception:
        return ""


def load_app_config(base_dir: Path | None = None) -> AppConfig:
    resolved_base_dir = (
        base_dir
        or Path(os.getenv("DOUYIN_MONITOR_HOME", Path(__file__).resolve().parent.parent))
    )
    _load_dotenv_file(resolved_base_dir / ".env")
    runtime_dir = resolved_base_dir / "user-data"
    runtime_dir.mkdir(parents=True, exist_ok=True)

    config_file = resolved_base_dir / "config.json"
    config_data: dict[str, object] = {}
    if config_file.exists():
        with open(config_file, "r", encoding="utf-8") as file_obj:
            config_data = json.load(file_obj)

    cookie_file = runtime_dir / "cookie.json"
    cookie = os.getenv("DOUYIN_COOKIE", "").strip()
    if not cookie:
        cookie = _load_cookie_from_browser_helper(runtime_dir)
    if not cookie:
        cookie = _read_cookie_file(cookie_file)

    raw_fetch_mode = str(config_data.get("fetch_mode", "") or "").strip().lower()
    if not raw_fetch_mode:
        raw_fetch_mode = os.getenv("DOUYIN_FETCH_MODE", DEFAULT_FETCH_MODE).strip().lower()
    fetch_mode = raw_fetch_mode if raw_fetch_mode in VALID_FETCH_MODES else DEFAULT_FETCH_MODE

    return AppConfig(
        base_dir=resolved_base_dir,
        runtime_dir=runtime_dir,
        config_file=config_file,
        registry_file=runtime_dir / "bloggers.json",
        state_file=runtime_dir / "state.json",
        sqlite_file=runtime_dir / "monitor.db",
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
        fetch_mode=fetch_mode,
        bsk_bin=os.getenv("DOUYIN_BSK_BIN", "").strip(),
    )
