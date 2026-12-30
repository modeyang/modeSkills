#!/usr/bin/env python3
"""Deterministic, stdlib-only, privacy-gated trade timeline JSONL feed producer.

Writes sanitized public market & sentinel delivery events to:
  ~/.local/share/modebot-intraday/timeline/YYYY-MM-DD.jsonl
(overridable via MODEBOT_TIMELINE_DIR or --timeline-dir; strictly refused inside Git repos).

Hard guarantees:
  * Pure Python stdlib (zero third-party dependencies, zero network calls)
  * 0700 directory / 0600 file permissions with atomic mkstemp + fsync + os.replace writes
  * Independent lock file (<timeline_dir>/.timeline.lock) with fcntl.flock + thread lock
  * Strict Schema v1 allowlist + fail-closed dual-layer privacy gate reusing
    runtime_feishu_deliver.scan_privacy() plus timeline-specific private patterns
  * Explicit filtering of private/ops sentinel events (portfolio_negative_alpha,
    ma_cache_missing, finagent_offline)
  * Template-only sanitization for position_defense (never copies private fields or free text)
  * Per-day bounds: 500 records / 2 MiB max (retaining newest records when truncated)
  * Strict YYYY-MM-DD trade_date validation and resolve()-bounded path checks
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Iterator

from runtime_calendar import (
    SHANGHAI,
    _is_inside_git_repo,
    atomic_write_text,
    ensure_private_dir,
    resolve_runtime_dir,
)
from runtime_feishu_deliver import scan_privacy

SCHEMA_VERSION = 1
ENV_TIMELINE_DIR = "MODEBOT_TIMELINE_DIR"
MAX_DAILY_RECORDS = 500
MAX_DAILY_BYTES = 2 * 1024 * 1024  # 2 MiB
SUMMARY_MAX_LEN = 240
TITLE_MAX_LEN = 120
MAX_TICKERS = 10
MAX_BOARDS = 10

ALLOWED_CATEGORIES: frozenset[str] = frozenset({
    "scheduled_brief",
    "sentinel_defense",
    "sentinel_light",
    "sentinel_catalyst",
    "sentinel_mainline",
})
ALLOWED_SOURCES: frozenset[str] = frozenset({
    "runtime_intraday_sentinel",
    "runtime_state_chain",
    "backfill_cli",
})
ALLOWED_MARKET_LIGHTS: frozenset[str] = frozenset({
    "green",
    "yellow",
    "yellow_intraday_repair",
    "red",
})
ALLOWED_TICKER_ROLES: frozenset[str] = frozenset({
    "watch",
    "sector_leader",
})
FILTERED_SENTINEL_EVENT_TYPES: frozenset[str] = frozenset({
    "portfolio_negative_alpha",
    "ma_cache_missing",
    "finagent_offline",
})

SCHEMA_KEYS: tuple[str, ...] = (
    "schema_version",
    "event_id",
    "trade_date",
    "timestamp",
    "category",
    "source",
    "market_light",
    "tags",
    "title",
    "summary",
    "tickers",
    "boards",
    "artifact_url",
    "dedupe_key",
)

TRADE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLOT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})")
_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|z|[+-]\d{2}:\d{2})?$"
)
_CANONICAL_CST_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")
_SAFE_ASCII_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_STD_CODE_RE = re.compile(r"^(\d{6})\.(SH|SZ|BJ)$")
_PREFIX_CODE_RE = re.compile(r"^(SH|SZ|BJ)(\d{6})$")
_BARE_CODE_RE = re.compile(r"^(\d{6})$")
_SH_BARE_PREFIXES: tuple[str, ...] = ("60", "68", "90", "50", "51", "52", "56", "58")
_SZ_BARE_PREFIXES: tuple[str, ...] = ("00", "12", "15", "16", "18", "20", "30")
_BJ_BARE_PREFIXES: tuple[str, ...] = ("43", "83", "87", "92")
_WHITESPACE_RE = re.compile(r"\s+")
_CTRL_OR_WS_RE = re.compile(r"[\s\x00-\x1f\x7f]")

# Timeline-specific extra private keys (lowercase exact match).
TIMELINE_EXTRA_PRIVATE_KEYS: frozenset[str] = frozenset({
    "shares",
    "position_pct",
    "holding_pct",
    "sellable_qty",
    "available_qty",
    "avg_cost",
    "buy_price",
    "sell_price",
    "cost_basis",
    "realized_pnl",
    "floating_pnl",
    "is_held",
})

# Timeline-specific extra high-confidence Chinese private terms.
TIMELINE_EXTRA_PRIVATE_PHRASES: tuple[str, ...] = (
    "持仓",
    "持股",
    "股数",
    "可卖",
    "T+1",
    "成本价",
    "买入均价",
    "卖出均价",
    "买入价",
    "卖出价",
    "成交价",
    "浮盈",
    "浮亏",
    "盈亏",
    "仓位",
    "重仓",
    "轻仓",
    "满仓",
    "空仓",
    "减仓",
    "加仓",
    "清仓",
    "建仓",
    "开仓",
    "账户",
    "账号",
    "本金",
    "市值占比",
    "止损位",
    "失效位",
    "契约",
)

# High-precision regexes (return rule labels only, never echoing matched private values).
_ACCOUNT_ID_RE = re.compile(
    r"(?:账户|账号|\baccount(?:\s*id|\s*no|\s*number|_id)?\b)\s*(?:id|号|编号)?\s*[:：#]?\s*[A-Za-z0-9_-]*",
    re.IGNORECASE,
)
_EXTRA_PRIVATE_TOKEN_RE = re.compile(
    r"\b(?:position_pct|holding_pct|sellable_qty|available_qty|avg_cost|cost_basis|realized_pnl|floating_pnl|buy_price|sell_price|is_held)\b|\bshares\s*[:=]",
    re.IGNORECASE,
)
_POSITION_PCT_RE = re.compile(
    r"(?:仓位|持仓占比|权重)\s*[:：]?\s*\d+(?:\.\d+)?\s*%?"
)
_PRIVATE_YUAN_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:元|RMB|CNY)(?!器件|宇宙|素|旦|宵|朝|代|年)",
    re.IGNORECASE,
)
_SHARE_QTY_RE = re.compile(r"(?<!\d)\d+(?:,\d{3})*\s*(?:股|手)")

_MARKET_LIGHT_MAP: dict[str, str] = {
    "green": "green",
    "绿灯": "green",
    "绿": "green",
    "green_attack": "green",
    "green_light": "green",
    "yellow_intraday_repair": "yellow_intraday_repair",
    "黄灯修复": "yellow_intraday_repair",
    "盘中修复": "yellow_intraday_repair",
    "intraday_repair": "yellow_intraday_repair",
    "repair": "yellow_intraday_repair",
    "yellow": "yellow",
    "黄灯": "yellow",
    "黄": "yellow",
    "yellow_neutral": "yellow",
    "yellow_watch": "yellow",
    "yellow_light": "yellow",
    "red": "red",
    "红灯": "red",
    "红": "red",
    "red_defense": "red",
    "red_light": "red",
}

_MARKET_LIGHT_LABEL: dict[str | None, str] = {
    "green": "绿灯",
    "yellow": "黄灯",
    "yellow_intraday_repair": "黄灯盘中修复",
    "red": "红灯",
    None: "未知",
}

_DEFENSE_PUBLIC_CONDITION_TAGS: dict[str, str] = {
    "limit_down": "limit_down",
    "limit_up": "limit_up",
    "board_rapid_move": "rapid_move",
    "trend_below_ma10": "below_ma10",
    "active_drawdown_from_high": "intraday_drawdown",
}

_SLOT_TITLES: dict[str, str] = {
    "09:26": "09:26 集合竞价速报",
    "10:30": "10:30 早盘盘面观察",
    "11:30": "11:30 午盘盘面小结",
    "14:40": "14:40 尾盘盘面观察",
    "15:00": "15:00 收盘盘面总结",
    "20:00": "20:00 盘后深度复盘",
}

_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}


# ------------------------------------------------------------------ Helpers

def _get_thread_lock(lock_path: Path) -> threading.Lock:
    key = str(lock_path)
    with _THREAD_LOCKS_GUARD:
        lock = _THREAD_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _THREAD_LOCKS[key] = lock
        return lock


def _is_finite_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _parse_finite_float(value: Any) -> float | None:
    if _is_finite_num(value):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            num = float(text)
        except ValueError:
            return None
        return num if math.isfinite(num) else None
    return None


def _parse_positive_float(value: Any) -> float | None:
    num = _parse_finite_float(value)
    if num is None or num <= 0.0:
        return None
    return round(num, 4)


def _format_amount_yi(yuan: Any) -> str | None:
    val = _parse_finite_float(yuan)
    if val is None or val <= 0.0:
        return None
    yi = val / 1e8
    if yi >= 10000.0:
        return f"{yi / 10000.0:.2f}万亿"
    return f"{yi:.1f}亿"


def _collapse_ws(text: Any) -> str:
    if not isinstance(text, str):
        return ""
    return _WHITESPACE_RE.sub(" ", text).strip()


def _truncate_text(text: str, max_len: int, *, preserve_suffix: str = "") -> str:
    clean = _collapse_ws(text)
    suffix = _collapse_ws(preserve_suffix)
    if suffix:
        if suffix in clean and len(clean) <= max_len:
            return clean
        clean_base = clean.replace(suffix, "").rstrip("；;，, ")
        avail = max(0, max_len - len(suffix))
        if len(clean_base) > avail:
            if avail > 1:
                clean_base = clean_base[: avail - 1].rstrip("；;，, ") + "…"
            else:
                clean_base = clean_base[:avail]
        return f"{clean_base}{suffix}"[:max_len]
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…" if max_len > 1 else clean[:max_len]


def _dedupe_tags(raw_tags: Any) -> list[str]:
    if not isinstance(raw_tags, (list, tuple)):
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_tags:
        text = _collapse_ws(str(item)) if item is not None else ""
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text[:48])
        if len(out) >= 16:
            break
    return out


# ------------------------------------------------------------------ Path & date safety

def validate_trade_date(trade_date: Any) -> str:
    """Strictly validate YYYY-MM-DD calendar date (rejects traversal, whitespace, compact forms)."""
    if not isinstance(trade_date, str) or not TRADE_DATE_RE.fullmatch(trade_date):
        raise ValueError(f"invalid trade_date (expected YYYY-MM-DD): {trade_date!r}")
    dt.date.fromisoformat(trade_date)
    return trade_date


def resolve_timeline_dir(
    timeline_dir: str | Path | None = None,
    *,
    runtime_dir: str | Path | None = None,
) -> Path:
    """Resolve timeline directory; never allows writing inside any Git repository."""
    if timeline_dir is not None:
        target = Path(timeline_dir).expanduser().resolve()
    elif os.environ.get(ENV_TIMELINE_DIR):
        target = Path(os.environ[ENV_TIMELINE_DIR]).expanduser().resolve()
    elif runtime_dir is not None:
        target = Path(runtime_dir).expanduser().resolve() / "timeline"
    else:
        target = resolve_runtime_dir(None) / "timeline"
    if _is_inside_git_repo(target):
        raise ValueError(f"timeline directory must be outside any git repository: {target}")
    return target


def timeline_file_path(trade_date: str, timeline_dir: Path) -> Path:
    """Return resolved YYYY-MM-DD.jsonl path strictly bounded inside timeline_dir."""
    valid_date = validate_trade_date(trade_date)
    base = timeline_dir.expanduser().resolve()
    candidate = base / f"{valid_date}.jsonl"
    if candidate.is_symlink():
        raise ValueError(f"refusing symlink timeline file: {candidate}")
    resolved = candidate.resolve()
    if resolved.parent != base or not resolved.is_relative_to(base):
        raise ValueError(f"timeline path escapes timeline directory: {resolved}")
    return resolved


@contextlib.contextmanager
def _timeline_lock(timeline_dir: Path) -> Iterator[None]:
    ensure_private_dir(timeline_dir)
    lock_path = timeline_dir / ".timeline.lock"
    tlock = _get_thread_lock(lock_path)
    with tlock:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


# ------------------------------------------------------------------ Privacy gate

def _iter_keys_and_strings(node: Any) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield ("key", str(key))
            yield from _iter_keys_and_strings(value)
    elif isinstance(node, (list, tuple)):
        for child in node:
            yield from _iter_keys_and_strings(child)
    elif isinstance(node, str):
        yield ("str", node)


def scan_timeline_privacy(payload: Any) -> list[str]:
    """Dual-layer fail-closed privacy scanner for timeline events.

    Layer 1: runtime_feishu_deliver.scan_privacy() on both structured object and compact JSON string.
    Layer 2: timeline-specific extra private keys, Chinese phrases, regex patterns, and ticker role check.
    Never embeds raw matched private values in returned hit labels.
    """
    hits: set[str] = set()
    hits.update(scan_privacy(payload))
    if isinstance(payload, dict):
        compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        hits.update(scan_privacy(compact))
        raw_tickers = payload.get("tickers")
        if isinstance(raw_tickers, list):
            for ticker in raw_tickers:
                if isinstance(ticker, dict) and "role" in ticker:
                    role_val = ticker.get("role")
                    if role_val is not None and str(role_val) not in ALLOWED_TICKER_ROLES:
                        hits.add(f"timeline-private-role:{str(role_val)[:24]}")

    for kind, text in _iter_keys_and_strings(payload):
        if kind == "key":
            low_key = text.lower()
            if low_key in TIMELINE_EXTRA_PRIVATE_KEYS:
                hits.add(f"timeline-private-key:{low_key}")
            continue
        for phrase in TIMELINE_EXTRA_PRIVATE_PHRASES:
            if phrase in text:
                hits.add(f"timeline-private-phrase:{phrase}")
        if _ACCOUNT_ID_RE.search(text):
            hits.add("timeline-regex:account_id")
        if _EXTRA_PRIVATE_TOKEN_RE.search(text):
            hits.add("timeline-regex:private_token")
        if _POSITION_PCT_RE.search(text):
            hits.add("timeline-regex:position_pct")
        if _PRIVATE_YUAN_RE.search(text):
            hits.add("timeline-regex:private_yuan")
        if _SHARE_QTY_RE.search(text):
            hits.add("timeline-regex:share_qty")

    return sorted(hits)


# ------------------------------------------------------------------ Normalization

def normalize_market_light(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    if not key:
        return None
    if key in _MARKET_LIGHT_MAP:
        return _MARKET_LIGHT_MAP[key]
    raw = value.strip()
    return _MARKET_LIGHT_MAP.get(raw)


def normalize_stock_code(raw_code: Any) -> str | None:
    """Normalize stock code to 6-digit + .SH/.SZ/.BJ; return None for unrecognized codes."""
    if not isinstance(raw_code, str):
        return None
    text = raw_code.strip().upper()
    if not text:
        return None
    if _STD_CODE_RE.fullmatch(text):
        return text
    m_pref = _PREFIX_CODE_RE.fullmatch(text)
    if m_pref:
        exch, digits = m_pref.groups()
        return f"{digits}.{exch}"
    m_bare = _BARE_CODE_RE.fullmatch(text)
    if m_bare:
        digits = m_bare.group(1)
        if digits.startswith(_BJ_BARE_PREFIXES):
            return f"{digits}.BJ"
        if digits.startswith(_SH_BARE_PREFIXES):
            return f"{digits}.SH"
        if digits.startswith(_SZ_BARE_PREFIXES):
            return f"{digits}.SZ"
    return None


def sanitize_artifact_url(url: Any) -> str | None:
    """Allow only valid public https:// URLs without embedded credentials that pass privacy gate."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or _CTRL_OR_WS_RE.search(cleaned):
        return None
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        return None
    try:
        _ = parsed.port
    except ValueError:
        return None
    if scan_timeline_privacy(cleaned):
        return None
    return cleaned


def _normalize_slot(slot: Any) -> str:
    text = str(slot or "").strip().lower()
    if text == "close":
        return "15:00"
    m = _SLOT_TIME_RE.match(text)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"
    return text or "00:00"


def parse_cst_timestamp(raw_ts: Any) -> str:
    """Strictly parse an ISO datetime and normalize it to canonical +08:00 format."""
    if isinstance(raw_ts, dt.datetime):
        parsed = raw_ts.replace(tzinfo=SHANGHAI) if raw_ts.tzinfo is None else raw_ts
        out = parsed.astimezone(SHANGHAI).isoformat(timespec="seconds")
    elif isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text or not _ISO_DATETIME_RE.fullmatch(text):
            raise ValueError(f"invalid timestamp (expected ISO datetime): {raw_ts!r}")
        if text.endswith(("Z", "z")):
            text = f"{text[:-1]}+00:00"
        parsed = dt.datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=SHANGHAI)
        out = parsed.astimezone(SHANGHAI).isoformat(timespec="seconds")
    else:
        raise ValueError(f"invalid timestamp (expected ISO datetime): {raw_ts!r}")
    if not _CANONICAL_CST_TS_RE.fullmatch(out):
        raise ValueError(f"invalid timestamp (expected +08:00 ISO datetime): {raw_ts!r}")
    return out


def _normalize_timestamp(raw_ts: Any, trade_date: str, slot: str | None = None) -> str:
    try:
        return parse_cst_timestamp(raw_ts)
    except ValueError:
        pass
    if slot:
        slot_norm = _normalize_slot(slot)
        if re.fullmatch(r"\d{2}:\d{2}", slot_norm):
            return f"{trade_date}T{slot_norm}:00+08:00"
    if trade_date == dt.datetime.now(SHANGHAI).date().isoformat():
        return dt.datetime.now(SHANGHAI).isoformat(timespec="seconds")
    return f"{trade_date}T00:00:00+08:00"


def _make_event_id(trade_date: str, timestamp: str, dedupe_key: str) -> str:
    compact_date = trade_date.replace("-", "")
    time_part = "000000"
    if "T" in timestamp:
        raw_t = timestamp.split("T", 1)[1][:8].replace(":", "")
        if len(raw_t) == 6 and raw_t.isdigit():
            time_part = raw_t
    short_hash = hashlib.sha256(dedupe_key.encode("utf-8")).hexdigest()[:6]
    return f"tl_{compact_date}_{time_part}_{short_hash}"


def _sanitize_tickers(raw_tickers: Any, *, default_role: str = "watch") -> list[dict[str, Any]]:
    if not isinstance(raw_tickers, list):
        return []
    out: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for item in raw_tickers:
        if not isinstance(item, dict):
            continue
        code = normalize_stock_code(item.get("code") or item.get("thscode") or item.get("code6"))
        if not code or code in seen_codes:
            continue
        raw_role = item.get("role")
        if raw_role is None or raw_role == "":
            role = default_role
        else:
            role_str = str(raw_role).strip()
            if role_str not in ALLOWED_TICKER_ROLES:
                continue
            role = role_str
        seen_codes.add(code)
        out.append({
            "code": code,
            "name": _collapse_ws(item.get("name"))[:32],
            "trigger_price": _parse_positive_float(item.get("trigger_price")),
            "ma10": _parse_positive_float(item.get("ma10")),
            "role": role,
        })
        if len(out) >= MAX_TICKERS:
            break
    return out


def _sanitize_boards(raw_boards: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_boards, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_boards:
        if not isinstance(item, dict):
            continue
        code = _collapse_ws(item.get("code"))[:24]
        name = _collapse_ws(item.get("name"))[:32]
        if not code or not name:
            continue
        pair = (code, name)
        if pair in seen:
            continue
        seen.add(pair)
        chg = _parse_finite_float(item.get("trigger_chg_pct"))
        out.append({
            "code": code,
            "name": name,
            "trigger_chg_pct": round(chg, 4) if chg is not None else None,
        })
        if len(out) >= MAX_BOARDS:
            break
    return out


def _sanitize_record(record: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("timeline record must be a JSON object")
    trade_date = validate_trade_date(record.get("trade_date"))
    category = str(record.get("category") or "").strip()
    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"unsupported timeline category: {category!r}")
    source = str(record.get("source") or "").strip()
    if source not in ALLOWED_SOURCES:
        raise ValueError(f"unsupported timeline source: {source!r}")
    dedupe_key = _collapse_ws(record.get("dedupe_key"))
    if not dedupe_key:
        raise ValueError("timeline record dedupe_key is required")
    title = _truncate_text(str(record.get("title") or ""), TITLE_MAX_LEN)
    if not title:
        raise ValueError("timeline record title is required")

    timestamp = parse_cst_timestamp(record.get("timestamp"))
    raw_event_id = _collapse_ws(record.get("event_id"))
    event_id = raw_event_id if raw_event_id.startswith("tl_") else _make_event_id(trade_date, timestamp, dedupe_key)
    preserve_suffix = "；红灯只观察不追高" if (
        isinstance(record.get("tags"), (list, tuple))
        and "red_light_guard" in record["tags"]
        and "红灯只观察不追高" in str(record.get("summary") or "")
    ) else ""
    summary = _truncate_text(str(record.get("summary") or ""), SUMMARY_MAX_LEN, preserve_suffix=preserve_suffix)
    market_light = normalize_market_light(record.get("market_light"))
    if market_light is not None and market_light not in ALLOWED_MARKET_LIGHTS:
        market_light = None

    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id,
        "trade_date": trade_date,
        "timestamp": timestamp,
        "category": category,
        "source": source,
        "market_light": market_light,
        "tags": _dedupe_tags(record.get("tags")),
        "title": title,
        "summary": summary,
        "tickers": _sanitize_tickers(record.get("tickers")),
        "boards": _sanitize_boards(record.get("boards")),
        "artifact_url": sanitize_artifact_url(record.get("artifact_url")),
        "dedupe_key": dedupe_key,
    }


def _read_existing_records(path: Path) -> tuple[list[dict[str, Any]], int]:
    if not path.is_file():
        return [], 0
    records: list[dict[str, Any]] = []
    corrupt = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            corrupt += 1
            continue
        if isinstance(obj, dict):
            records.append(obj)
        else:
            corrupt += 1
    return records, corrupt


# ------------------------------------------------------------------ Core writer

def append_timeline_event(
    record: dict[str, Any],
    timeline_dir: Path | str | None = None,
    *,
    replace_on_dedupe: bool = False,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Validate, privacy-gate, deduplicate, bound, and atomically write 1 Schema v1 record."""
    if not isinstance(record, dict):
        raise ValueError("timeline record must be a JSON object")
    trade_date = validate_trade_date(record.get("trade_date"))
    tdir = resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
    day_path = timeline_file_path(trade_date, tdir)

    # Layer 1: raw input privacy gate (fail-closed before creating any directory or file).
    raw_hits = scan_timeline_privacy(record)
    if raw_hits:
        return {
            "written": False,
            "skipped": True,
            "blocked": True,
            "reason": "privacy_blocked",
            "privacy_hits": raw_hits,
            "path": str(day_path),
        }

    clean = _sanitize_record(record)
    serialized = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))

    # Layer 2: serialized final record privacy gate.
    final_hits = scan_timeline_privacy(clean)
    if final_hits:
        return {
            "written": False,
            "skipped": True,
            "blocked": True,
            "reason": "privacy_blocked",
            "privacy_hits": final_hits,
            "path": str(day_path),
        }

    encoded_line = (serialized + "\n").encode("utf-8")
    if len(encoded_line) > MAX_DAILY_BYTES:
        return {
            "written": False,
            "skipped": True,
            "blocked": False,
            "reason": "record_too_large",
            "dedupe_key": clean["dedupe_key"],
            "path": str(day_path),
        }

    with _timeline_lock(tdir):
        day_path = timeline_file_path(trade_date, tdir)
        records, _corrupt = _read_existing_records(day_path)
        dedupe_key = clean["dedupe_key"]
        existing_idx: int | None = None
        for idx, existing in enumerate(records):
            if existing.get("dedupe_key") == dedupe_key:
                existing_idx = idx
                break

        if existing_idx is not None and not replace_on_dedupe:
            return {
                "written": False,
                "skipped": True,
                "blocked": False,
                "reason": "duplicate_dedupe_key",
                "dedupe_key": dedupe_key,
                "event_id": records[existing_idx].get("event_id"),
                "path": str(day_path),
                "record_count": len(records),
            }

        if existing_idx is not None:
            records[existing_idx] = clean
        else:
            records.append(clean)

        truncated = False
        if len(records) > MAX_DAILY_RECORDS:
            records = records[-MAX_DAILY_RECORDS:]
            truncated = True

        lines = [json.dumps(rec, ensure_ascii=False, separators=(",", ":")) for rec in records]
        content = "\n".join(lines) + "\n"
        while len(content.encode("utf-8")) > MAX_DAILY_BYTES and len(records) > 1:
            records.pop(0)
            lines.pop(0)
            content = "\n".join(lines) + "\n"
            truncated = True

        atomic_write_text(day_path, content)
        return {
            "written": True,
            "skipped": False,
            "blocked": False,
            "reason": None,
            "event_id": clean["event_id"],
            "dedupe_key": dedupe_key,
            "path": str(day_path),
            "record_count": len(records),
            "truncated": truncated,
        }


# ------------------------------------------------------------------ Builders

def build_event_from_state_chain(
    observation: dict[str, Any],
    trade_date: str,
    *,
    market_light: Any = None,
    artifact_url: Any = None,
    source: str = "runtime_state_chain",
) -> dict[str, Any] | None:
    """Build a sanitized scheduled_brief record from a public state-chain observation."""
    if not isinstance(observation, dict):
        return None
    valid_date = validate_trade_date(trade_date)
    slot_norm = _normalize_slot(observation.get("slot"))
    slot_slug = re.sub(r"[^a-z0-9_-]+", "_", slot_norm.replace(":", "")).strip("_") or "slot"
    session_tag = f"session_{slot_slug}"
    timestamp = _normalize_timestamp(observation.get("captured_at"), valid_date, slot=slot_norm)

    flags = observation.get("flags") if isinstance(observation.get("flags"), dict) else None
    derived_light: Any = market_light
    if derived_light is None and flags:
        derived_light = flags.get("market_light")
        if derived_light is None and any(
            k in flags for k in ("red_breadth_hit", "red_relay_hit", "any_red_light_hit")
        ):
            if flags.get("red_breadth_hit") or flags.get("red_relay_hit") or (
                flags.get("any_red_light_hit")
                and not (
                    flags.get("red_break_hit")
                    and not flags.get("red_breadth_hit")
                    and not flags.get("red_relay_hit")
                )
            ):
                derived_light = "red"
            else:
                derived_light = "yellow"
    norm_light = normalize_market_light(derived_light)

    tags: list[str] = [session_tag]
    market_tags = observation.get("market_tags") if isinstance(observation.get("market_tags"), dict) else {}
    if market_tags.get("extreme_panic_tag") is True:
        tags.append("extreme_panic")
    if market_tags.get("microcap_stampede_risk") is True:
        tags.append("microcap_stampede_risk")
    if observation.get("degraded") is True:
        tags.append("degraded")

    # Public boards only (industry top 3, concept top 3, plus optional mainline).
    raw_boards: list[dict[str, Any]] = []
    sectors = observation.get("sectors") if isinstance(observation.get("sectors"), dict) else {}
    for bucket_name in ("industry", "concept"):
        bucket = sectors.get(bucket_name) if isinstance(sectors.get(bucket_name), dict) else {}
        for row in (bucket.get("top") or [])[:3]:
            if isinstance(row, dict):
                raw_boards.append({
                    "code": row.get("code"),
                    "name": row.get("name"),
                    "trigger_chg_pct": row.get("change_pct"),
                })
    mainline_code = sectors.get("mainline_code")
    mainline_name = sectors.get("mainline_name")
    if isinstance(mainline_code, str) and isinstance(mainline_name, str) and mainline_code and mainline_name:
        raw_boards.append({"code": mainline_code, "name": mainline_name, "trigger_chg_pct": None})
    boards = _sanitize_boards(raw_boards)[:6]

    # Never mix indices into tickers; only accept explicit public watch_tickers with role='watch'.
    watch_tickers: list[dict[str, Any]] = []
    if isinstance(observation.get("watch_tickers"), list):
        for item in observation["watch_tickers"]:
            if isinstance(item, dict):
                watch_tickers.append({
                    "code": item.get("code") or item.get("thscode"),
                    "name": item.get("name"),
                    "trigger_price": item.get("trigger_price"),
                    "ma10": item.get("ma10"),
                    "role": "watch",
                })
    tickers = _sanitize_tickers(watch_tickers, default_role="watch")

    parts: list[str] = []
    light_label = _MARKET_LIGHT_LABEL.get(norm_light)
    if norm_light is not None and light_label:
        parts.append(f"灯色{light_label}")

    breadth = observation.get("breadth") if isinstance(observation.get("breadth"), dict) else {}
    up = breadth.get("up")
    down = breadth.get("down")
    if _is_finite_num(up) and _is_finite_num(down):
        b_txt = f"涨{int(up)}/跌{int(down)}"
        down_ratio = _parse_finite_float(breadth.get("down_ratio"))
        if down_ratio is not None:
            pct_val = down_ratio * 100.0 if down_ratio <= 1.0 else down_ratio
            b_txt += f"（跌占比{pct_val:.1f}%）"
        parts.append(b_txt)
    median_pct = _parse_finite_float(breadth.get("median_pct"))
    if median_pct is not None:
        parts.append(f"中位数{median_pct:+.2f}%")
    amt_str = _format_amount_yi(breadth.get("turnover_yuan"))
    if amt_str:
        parts.append(f"成交{amt_str}")

    indices = observation.get("indices") if isinstance(observation.get("indices"), list) else []
    idx_parts: list[str] = []
    for row in indices[:2]:
        if not isinstance(row, dict):
            continue
        idx_name = _collapse_ws(row.get("name"))
        idx_chg = _parse_finite_float(row.get("change_pct"))
        if idx_name and idx_chg is not None:
            idx_parts.append(f"{idx_name}{idx_chg:+.2f}%")
    if idx_parts:
        parts.append("、".join(idx_parts))

    pools = observation.get("pools") if isinstance(observation.get("pools"), dict) else {}
    pool_parts: list[str] = []
    if _is_finite_num(pools.get("limit_up_count")):
        pool_parts.append(f"涨停{int(pools['limit_up_count'])}")
    if _is_finite_num(pools.get("limit_down_count")):
        pool_parts.append(f"跌停{int(pools['limit_down_count'])}")
    br = _parse_finite_float(pools.get("break_rate"))
    if br is not None:
        br_pct = br * 100.0 if br <= 1.0 else br
        pool_parts.append(f"炸板率{br_pct:.1f}%")
    if pool_parts:
        parts.append("/".join(pool_parts))

    if market_tags.get("extreme_panic_tag") is True:
        parts.append("极端恐慌")
    if boards:
        lead_names = [b["name"] for b in boards[:3] if b.get("name")]
        if lead_names:
            parts.append("领涨:" + "/".join(lead_names))

    title = _SLOT_TITLES.get(slot_norm, f"{slot_norm} 盘面观察")
    summary = _truncate_text("，".join(parts) or f"{valid_date} {slot_norm} 公开盘面观测", SUMMARY_MAX_LEN)
    dedupe_key = f"state_chain:{valid_date}:{slot_norm}"
    resolved_artifact = sanitize_artifact_url(
        artifact_url if artifact_url is not None else observation.get("artifact_url")
    )
    eff_source = source if source in ALLOWED_SOURCES else "runtime_state_chain"

    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": _make_event_id(valid_date, timestamp, dedupe_key),
        "trade_date": valid_date,
        "timestamp": timestamp,
        "category": "scheduled_brief",
        "source": eff_source,
        "market_light": norm_light,
        "tags": _dedupe_tags(tags),
        "title": title,
        "summary": summary,
        "tickers": tickers,
        "boards": boards,
        "artifact_url": resolved_artifact,
        "dedupe_key": dedupe_key,
    }


def build_event_from_sentinel_event(
    event: dict[str, Any],
    *,
    source: str = "runtime_intraday_sentinel",
) -> dict[str, Any] | None:
    """Build a strictly allowlisted, template-sanitized timeline record from a sentinel event.

    Explicitly filters out portfolio_negative_alpha, ma_cache_missing, and finagent_offline.
    For position_defense, ONLY public quote/MA/drawdown fields are read and formatted via
    a fixed template; private fields (cost, shares, pnl, weight, account_id, etc.) are never read.
    """
    if not isinstance(event, dict):
        return None
    ev_type = str(event.get("event_type") or "").strip()
    if ev_type in FILTERED_SENTINEL_EVENT_TYPES:
        return None
    event_id = _collapse_ws(event.get("event_id"))
    if not event_id:
        return None
    raw_date = event.get("trade_date")
    try:
        valid_date = validate_trade_date(raw_date)
    except ValueError:
        return None

    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    raw_ts = event.get("acked_at") or event.get("created_at") or payload.get("snapshot_time")
    timestamp = _normalize_timestamp(raw_ts, valid_date)
    dedupe_key = f"sentinel:{event_id}"
    eff_source = source if source in ALLOWED_SOURCES else "runtime_intraday_sentinel"
    resolved_artifact = sanitize_artifact_url(payload.get("artifact_url") or event.get("artifact_url"))

    if ev_type == "position_defense":
        norm_code = normalize_stock_code(payload.get("thscode") or payload.get("code"))
        if not norm_code:
            return None
        bare_code = norm_code[:6]
        name = _collapse_ws(payload.get("name")) or bare_code
        cur = _parse_positive_float(payload.get("cur"))
        if cur is None:
            cur = _parse_positive_float(payload.get("price"))
        if cur is None:
            cur = _parse_positive_float(payload.get("last"))
        pct = _parse_finite_float(payload.get("pct"))
        if pct is None:
            pct = _parse_finite_float(payload.get("change_pct"))
        ma10 = _parse_positive_float(payload.get("ma10"))
        dd = _parse_finite_float(payload.get("drawdown_from_high_pct"))
        if dd is None:
            dd = _parse_finite_float(payload.get("drawdown_pct"))
        market_light = normalize_market_light(payload.get("regime_light") or payload.get("market_light"))

        # Strict public price/volume condition tags only (drop private stop/pnl/profit types).
        tags: list[str] = []
        raw_conds = payload.get("conditions")
        if isinstance(raw_conds, list):
            for cond in raw_conds:
                if isinstance(cond, dict):
                    mapped_tag = _DEFENSE_PUBLIC_CONDITION_TAGS.get(str(cond.get("type") or ""))
                    if mapped_tag:
                        tags.append(mapped_tag)

        # Deterministic public-only summary template (zero private payload leakage).
        detail_parts: list[str] = []
        if cur is not None:
            price_txt = f"现价 {cur:.2f}"
            if pct is not None:
                price_txt += f"（{pct:+.2f}%）"
            detail_parts.append(price_txt)
        if dd is not None:
            detail_parts.append(f"较日高回撤 {abs(dd):.2f}%")
        if ma10 is not None:
            detail_parts.append(f"MA10 {ma10:.2f}")
        if detail_parts:
            summary_raw = f"{name}({bare_code}) 触发盘中防线关注：" + "，".join(detail_parts)
        else:
            summary_raw = f"{name}({bare_code}) 触发盘中防线关注（仅公开行情观察）"

        return {
            "schema_version": SCHEMA_VERSION,
            "event_id": _make_event_id(valid_date, timestamp, dedupe_key),
            "trade_date": valid_date,
            "timestamp": timestamp,
            "category": "sentinel_defense",
            "source": eff_source,
            "market_light": market_light,
            "tags": _dedupe_tags(tags),
            "title": _truncate_text(f"{name}({bare_code}) 盘中防线关注", TITLE_MAX_LEN),
            "summary": _truncate_text(summary_raw, SUMMARY_MAX_LEN),
            "tickers": [{
                "code": norm_code,
                "name": name[:32],
                "trigger_price": cur,
                "ma10": ma10,
                "role": "watch",
            }],
            "boards": [],
            "artifact_url": resolved_artifact,
            "dedupe_key": dedupe_key,
        }

    if ev_type in ("market_light_shift", "market_light_change"):
        from_light = normalize_market_light(payload.get("from_light"))
        to_light = normalize_market_light(payload.get("to_light"))
        trigger_reason = str(payload.get("trigger_reason") or "").strip()
        decliner = _parse_finite_float(payload.get("decliner_share_pct"))
        median_ret = _parse_finite_float(payload.get("median_daily_return_pct"))

        tags = []
        if trigger_reason == "p90_ice_point" or (
            decliner is not None and decliner > 83.0 and median_ret is not None and median_ret <= -2.1
        ):
            tags.append("extreme_panic")
        if to_light == "yellow_intraday_repair":
            tags.append("intraday_repair")
        elif to_light == "red":
            tags.append("red_light")
        if trigger_reason and _SAFE_ASCII_TAG_RE.fullmatch(trigger_reason):
            tags.append(trigger_reason)

        from_cn = _MARKET_LIGHT_LABEL.get(from_light, "未知")
        to_cn = _MARKET_LIGHT_LABEL.get(to_light, "未知")
        parts = [f"市场灯色由{from_cn}切换至{to_cn}"]
        if decliner is not None:
            parts.append(f"下跌占比 {decliner:.2f}%")
        if median_ret is not None:
            parts.append(f"全A中位数 {median_ret:+.2f}%")
        if trigger_reason:
            parts.append(f"触发={trigger_reason}")
        return {
            "schema_version": SCHEMA_VERSION,
            "event_id": _make_event_id(valid_date, timestamp, dedupe_key),
            "trade_date": valid_date,
            "timestamp": timestamp,
            "category": "sentinel_light",
            "source": eff_source,
            "market_light": to_light,
            "tags": _dedupe_tags(tags),
            "title": _truncate_text(f"盘中市场灯色切换：{from_cn} → {to_cn}", TITLE_MAX_LEN),
            "summary": _truncate_text("，".join(parts), SUMMARY_MAX_LEN),
            "tickers": [],
            "boards": [],
            "artifact_url": resolved_artifact,
            "dedupe_key": dedupe_key,
        }

    if ev_type in ("catalyst_alert", "catalyst_burst"):
        # Never read matched_symbols[].is_held!
        raw_tickers: list[dict[str, Any]] = []
        matched_syms = payload.get("matched_symbols")
        if isinstance(matched_syms, list):
            for item in matched_syms:
                if isinstance(item, dict):
                    raw_tickers.append({
                        "code": item.get("thscode") or item.get("code") or item.get("code6"),
                        "name": item.get("name") or "",
                        "trigger_price": item.get("trigger_price"),
                        "ma10": item.get("ma10"),
                        "role": "watch",
                    })
        if isinstance(payload.get("tickers"), list):
            for item in payload["tickers"]:
                if isinstance(item, dict):
                    raw_tickers.append({
                        "code": item.get("thscode") or item.get("code") or item.get("code6"),
                        "name": item.get("name") or "",
                        "trigger_price": item.get("trigger_price"),
                        "ma10": item.get("ma10"),
                        "role": "watch",
                    })
        tickers = _sanitize_tickers(raw_tickers, default_role="watch")
        theme = _collapse_ws(payload.get("theme"))
        match_kind = str(payload.get("match_kind") or "").strip()
        trigger_mode = str(payload.get("trigger_mode") or "").strip()
        tags = []
        if match_kind and _SAFE_ASCII_TAG_RE.fullmatch(match_kind):
            tags.append(match_kind)
        if trigger_mode and _SAFE_ASCII_TAG_RE.fullmatch(trigger_mode):
            tags.append(trigger_mode)

        if theme:
            title = f"盘中催化：{theme}"
        elif tickers:
            t0 = tickers[0]
            label = f"{t0['name']}({t0['code'][:6]})" if t0.get("name") else t0["code"][:6]
            title = f"盘中催化：{label}"
        else:
            title = "盘中突发催化"

        parts = []
        if theme:
            parts.append(f"主题{theme}")
        distinct_authors = payload.get("distinct_authors_30m")
        if _is_finite_num(distinct_authors):
            parts.append(f"30m独立作者{int(distinct_authors)}位")
        verbs = payload.get("hard_catalyst_verbs")
        if isinstance(verbs, list) and verbs:
            parts.append("动词:" + "/".join(_collapse_ws(str(v)) for v in verbs[:4] if v))
        excerpt = _collapse_ws(payload.get("excerpt"))
        if excerpt:
            parts.append(excerpt)

        return {
            "schema_version": SCHEMA_VERSION,
            "event_id": _make_event_id(valid_date, timestamp, dedupe_key),
            "trade_date": valid_date,
            "timestamp": timestamp,
            "category": "sentinel_catalyst",
            "source": eff_source,
            "market_light": normalize_market_light(payload.get("market_light")),
            "tags": _dedupe_tags(tags),
            "title": _truncate_text(title, TITLE_MAX_LEN),
            "summary": _truncate_text("，".join(parts) or title, SUMMARY_MAX_LEN),
            "tickers": tickers,
            "boards": [],
            "artifact_url": resolved_artifact,
            "dedupe_key": dedupe_key,
        }

    if ev_type == "sector_mainline_surge":
        board_code = _collapse_ws(payload.get("code"))
        board_name = _collapse_ws(payload.get("name"))
        channel = str(payload.get("trigger_channel") or "").strip()
        is_4b = channel == "counter_trend_alpha"
        red_guard = payload.get("red_light_guard") is True
        market_light = normalize_market_light(payload.get("market_light"))

        tags = ["counter_trend_alpha" if is_4b else "mainline_15m_surge"]
        if red_guard:
            tags.append("red_light_guard")

        daily_chg = _parse_finite_float(payload.get("daily_change_pct"))
        abs_ret = _parse_finite_float(payload.get("absolute_return_pct"))
        trigger_chg = daily_chg if daily_chg is not None else abs_ret
        boards = (
            _sanitize_boards([{"code": board_code, "name": board_name, "trigger_chg_pct": trigger_chg}])
            if board_code and board_name
            else []
        )

        raw_leaders: list[dict[str, Any]] = []
        for field in ("tickers", "leaders"):
            if isinstance(payload.get(field), list):
                for item in payload[field]:
                    if isinstance(item, dict):
                        raw_leaders.append({
                            "code": item.get("thscode") or item.get("code") or item.get("code6"),
                            "name": item.get("name") or "",
                            "trigger_price": item.get("trigger_price") or item.get("price"),
                            "ma10": item.get("ma10"),
                            "role": "sector_leader",
                        })
        tickers = _sanitize_tickers(raw_leaders, default_role="sector_leader")

        prefix = "逆势主线" if is_4b else "主线加速"
        label = f"{board_name}({board_code})" if board_code else (board_name or "板块")
        title = f"{prefix}：{label}"

        parts = [f"{prefix} {label}"]
        if trigger_chg is not None:
            parts.append(f"当日 {trigger_chg:+.2f}%")
        alpha = _parse_finite_float(payload.get("alpha_pct"))
        rel = _parse_finite_float(payload.get("relative_strength_pct"))
        if is_4b and alpha is not None:
            parts.append(f"超额 {alpha:+.2f}pp")
        elif rel is not None:
            parts.append(f"相对强度 {rel:+.2f}pp")
        elif alpha is not None:
            parts.append(f"超额 {alpha:+.2f}pp")
        amt_yi = _parse_finite_float(payload.get("amount_yi"))
        if amt_yi is not None:
            parts.append(f"成交 {amt_yi:.1f}亿")
        cat_cnt = payload.get("finagent_catalyst_count")
        if _is_finite_num(cat_cnt):
            parts.append(f"24h催化作者 {int(cat_cnt)}")
        guard_suffix = "；红灯只观察不追高" if red_guard else ""
        summary = _truncate_text("，".join(parts), SUMMARY_MAX_LEN, preserve_suffix=guard_suffix)

        return {
            "schema_version": SCHEMA_VERSION,
            "event_id": _make_event_id(valid_date, timestamp, dedupe_key),
            "trade_date": valid_date,
            "timestamp": timestamp,
            "category": "sentinel_mainline",
            "source": eff_source,
            "market_light": market_light,
            "tags": _dedupe_tags(tags),
            "title": _truncate_text(title, TITLE_MAX_LEN),
            "summary": summary,
            "tickers": tickers,
            "boards": boards,
            "artifact_url": resolved_artifact,
            "dedupe_key": dedupe_key,
        }

    return None


# ------------------------------------------------------------------ Lock-free mirror helpers

def mirror_state_chain_observation(
    observation: dict[str, Any],
    *,
    market_light: Any = None,
    artifact_url: Any = None,
    timeline_dir: Path | str | None = None,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Mirror 1 sanitized state-chain observation into the timeline feed (upsert by slot)."""
    if not isinstance(observation, dict):
        return {"written": False, "skipped": True, "reason": "invalid_observation"}
    trade_date = str(observation.get("trade_date") or "")
    rec = build_event_from_state_chain(
        observation,
        trade_date,
        market_light=market_light,
        artifact_url=artifact_url,
        source="runtime_state_chain",
    )
    if rec is None:
        return {"written": False, "skipped": True, "reason": "empty_record"}
    return append_timeline_event(
        rec,
        timeline_dir=timeline_dir,
        runtime_dir=runtime_dir,
        replace_on_dedupe=True,
    )


def mirror_sentinel_delivered_event(
    event: dict[str, Any],
    *,
    timeline_dir: Path | str | None = None,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Mirror 1 delivered sentinel event into the timeline feed (filtered types skipped)."""
    if not isinstance(event, dict):
        return {"written": False, "skipped": True, "reason": "invalid_event"}
    status = event.get("status")
    if status is not None and str(status).strip().lower() != "delivered":
        return {"written": False, "skipped": True, "reason": "non_delivered_status"}
    ev_type = str(event.get("event_type") or "").strip()
    if ev_type in FILTERED_SENTINEL_EVENT_TYPES:
        return {
            "written": False,
            "skipped": True,
            "reason": "filtered_event_type",
            "event_type": ev_type,
        }
    rec = build_event_from_sentinel_event(event, source="runtime_intraday_sentinel")
    if rec is None:
        return {"written": False, "skipped": True, "reason": "unsupported_event", "event_type": ev_type}
    return append_timeline_event(
        rec,
        timeline_dir=timeline_dir,
        runtime_dir=runtime_dir,
        replace_on_dedupe=False,
    )


# ------------------------------------------------------------------ Backfill & Inspect

def backfill_trade_date(
    trade_date: str,
    *,
    state_chain_dir: Path | str,
    sentinel_dir: Path | str,
    timeline_dir: Path | str,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Read-only sanitized backfill from existing state_chain JSONL and delivered sentinel archive."""
    valid_date = validate_trade_date(trade_date)
    sc_dir = Path(state_chain_dir).expanduser().resolve()
    sn_dir = Path(sentinel_dir).expanduser().resolve()
    tdir = resolve_timeline_dir(timeline_dir)
    day_path = timeline_file_path(valid_date, tdir)

    candidates_by_slot: dict[str, dict[str, Any]] = {}
    sentinel_candidates: list[dict[str, Any]] = []
    filtered_events = 0
    sentinel_skipped_status = 0
    skipped_unsupported = 0
    parse_errors = 0

    sc_file = sc_dir / f"{valid_date}.jsonl"
    if sc_file.is_file():
        obs_rows, corrupt = _read_existing_records(sc_file)
        parse_errors += corrupt
        for obs in obs_rows:
            if str(obs.get("trade_date") or "") != valid_date:
                continue
            rec = build_event_from_state_chain(obs, valid_date, source="backfill_cli")
            if rec is not None:
                candidates_by_slot[rec["dedupe_key"]] = rec

    archive_dir = sn_dir / "archive"
    if archive_dir.is_dir():
        for entry in sorted(archive_dir.glob("*.json")):
            if not entry.is_file():
                continue
            try:
                ev = json.loads(entry.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                parse_errors += 1
                continue
            if not isinstance(ev, dict):
                parse_errors += 1
                continue
            if str(ev.get("trade_date") or "") != valid_date:
                continue
            if str(ev.get("status") or "").strip().lower() != "delivered":
                sentinel_skipped_status += 1
                continue
            ev_type = str(ev.get("event_type") or "").strip()
            if ev_type in FILTERED_SENTINEL_EVENT_TYPES:
                filtered_events += 1
                continue
            rec = build_event_from_sentinel_event(ev, source="backfill_cli")
            if rec is None:
                skipped_unsupported += 1
                continue
            sentinel_candidates.append(rec)

    all_candidates = [*candidates_by_slot.values(), *sentinel_candidates]
    all_candidates.sort(key=lambda r: (str(r.get("timestamp") or ""), str(r.get("dedupe_key") or "")))

    written = 0
    would_write = 0
    skipped_duplicate = 0
    privacy_blocked = 0
    blocked_reasons: list[dict[str, Any]] = []

    if dry_run:
        existing_records, _ = _read_existing_records(day_path)
        seen_keys = {str(r.get("dedupe_key") or "") for r in existing_records if r.get("dedupe_key")}
        for cand in all_candidates:
            hits = scan_timeline_privacy(cand)
            if hits:
                privacy_blocked += 1
                blocked_reasons.append({"dedupe_key": cand.get("dedupe_key"), "hits": hits})
                continue
            try:
                clean = _sanitize_record(cand)
            except ValueError:
                parse_errors += 1
                continue
            final_hits = scan_timeline_privacy(clean)
            if final_hits:
                privacy_blocked += 1
                blocked_reasons.append({"dedupe_key": clean.get("dedupe_key"), "hits": final_hits})
                continue
            dk = clean["dedupe_key"]
            if dk in seen_keys:
                skipped_duplicate += 1
                continue
            seen_keys.add(dk)
            would_write += 1
    else:
        for cand in all_candidates:
            try:
                res = append_timeline_event(cand, timeline_dir=tdir, replace_on_dedupe=False)
            except ValueError:
                parse_errors += 1
                continue
            if res.get("written"):
                written += 1
            elif res.get("blocked"):
                privacy_blocked += 1
                blocked_reasons.append({"dedupe_key": cand.get("dedupe_key"), "hits": res.get("privacy_hits", [])})
            elif res.get("reason") == "duplicate_dedupe_key":
                skipped_duplicate += 1

    return {
        "trade_date": valid_date,
        "dry_run": dry_run,
        "path": str(day_path),
        "candidates": len(all_candidates),
        "written": written,
        "would_write": would_write,
        "skipped_duplicate": skipped_duplicate,
        "privacy_blocked": privacy_blocked,
        "blocked_reasons": blocked_reasons,
        "filtered_events": filtered_events,
        "sentinel_skipped_status": sentinel_skipped_status,
        "skipped_unsupported": skipped_unsupported,
        "parse_errors": parse_errors,
    }


def inspect_trade_date(
    trade_date: str,
    *,
    timeline_dir: Path | str | None = None,
    runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Read-only summary of record count, market-light transition chain, and privacy audit."""
    valid_date = validate_trade_date(trade_date)
    tdir = resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
    day_path = timeline_file_path(valid_date, tdir)
    if not day_path.is_file():
        return {
            "trade_date": valid_date,
            "path": str(day_path),
            "exists": False,
            "record_count": 0,
            "corrupt_lines": 0,
            "file_bytes": 0,
            "category_counts": {},
            "light_chain": [],
            "privacy_ok": True,
            "privacy_violations": [],
        }

    records, corrupt = _read_existing_records(day_path)
    file_bytes = day_path.stat().st_size
    category_counts: dict[str, int] = {}
    light_chain: list[str] = []
    privacy_violations: list[dict[str, Any]] = []

    for rec in records:
        cat = str(rec.get("category") or "unknown")
        category_counts[cat] = category_counts.get(cat, 0) + 1
        light = normalize_market_light(rec.get("market_light"))
        if light is not None and (not light_chain or light_chain[-1] != light):
            light_chain.append(light)
        hits = scan_timeline_privacy(rec)
        if hits:
            privacy_violations.append({"event_id": rec.get("event_id"), "hits": hits})

    return {
        "trade_date": valid_date,
        "path": str(day_path),
        "exists": True,
        "record_count": len(records),
        "corrupt_lines": corrupt,
        "file_bytes": file_bytes,
        "category_counts": category_counts,
        "light_chain": light_chain,
        "privacy_ok": len(privacy_violations) == 0,
        "privacy_violations": privacy_violations,
    }


# ------------------------------------------------------------------ CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Sanitized trade timeline JSONL feed producer (Schema v1, privacy-gated)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_backfill = sub.add_parser(
        "backfill",
        help="Read-only sanitized backfill from state_chain JSONL and delivered sentinel archive",
    )
    p_backfill.add_argument("--trade-date", required=True, help="Target trade date YYYY-MM-DD")
    p_backfill.add_argument("--timeline-dir", default=None, help=f"Override timeline dir (default ${ENV_TIMELINE_DIR} or ~/.local/share/modebot-intraday/timeline)")
    p_backfill.add_argument("--state-chain-dir", default=None, help="Override state chain dir (default ~/.local/share/modebot-intraday)")
    p_backfill.add_argument("--sentinel-dir", default=None, help="Override sentinel state dir (default ~/.local/share/modebot-intraday/sentinel)")
    p_backfill.add_argument("--dry-run", action="store_true", help="Audit and count without creating directories or writing JSONL")

    p_inspect = sub.add_parser(
        "inspect",
        help="Read-only inspect of record count, light chain, and privacy self-check",
    )
    p_inspect.add_argument("--trade-date", required=True, help="Target trade date YYYY-MM-DD")
    p_inspect.add_argument("--timeline-dir", default=None, help=f"Override timeline dir (default ${ENV_TIMELINE_DIR} or ~/.local/share/modebot-intraday/timeline)")

    args = parser.parse_args(argv)
    try:
        if args.command == "backfill":
            default_rt = resolve_runtime_dir(None)
            sc_dir = Path(args.state_chain_dir).expanduser().resolve() if args.state_chain_dir else default_rt
            sn_dir = Path(args.sentinel_dir).expanduser().resolve() if args.sentinel_dir else (default_rt / "sentinel")
            tdir = resolve_timeline_dir(args.timeline_dir)
            result = backfill_trade_date(
                args.trade_date,
                state_chain_dir=sc_dir,
                sentinel_dir=sn_dir,
                timeline_dir=tdir,
                dry_run=bool(args.dry_run),
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0

        result = inspect_trade_date(args.trade_date, timeline_dir=args.timeline_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
