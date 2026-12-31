#!/usr/bin/env python3
"""Deterministic, stdlib-only, privacy-gated trade timeline JSONL feed producer.

Writes Schema v1 events to ~/.local/share/modebot-intraday/timeline/YYYY-MM-DD.jsonl
(override via custom runtime_dir, MODEBOT_TIMELINE_DIR, or --timeline-dir; never in Git).
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import errno
import fcntl
import hashlib
import json
import math
import os
import re
import stat
import sys
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterator

from runtime_calendar import (
    SHANGHAI, _is_inside_git_repo,
    atomic_write_text, ensure_private_dir, resolve_runtime_dir,
)
from runtime_feishu_deliver import scan_privacy
from runtime_regime_context import (
    DEFAULT_SECTOR_HEATMAP_URL,
    LOOPBACK_HOSTS,
    fetch_loopback_json,
    validate_loopback_base_url,
)
from runtime_sector_counter_trend import (
    BOARD_LEADERS_LIMIT,
    BOARD_LEADERS_MAX_TIMEOUT_SEC,
    ENV_SECTOR_HEATMAP_BASE_URL,
    clean_stock_name,
    fetch_board_top_leaders,
    format_top_leaders_line,
    is_st_delisting_or_pt_name,
    normalize_stock_code,
)

BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC = 1.0
BATCH_QUOTE_NAMES_MAX_CODES = 50
normalize_a_stock_code = normalize_stock_code

SCHEMA_VERSION = 1
ENV_TIMELINE_DIR = "MODEBOT_TIMELINE_DIR"
MAX_DAILY_RECORDS = 500
MAX_DAILY_BYTES = 2 * 1024 * 1024
SUMMARY_MAX_LEN = 240
TITLE_MAX_LEN = 120
MAX_TICKERS = 10
MAX_BOARDS = 10
_CTX_WINDOW = 16

ALLOWED_CATEGORIES = frozenset({"scheduled_brief", "sentinel_defense", "sentinel_light", "sentinel_catalyst", "sentinel_mainline"})
ALLOWED_SOURCES = frozenset({
    "runtime_intraday_sentinel",
    "runtime_state_chain",
    "backfill_cli",
    "scheduled_cli",
    "pre_market_brief",
    "auction_brief",
})
ALLOWED_NAMED_SLOTS = frozenset({
    "pre_market", "auction", "open", "morning", "midday", "afternoon", "close", "post_market", "evening",
})
ALLOWED_MARKET_LIGHTS = frozenset({"green", "yellow", "yellow_intraday_repair", "red"})
ALLOWED_TICKER_ROLES = frozenset({"watch", "sector_leader"})
FILTERED_SENTINEL_EVENT_TYPES = frozenset({"portfolio_negative_alpha", "ma_cache_missing", "finagent_offline"})
SCHEMA_KEYS = (
    "schema_version", "event_id", "trade_date", "timestamp", "category", "source", "market_light",
    "tags", "title", "summary", "tickers", "boards", "artifact_url", "dedupe_key",
)

TRADE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SLOT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})")
_EMIT_SLOT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$", re.ASCII)
_ISO_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|z|[+-]\d{2}:\d{2})?$")
_CANONICAL_CST_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+08:00$")
_SAFE_ASCII_TAG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
_WS_RE = re.compile(r"\s+")
_CTRL_OR_WS_RE = re.compile(r"[\s\x00-\x1f\x7f]")

TIMELINE_EXTRA_PRIVATE_KEYS = frozenset({
    "qty", "shares", "position_pct", "holding_pct", "sellable_qty", "available_qty",
    "avg_cost", "buy_price", "sell_price", "cost_basis", "realized_pnl", "floating_pnl", "is_held",
})
TIMELINE_EXTRA_PRIVATE_PHRASES = (
    "持仓成本", "持仓市值", "持仓股数", "持股数量", "我的持仓", "实盘仓位", "个人仓位",
    "账户总资产", "可用资金", "可卖股数", "当日浮盈", "当日浮亏", "账户浮盈", "账户浮亏",
    "成本价", "买入均价", "卖出均价", "硬止损价", "硬止损位", "市值占比", "持仓占比",
    "账户ID", "账户编号", "资金账号", "券商账号",
)
_ACCOUNT_ID_RE = re.compile(
    r"(?:(?:账户|账号)\s*(?:id|号|编号)?\s*[:：#]?\s*[A-Za-z0-9_-]*"
    r"|\baccount(?:_id|\s*(?:id|no\.?|number))\b\s*[:=#]?\s*[A-Za-z0-9_-]*)",
    re.IGNORECASE,
)
_PRIVATE_KV_RE = re.compile(
    r"\b(?:weight_pct|position_pct|holding_pct|sellable_qty|available_qty|avg_cost|"
    r"cost_basis|realized_pnl|floating_pnl|buy_price|sell_price|is_held)\b"
    r"|\b(?:cost|cost_price|pnl|unrealized_pnl|quantity|qty|market_value|shares|"
    r"position_pct|weight_pct|account_id)\s*[:=\s]\s*[+-]?\d",
    re.IGNORECASE,
)
_UNIT_PRICE_NEG_LA = r"(?!\s*(?:[千万亿])?(?:元|RMB|CNY)?\s*/(?:吨|千克|公斤|克|升|桶|辆|台|套|平|瓦|W|kWh))"
_PRIVATE_CN_SHORTHAND_RE = re.compile(
    r"(?:(?:买入|持仓|摊薄)?成本\s*[:：]?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?!,\d{3})(?:\.\d+)?(?![\d.])"
    + _UNIT_PRICE_NEG_LA
    + r"|硬?止损(?:位|价)?\s*[:：]?\s*\d"
    r"|(?:浮盈|浮亏)\s*[:：]?\s*[+-]?\d"
    r"|(?:仓位|持仓占比|实盘仓位)\s*[:：]?\s*\d+(?:\.\d+)?\s*%?)",
    re.IGNORECASE,
)
_PNL_AMOUNT_RE = re.compile(
    r"(?:盈利|亏损|收益)\s*[:：]?\s*[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?!,\d{3})(?:\.\d+)?(?![\d.])\s*(?:[千万亿])?(?:元|RMB|CNY)"
    r"(?!器件|宇宙|素|旦|宵|朝|代|年|\s*/(?:吨|千克|公斤|克|升|桶|辆|台|套|平|瓦|W|kWh))",
    re.IGNORECASE,
)
_CLAUSE_SPLIT_RE = re.compile(r"[。！？；;，,、\n]")
_PUBLIC_EARNINGS_SUBJECT_RE = re.compile(
    r"(?:公司|预计|预增|预亏|预告|快报|年报|中报|季报|一季报|三季报|归母|净利润|扣非|业绩|板块|行业|同比|环比|营收|上市公司|龙头|单车|单机|单吨)"
)
_STRONG_PRIVATE_OWNER_RE = re.compile(r"(?:我的|(?<![自你他她])我|个人|实盘|账户|账号|持仓|持股|本金|仓位)")
_PRIVATE_CTX_ANCHOR_RE = re.compile(r"(?:持仓|持股|成本|浮盈|浮亏|账户|账号|总资产|可用资金|本金|可卖|实盘|我的)")
_PUBLIC_HOLDER_ANCHOR_RE = re.compile(
    r"(?P<prefix>(?:大股东|控股股东|外资|北向|公募|机构|基金|险资|ETF)"
    r"(?:拟增持|拟减持|增持|减持|新进|合计|累计|最新|披露|加仓|减仓|调整)?)(?P<anchor>持股|持仓)",
    re.IGNORECASE,
)
_YUAN_QTY_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:[千万])?(?:元|RMB|CNY)"
    r"(?!器件|宇宙|素|旦|宵|朝|代|年|\s*/(?:吨|千克|公斤|克|升|桶|辆|台|套|平|瓦|W|kWh))",
    re.IGNORECASE,
)
_SHARE_QTY_RE = re.compile(
    r"(?<!\d)(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*(?:[千万])?(?:股|手)"
)

_MARKET_LIGHT_MAP = {
    "green": "green", "绿灯": "green", "yellow": "yellow", "黄灯": "yellow",
    "yellow_intraday_repair": "yellow_intraday_repair", "黄灯修复": "yellow_intraday_repair",
    "red": "red", "红灯": "red", "red_defense": "red",
}
_MARKET_LIGHT_LABEL = {"green": "绿灯", "yellow": "黄灯", "yellow_intraday_repair": "黄灯盘中修复", "red": "红灯", None: "未知"}
_DEFENSE_PUBLIC_TAGS = {
    "limit_down": "limit_down", "limit_up": "limit_up", "board_rapid_move": "rapid_move",
    "trend_below_ma10": "below_ma10", "active_drawdown_from_high": "intraday_drawdown",
}
_SLOT_TITLES = {
    "09:26": "09:26 集合竞价速报", "10:30": "10:30 早盘盘面观察", "11:30": "11:30 午盘盘面小结",
    "14:40": "14:40 尾盘盘面观察", "15:00": "15:00 收盘盘面总结", "20:00": "20:00 盘后深度复盘",
}
_THREAD_LOCK = threading.Lock()


def _is_num(v: Any) -> bool: return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
def _ws(t: Any) -> str: return _WS_RE.sub(" ", t).strip() if isinstance(t, str) else ""
def _dump(rec: dict[str, Any]) -> str: return json.dumps(rec, ensure_ascii=False, separators=(",", ":"))


def _fnum(v: Any) -> float | None:
    if _is_num(v): return float(v)
    if isinstance(v, str) and v.strip():
        try: return n if math.isfinite(n := float(v.strip())) else None
        except ValueError: return None
    return None


def _pnum(v: Any) -> float | None:
    if (n := _fnum(v)) is None:
        return None
    r = round(n, 4)
    return r if r > 0.0 else None


def _fmt_yi(yuan: Any) -> str | None:
    val = _fnum(yuan)
    if val is None or val <= 0.0: return None
    yi = val / 1e8
    return f"{yi / 10000.0:.2f}万亿" if yi >= 10000.0 else f"{yi:.1f}亿"


def _truncate_text(text: str, max_len: int, *, preserve_suffix: str = "") -> str:
    clean, suffix = _ws(text), _ws(preserve_suffix)
    if suffix:
        core = suffix.lstrip("；;，, ")
        if core: clean = clean.replace(suffix, "").replace(core, "").rstrip("；;，, ")
        avail = max(0, max_len - len(suffix))
        if len(clean) > avail: clean = (clean[: avail - 1].rstrip("；;，, ") + "…") if avail > 1 else clean[:avail]
        return f"{clean}{suffix}"[:max_len]
    return clean if len(clean) <= max_len else ((clean[: max_len - 1].rstrip() + "…") if max_len > 1 else clean[:max_len])


def _dedupe_tags(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple)): return []
    out: list[str] = []
    for item in raw:
        if (s := _ws(str(item)) if item is not None else "") and s not in out:
            out.append(s[:48])
            if len(out) >= 16: break
    return out


def validate_trade_date(trade_date: Any) -> str:
    if not isinstance(trade_date, str) or not TRADE_DATE_RE.fullmatch(trade_date):
        raise ValueError("invalid trade_date (expected YYYY-MM-DD)")
    try:
        dt.date.fromisoformat(trade_date)
    except ValueError as exc:
        raise ValueError("invalid trade_date calendar value") from exc
    return trade_date


def resolve_timeline_dir(timeline_dir: str | Path | None = None, *, runtime_dir: str | Path | None = None) -> Path:
    """Priority: explicit timeline_dir > custom runtime_dir > MODEBOT_TIMELINE_DIR > default."""
    env_timeline = (os.environ.get(ENV_TIMELINE_DIR) or "").strip()
    if timeline_dir is not None:
        tl_str = str(timeline_dir).strip()
        if not tl_str:
            raise ValueError("timeline_dir must be a non-empty path")
        target = Path(tl_str).expanduser().resolve()
    elif runtime_dir is not None:
        rt_str = str(runtime_dir).strip()
        if not rt_str:
            raise ValueError("runtime_dir must be a non-empty path")
        rt_resolved = Path(rt_str).expanduser().resolve()
        if env_timeline:
            try:
                default_rt: Path | None = resolve_runtime_dir(None)
            except ValueError:
                default_rt = None
            target = Path(env_timeline).expanduser().resolve() if (default_rt is not None and rt_resolved == default_rt) else (rt_resolved / "timeline")
        else:
            target = rt_resolved / "timeline"
    elif env_timeline:
        target = Path(env_timeline).expanduser().resolve()
    else:
        target = resolve_runtime_dir(None) / "timeline"
    if _is_inside_git_repo(target):
        raise ValueError("timeline directory must be outside any git repository")
    return target


def timeline_file_path(trade_date: str, timeline_dir: Path) -> Path:
    base, cand = timeline_dir.expanduser().resolve(), timeline_dir.expanduser().resolve() / f"{validate_trade_date(trade_date)}.jsonl"
    if cand.is_symlink(): raise ValueError("refusing symlink timeline file")
    resolved = cand.resolve()
    if resolved.parent != base or not resolved.is_relative_to(base):
        raise ValueError("timeline path escapes timeline directory")
    return resolved


@contextlib.contextmanager
def _timeline_lock(timeline_dir: Path) -> Iterator[None]:
    ensure_private_dir(timeline_dir)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    with _THREAD_LOCK:
        fd = os.open(timeline_dir / ".timeline.lock", flags, 0o600)
        try:
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            try: yield
            finally: fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _iter_kv(node: Any) -> Iterator[tuple[str, str]]:
    if isinstance(node, dict):
        for k, v in node.items():
            yield ("key", str(k))
            yield from _iter_kv(v)
    elif isinstance(node, (list, tuple)):
        for c in node:
            yield from _iter_kv(c)
    elif isinstance(node, str):
        yield ("str", node)


def _ctx_match(text: str, rx: re.Pattern[str]) -> bool:
    masked = _PUBLIC_HOLDER_ANCHOR_RE.sub(lambda m: m.group("prefix") + " " * len(m.group("anchor")), text)
    return any(_PRIVATE_CTX_ANCHOR_RE.search(masked[max(0, m.start() - _CTX_WINDOW):min(len(masked), m.end() + _CTX_WINDOW)]) for m in rx.finditer(text))


def _has_private_pnl_amount(text: str) -> bool:
    for m in _PNL_AMOUNT_RE.finditer(text):
        prefix = text[max(0, m.start() - _CTX_WINDOW):m.start()]
        clause = _CLAUSE_SPLIT_RE.split(prefix)[-1]
        if _STRONG_PRIVATE_OWNER_RE.search(clause):
            return True
        if _PUBLIC_EARNINGS_SUBJECT_RE.search(clause):
            continue
        return True
    return False


def scan_timeline_privacy(payload: Any) -> list[str]:
    """Fail-closed dual-layer privacy scanner (never echoes raw private values)."""
    hits = set(scan_privacy(payload))
    if isinstance(payload, dict) and isinstance(payload.get("tickers"), list):
        for t in payload["tickers"]:
            if isinstance(t, dict) and "role" in t and t.get("role") is not None and str(t["role"]).strip() not in ALLOWED_TICKER_ROLES:
                hits.add("timeline-private-role:disallowed")
            elif isinstance(t, str):
                parts = t.split(":", 4)
                if len(parts) >= 5 and parts[4].strip() and parts[4].strip() not in ALLOWED_TICKER_ROLES:
                    hits.add("timeline-private-role:disallowed")
    for kind, text in _iter_kv(payload):
        if kind == "key":
            if (low := text.lower()) in TIMELINE_EXTRA_PRIVATE_KEYS: hits.add(f"timeline-private-key:{low}")
            continue
        for p in TIMELINE_EXTRA_PRIVATE_PHRASES:
            if p in text: hits.add(f"timeline-private-phrase:{p}")
        for label, matched in (
            ("account_id", bool(_ACCOUNT_ID_RE.search(text))), ("private_kv", bool(_PRIVATE_KV_RE.search(text))),
            ("private_cn_shorthand", bool(_PRIVATE_CN_SHORTHAND_RE.search(text))),
            ("private_pnl_amount", _has_private_pnl_amount(text)),
            ("private_yuan", _ctx_match(text, _YUAN_QTY_RE)), ("share_qty", _ctx_match(text, _SHARE_QTY_RE)),
        ):
            if matched: hits.add(f"timeline-regex:{label}")
    return sorted(hits)


def normalize_market_light(value: Any) -> str | None:
    return (_MARKET_LIGHT_MAP.get(value.strip().lower()) or _MARKET_LIGHT_MAP.get(value.strip())) if isinstance(value, str) else None


def fetch_batch_quote_names(
    codes: list[str] | tuple[str, ...],
    *,
    base_url: str | None = None,
    timeout: float = BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC,
    http_fetcher: Callable[[str, float], Any] | None = None,
) -> dict[str, str]:
    """Resolve Chinese stock short names via loopback /api/quotes/batch (strict <=1.0s, fail-open)."""
    if not isinstance(codes, (list, tuple)):
        return {}
    norm_codes: list[str] = []
    seen: set[str] = set()
    for raw in codes:
        norm = normalize_stock_code(raw)
        if norm and norm not in seen:
            seen.add(norm)
            norm_codes.append(norm)
            if len(norm_codes) >= BATCH_QUOTE_NAMES_MAX_CODES:
                break
    if not norm_codes:
        return {}
    t_val = _fnum(timeout)
    if t_val is None or t_val <= 0.0:
        return {}
    eff_timeout = min(t_val, BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC)
    raw_base = str(base_url if base_url is not None else os.environ.get(ENV_SECTOR_HEATMAP_BASE_URL) or DEFAULT_SECTOR_HEATMAP_URL).strip()
    if not raw_base:
        return {}
    try:
        validated = validate_loopback_base_url(raw_base)
        parsed = urllib.parse.urlsplit(validated)
    except RuntimeError:
        return {}
    if parsed.hostname not in LOOPBACK_HOSTS or not parsed.netloc:
        return {}
    origin = f"{parsed.scheme.lower()}://{parsed.netloc}"

    fetcher: Callable[[str, float], Any] = http_fetcher or (lambda u, t: fetch_loopback_json(u, timeout=t))
    url = f"{origin}/api/quotes/batch?codes={urllib.parse.quote(','.join(norm_codes), safe=',')}"
    try:
        payload = fetcher(url, eff_timeout)
    except Exception:
        return {}
    if not isinstance(payload, dict):
        return {}
    http_status = payload.get("http_status")
    if http_status is not None and (isinstance(http_status, bool) or not isinstance(http_status, int) or http_status >= 400):
        return {}

    target_set = set(norm_codes)
    resolved: dict[str, str] = {}
    quotes = payload.get("quotes")
    if isinstance(quotes, dict):
        for raw_key, row in quotes.items():
            norm_key = normalize_stock_code(raw_key)
            if not norm_key or norm_key not in target_set or not isinstance(row, dict):
                continue
            name = clean_stock_name(row.get("name"), norm_key)
            if name and not scan_timeline_privacy(name):
                resolved[norm_key] = name
    elif isinstance(payload.get("rows"), list):
        for row in payload["rows"]:
            if not isinstance(row, dict):
                continue
            norm_key = normalize_stock_code(row.get("code") or row.get("symbol") or row.get("thscode"))
            if not norm_key or norm_key not in target_set:
                continue
            name = clean_stock_name(row.get("name"), norm_key)
            if name and not scan_timeline_privacy(name):
                resolved[norm_key] = name
    return resolved


def sanitize_artifact_url(url: Any) -> str | None:
    if not isinstance(url, str): return None
    cleaned = url.strip()
    if not cleaned or _CTRL_OR_WS_RE.search(cleaned): return None
    p = urllib.parse.urlsplit(cleaned)
    if p.scheme.lower() != "https" or not p.netloc or not p.hostname or p.username is not None or p.password is not None or "@" in p.netloc:
        return None
    try: _ = p.port
    except ValueError: return None
    return None if scan_timeline_privacy(cleaned) else cleaned


def _normalize_slot(slot: Any) -> str:
    text = str(slot or "").strip().lower()
    if text == "close": return "15:00"
    if (m := _SLOT_TIME_RE.match(text)) and 0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 59:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    return text or "00:00"


def parse_cst_timestamp(raw_ts: Any) -> str:
    if isinstance(raw_ts, dt.datetime):
        parsed = raw_ts.replace(tzinfo=SHANGHAI) if raw_ts.tzinfo is None else raw_ts
    elif isinstance(raw_ts, str):
        text = raw_ts.strip()
        if not text or not _ISO_DATETIME_RE.fullmatch(text):
            raise ValueError("invalid timestamp (expected ISO datetime)")
        try:
            parsed = dt.datetime.fromisoformat(f"{text[:-1]}+00:00" if text.endswith(("Z", "z")) else text)
        except ValueError as exc:
            raise ValueError("invalid timestamp (expected ISO datetime)") from exc
        if parsed.tzinfo is None: parsed = parsed.replace(tzinfo=SHANGHAI)
    else:
        raise ValueError("invalid timestamp (expected ISO datetime)")
    out = parsed.astimezone(SHANGHAI).isoformat(timespec="seconds")
    if not _CANONICAL_CST_TS_RE.fullmatch(out):
        raise ValueError("invalid timestamp (expected +08:00 ISO datetime)")
    return out


def _normalize_timestamp(raw_ts: Any, trade_date: str, slot: str | None = None) -> str:
    try: return parse_cst_timestamp(raw_ts)
    except ValueError: pass
    if slot and re.fullmatch(r"\d{2}:\d{2}", s := _normalize_slot(slot)):
        return f"{trade_date}T{s}:00+08:00"
    today = dt.datetime.now(SHANGHAI)
    return today.isoformat(timespec="seconds") if trade_date == today.date().isoformat() else f"{trade_date}T00:00:00+08:00"


def _sort_key(rec: dict[str, Any]) -> tuple[float, str]:
    try: epoch = dt.datetime.fromisoformat(parse_cst_timestamp(rec.get("timestamp"))).timestamp()
    except ValueError: epoch = 0.0
    return (epoch, str(rec.get("dedupe_key") or ""))


def _make_event_id(trade_date: str, ts: str, dedupe_key: str) -> str:
    t = ts.split("T", 1)[1][:8].replace(":", "") if "T" in ts else "000000"
    return f"tl_{trade_date.replace('-', '')}_{t if len(t) == 6 and t.isdigit() else '000000'}_{hashlib.sha256(dedupe_key.encode()).hexdigest()[:6]}"


def _normalize_ticker_item(
    item: Any,
    *,
    default_role: str = "watch",
    allow_spec: bool = False,
    enforce_role: bool = False,
) -> dict[str, Any] | None:
    if allow_spec and isinstance(item, str):
        parsed = parse_ticker_spec(item)
        if parsed is None:
            return None
        if enforce_role and parsed["role"] not in ALLOWED_TICKER_ROLES:
            return None
        return parsed
    if not isinstance(item, dict):
        return None
    code = normalize_stock_code(item.get("code") or item.get("thscode") or item.get("code6"))
    if not code:
        return None
    raw_role = item.get("role")
    role = default_role if raw_role is None else str(raw_role).strip()
    if enforce_role and role not in ALLOWED_TICKER_ROLES:
        return None
    return {
        "code": code,
        "name": _ws(item.get("name"))[:32],
        "trigger_price": _pnum(item.get("trigger_price")),
        "ma10": _pnum(item.get("ma10")),
        "role": role,
    }


def _normalize_board_item(
    item: Any,
    *,
    allow_spec: bool = False,
    fallback_name_to_code: bool = False,
) -> dict[str, Any] | None:
    if allow_spec and isinstance(item, str):
        return parse_board_spec(item)
    if not isinstance(item, dict):
        return None
    code = _ws(item.get("code"))[:24]
    name = _ws(item.get("name"))[:32] or (code[:32] if fallback_name_to_code else "")
    if not code or not name:
        return None
    raw_chg = item.get("trigger_chg_pct")
    if isinstance(raw_chg, str) and raw_chg.strip().endswith("%"):
        raw_chg = raw_chg.strip()[:-1].strip()
    chg = _fnum(raw_chg)
    return {
        "code": code,
        "name": name,
        "trigger_chg_pct": round(chg, 4) if chg is not None else None,
    }


def _sanitize_tickers(raw: Any, *, default_role: str = "watch") -> list[dict[str, Any]]:
    if not isinstance(raw, list): return []
    out, seen = [], set()
    for it in raw:
        norm = _normalize_ticker_item(it, default_role=default_role, allow_spec=False, enforce_role=True)
        if norm is None or norm["code"] in seen: continue
        seen.add(norm["code"])
        out.append(norm)
        if len(out) >= MAX_TICKERS: break
    return out


def _sanitize_boards(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list): return []
    out, seen = [], set()
    for it in raw:
        norm = _normalize_board_item(it, allow_spec=False, fallback_name_to_code=False)
        if norm is None or (norm["code"], norm["name"]) in seen: continue
        seen.add((norm["code"], norm["name"]))
        out.append(norm)
        if len(out) >= MAX_BOARDS: break
    return out


def _sanitize_record(rec: dict[str, Any]) -> dict[str, Any]:
    td = validate_trade_date(rec.get("trade_date"))
    cat, src = str(rec.get("category") or "").strip(), str(rec.get("source") or "").strip()
    if cat not in ALLOWED_CATEGORIES: raise ValueError("unsupported timeline category")
    if src not in ALLOWED_SOURCES: raise ValueError("unsupported timeline source")
    dk, title = _ws(rec.get("dedupe_key")), _truncate_text(str(rec.get("title") or ""), TITLE_MAX_LEN)
    if not dk: raise ValueError("timeline record dedupe_key is required")
    if not title: raise ValueError("timeline record title is required")
    ts, raw_id, tags, raw_sum = parse_cst_timestamp(rec.get("timestamp")), _ws(rec.get("event_id")), _dedupe_tags(rec.get("tags")), str(rec.get("summary") or "")
    preserve = "；红灯只观察不追高" if ("red_light_guard" in tags and "红灯只观察不追高" in raw_sum) else ""
    light = normalize_market_light(rec.get("market_light"))
    return {
        "schema_version": SCHEMA_VERSION, "event_id": raw_id if raw_id.startswith("tl_") else _make_event_id(td, ts, dk),
        "trade_date": td, "timestamp": ts, "category": cat, "source": src,
        "market_light": light if light in ALLOWED_MARKET_LIGHTS else None, "tags": tags, "title": title,
        "summary": _truncate_text(raw_sum, SUMMARY_MAX_LEN, preserve_suffix=preserve),
        "tickers": _sanitize_tickers(rec.get("tickers")), "boards": _sanitize_boards(rec.get("boards")),
        "artifact_url": sanitize_artifact_url(rec.get("artifact_url")), "dedupe_key": dk,
    }


def _read_existing_records(path: Path) -> tuple[list[dict[str, Any]], int]:
    if not path.is_file() or path.is_symlink(): return [], 0
    try: text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError): return [], 1
    records, corrupt = [], 0
    for line in text.splitlines():
        if not (s := line.strip()): continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                records.append(obj)
            else:
                corrupt += 1
        except json.JSONDecodeError:
            corrupt += 1
    return records, corrupt


def _prepare_candidate(record: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    if not isinstance(record, dict): raise ValueError("timeline record must be a JSON object")
    if hits := scan_timeline_privacy(record): return None, {"blocked": True, "reason": "privacy_blocked", "privacy_hits": hits}
    clean = _sanitize_record(record)
    if hits := scan_timeline_privacy(clean): return None, {"blocked": True, "reason": "privacy_blocked", "privacy_hits": hits}
    if len((_dump(clean) + "\n").encode("utf-8")) > MAX_DAILY_BYTES:
        return None, {"blocked": False, "reason": "record_too_large", "dedupe_key": clean["dedupe_key"]}
    return clean, None


def _plan_merge(
    existing: list[dict[str, Any]], candidates: list[dict[str, Any]], *,
    replace_on_dedupe: bool, protected_keys: set[str],
) -> tuple[list[dict[str, Any]], int, int, bool]:
    merged, idx_map, applied, dups = list(existing), {str(r["dedupe_key"]): i for i, r in enumerate(existing) if r.get("dedupe_key")}, 0, 0
    for c in candidates:
        dk = c["dedupe_key"]
        if dk in idx_map:
            if replace_on_dedupe:
                merged[idx_map[dk]] = c
                applied += 1
            else:
                dups += 1
        else:
            idx_map[dk] = len(merged)
            merged.append(c)
            applied += 1
    merged.sort(key=_sort_key)
    truncated = False

    def _evict() -> None:
        for i, r in enumerate(merged):
            if str(r.get("dedupe_key") or "") not in protected_keys:
                merged.pop(i)
                return
        merged.pop(0)

    while len(merged) > MAX_DAILY_RECORDS:
        _evict()
        truncated = True
    while len(merged) > 1 and len(("\n".join(_dump(r) for r in merged) + "\n").encode("utf-8")) > MAX_DAILY_BYTES:
        _evict()
        truncated = True
    return merged, applied, dups, truncated


def append_timeline_event(
    record: dict[str, Any], timeline_dir: Path | str | None = None, *,
    replace_on_dedupe: bool = False, runtime_dir: Path | str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    if not isinstance(record, dict): raise ValueError("timeline record must be a JSON object")
    td = validate_trade_date(record.get("trade_date"))
    tdir = resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
    day_path = timeline_file_path(td, tdir)
    clean, err = _prepare_candidate(record)
    if err is not None or clean is None:
        out: dict[str, Any] = {"written": False, "skipped": True, "path": str(day_path), **(err or {"blocked": False, "reason": "invalid"})}
        if dry_run:
            out["dry_run"] = True
            out["would_write"] = False
        return out
    dk = clean["dedupe_key"]
    if dry_run:
        existing, _ = _read_existing_records(day_path)
        merged, applied, _dups, truncated = _plan_merge(existing, [clean], replace_on_dedupe=replace_on_dedupe, protected_keys={dk})
        if applied == 0:
            eid = next((r.get("event_id") for r in existing if r.get("dedupe_key") == dk), None)
            return {"written": False, "dry_run": True, "would_write": False, "skipped": True, "blocked": False, "reason": "duplicate_dedupe_key", "dedupe_key": dk, "event_id": eid, "path": str(day_path), "record_count": len(existing), "projected_record_count": len(merged), "truncated": truncated}
        if not any(r.get("dedupe_key") == dk for r in merged):
            return {"written": False, "dry_run": True, "would_write": False, "skipped": True, "blocked": False, "reason": "truncated_by_cap", "dedupe_key": dk, "event_id": clean["event_id"], "path": str(day_path), "record_count": len(existing), "projected_record_count": len(merged), "truncated": truncated}
        return {"written": False, "dry_run": True, "would_write": True, "skipped": False, "blocked": False, "reason": None, "dedupe_key": dk, "event_id": clean["event_id"], "path": str(day_path), "record_count": len(existing), "projected_record_count": len(merged), "truncated": truncated}
    with _timeline_lock(tdir):
        day_path = timeline_file_path(td, tdir)
        existing, _ = _read_existing_records(day_path)
        merged, applied, _dups, truncated = _plan_merge(existing, [clean], replace_on_dedupe=replace_on_dedupe, protected_keys={dk})
        if applied == 0:
            eid = next((r.get("event_id") for r in existing if r.get("dedupe_key") == dk), None)
            return {"written": False, "skipped": True, "blocked": False, "reason": "duplicate_dedupe_key", "dedupe_key": dk, "event_id": eid, "path": str(day_path), "record_count": len(existing)}
        if not any(r.get("dedupe_key") == dk for r in merged):
            return {"written": False, "skipped": True, "blocked": False, "reason": "truncated_by_cap", "dedupe_key": dk, "path": str(day_path), "record_count": len(existing)}
        atomic_write_text(day_path, "\n".join(_dump(r) for r in merged) + "\n")
        return {"written": True, "skipped": False, "blocked": False, "reason": None, "event_id": clean["event_id"], "dedupe_key": dk, "path": str(day_path), "record_count": len(merged), "truncated": truncated}


def build_event_from_state_chain(
    observation: dict[str, Any], trade_date: str, *,
    market_light: Any = None, artifact_url: Any = None, source: str = "runtime_state_chain",
) -> dict[str, Any] | None:
    if not isinstance(observation, dict): return None
    td, slot = validate_trade_date(trade_date), _normalize_slot(observation.get("slot"))
    slug = re.sub(r"[^a-z0-9_-]+", "_", slot.replace(":", "")).strip("_") or "slot"
    ts = _normalize_timestamp(observation.get("captured_at"), td, slot=slot)
    flags = observation.get("flags") if isinstance(observation.get("flags"), dict) else None
    derived = market_light
    if derived is None and flags:
        derived = flags.get("market_light")
        if derived is None and any(k in flags for k in ("red_breadth_hit", "red_relay_hit", "any_red_light_hit")):
            from runtime_state_chain import _is_effective_red_light
            derived = "red" if _is_effective_red_light(flags) else "yellow"
    light = normalize_market_light(derived)
    mtags = observation.get("market_tags") if isinstance(observation.get("market_tags"), dict) else {}
    tags = [f"session_{slug}"] + [tg for k, tg in (("extreme_panic_tag", "extreme_panic"), ("microcap_stampede_risk", "microcap_stampede_risk")) if mtags.get(k) is True]
    if observation.get("degraded") is True: tags.append("degraded")
    sectors = observation.get("sectors") if isinstance(observation.get("sectors"), dict) else {}
    raw_boards = [
        {"code": r.get("code"), "name": r.get("name"), "trigger_chg_pct": r.get("change_pct")}
        for b in ("industry", "concept") if isinstance(sectors.get(b), dict)
        for r in (sectors[b].get("top") or [])[:3] if isinstance(r, dict)
    ]
    if isinstance(sectors.get("mainline_code"), str) and isinstance(sectors.get("mainline_name"), str) and sectors["mainline_code"] and sectors["mainline_name"]:
        raw_boards.append({"code": sectors["mainline_code"], "name": sectors["mainline_name"], "trigger_chg_pct": None})
    boards = _sanitize_boards(raw_boards)[:6]
    parts = [f"灯色{_MARKET_LIGHT_LABEL[light]}"] if light else []
    br_d = observation.get("breadth") if isinstance(observation.get("breadth"), dict) else {}
    if _is_num(br_d.get("up")) and _is_num(br_d.get("down")):
        dr = _fnum(br_d.get("down_ratio"))
        parts.append(f"涨{int(br_d['up'])}/跌{int(br_d['down'])}" + (f"（跌占比{dr * 100.0 if dr <= 1.0 else dr:.1f}%）" if dr is not None else ""))
    if (med := _fnum(br_d.get("median_pct"))) is not None: parts.append(f"中位数{med:+.2f}%")
    if amt := _fmt_yi(br_d.get("turnover_yuan")): parts.append(f"成交{amt}")
    if idx_p := [f"{_ws(r.get('name'))}{_fnum(r.get('change_pct')):+.2f}%" for r in (observation.get("indices") if isinstance(observation.get("indices"), list) else [])[:2] if isinstance(r, dict) and _ws(r.get("name")) and _fnum(r.get("change_pct")) is not None]:
        parts.append("、".join(idx_p))
    pl = observation.get("pools") if isinstance(observation.get("pools"), dict) else {}
    pp = ([f"涨停{int(pl['limit_up_count'])}"] if _is_num(pl.get("limit_up_count")) else []) + ([f"跌停{int(pl['limit_down_count'])}"] if _is_num(pl.get("limit_down_count")) else [])
    if (br := _fnum(pl.get("break_rate"))) is not None: pp.append(f"炸板率{br * 100.0 if br <= 1.0 else br:.1f}%")
    if pp: parts.append("/".join(pp))
    if mtags.get("extreme_panic_tag") is True: parts.append("极端恐慌")
    if boards: parts.append("领涨:" + "/".join(b["name"] for b in boards[:3]))
    dk = f"state_chain:{td}:{slot}"
    return {
        "schema_version": SCHEMA_VERSION, "event_id": _make_event_id(td, ts, dk), "trade_date": td, "timestamp": ts,
        "category": "scheduled_brief", "source": source if source in ALLOWED_SOURCES else "runtime_state_chain",
        "market_light": light, "tags": _dedupe_tags(tags), "title": _SLOT_TITLES.get(slot, f"{slot} 盘面观察"),
        "summary": _truncate_text("，".join(parts) or f"{td} {slot} 公开盘面观测", SUMMARY_MAX_LEN),
        "tickers": [], "boards": boards,
        "artifact_url": sanitize_artifact_url(artifact_url if artifact_url is not None else observation.get("artifact_url")),
        "dedupe_key": dk,
    }


def _b_defense(base: dict[str, Any], p: dict[str, Any]) -> dict[str, Any] | None:
    if not (code := normalize_stock_code(p.get("thscode") or p.get("code"))): return None
    bare, name = code[:6], _ws(p.get("name")) or code[:6]
    cur = _pnum(p.get("cur")) or _pnum(p.get("price"))
    pct = _fnum(p.get("pct") if p.get("pct") is not None else p.get("change_pct"))
    ma10 = None if p.get("ma10_unadjusted_ex_dividend") is True else _pnum(p.get("ma10"))
    dd = _fnum(p.get("drawdown_from_high_pct") if p.get("drawdown_from_high_pct") is not None else p.get("drawdown_pct"))
    tags = [_DEFENSE_PUBLIC_TAGS[c["type"]] for c in (p.get("conditions") if isinstance(p.get("conditions"), list) else []) if isinstance(c, dict) and c.get("type") in _DEFENSE_PUBLIC_TAGS]
    d = ([f"现价 {cur:.2f}" + (f"（{pct:+.2f}%）" if pct is not None else "")] if cur is not None else [])
    if dd is not None: d.append(f"较日高回撤 {abs(dd):.2f}%")
    if ma10 is not None: d.append(f"MA10 {ma10:.2f}")
    summary = f"{name}({bare}) 触发盘中防线关注：" + "，".join(d) if d else f"{name}({bare}) 触发盘中防线关注（仅公开行情观察）"
    # NEVER read T-1 regime_light (would wash out intraday red/panic state).
    return {
        **base, "category": "sentinel_defense", "market_light": normalize_market_light(p.get("market_light")),
        "tags": _dedupe_tags(tags), "title": _truncate_text(f"{name}({bare}) 盘中防线关注", TITLE_MAX_LEN),
        "summary": _truncate_text(summary, SUMMARY_MAX_LEN),
        "tickers": [{"code": code, "name": name[:32], "trigger_price": cur, "ma10": ma10, "role": "watch"}], "boards": [],
    }


def _b_light(base: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    fl, tl = normalize_market_light(p.get("from_light")), normalize_market_light(p.get("to_light"))
    reason, dec, med = str(p.get("trigger_reason") or "").strip(), _fnum(p.get("decliner_share_pct")), _fnum(p.get("median_daily_return_pct"))
    tags = (["extreme_panic"] if reason == "p90_ice_point" or (dec is not None and dec > 83.0 and med is not None and med <= -2.1) else [])
    if tl == "yellow_intraday_repair": tags.append("intraday_repair")
    elif tl == "red": tags.append("red_light")
    if reason and _SAFE_ASCII_TAG_RE.fullmatch(reason): tags.append(reason)
    fc, tc = _MARKET_LIGHT_LABEL[fl], _MARKET_LIGHT_LABEL[tl]
    parts = [f"市场灯色由{fc}切换至{tc}"] + ([f"下跌占比 {dec:.2f}%"] if dec is not None else []) + ([f"全A中位数 {med:+.2f}%"] if med is not None else []) + ([f"触发={reason}"] if reason else [])
    return {**base, "category": "sentinel_light", "market_light": tl, "tags": _dedupe_tags(tags), "title": _truncate_text(f"盘中市场灯色切换：{fc} → {tc}", TITLE_MAX_LEN), "summary": _truncate_text("，".join(parts), SUMMARY_MAX_LEN), "tickers": [], "boards": []}


def _extract_catalyst_entries(
    p: dict[str, Any],
    *,
    resolved_names: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    tickers_name_map: dict[str, str] = {}
    raw_tickers_list = p.get("tickers") if isinstance(p.get("tickers"), list) else []
    for it in raw_tickers_list:
        if not isinstance(it, dict):
            continue
        norm_c = normalize_stock_code(it.get("thscode") or it.get("code") or it.get("code6"))
        if norm_c:
            cname = clean_stock_name(it.get("name") or it.get("stock_name"), norm_c)
            if cname and norm_c not in tickers_name_map:
                tickers_name_map[norm_c] = cname

    matched_raw = p.get("matched_symbols") if isinstance(p.get("matched_symbols"), list) and p.get("matched_symbols") else []
    if matched_raw:
        source_items: list[dict[str, Any]] = [it for it in matched_raw if isinstance(it, dict)]
    elif raw_tickers_list:
        source_items = [it for it in raw_tickers_list if isinstance(it, dict)]
    else:
        source_items = []

    valid_items: list[tuple[str, dict[str, Any]]] = []
    seen_codes: set[str] = set()
    for it in source_items:
        code = normalize_stock_code(it.get("thscode") or it.get("code") or it.get("code6"))
        if not code or code in seen_codes:
            continue
        seen_codes.add(code)
        valid_items.append((code, it))

    single_stock_name = p.get("stock_name") if len(valid_items) == 1 else None
    raw_t: list[dict[str, Any]] = []
    for code, it in valid_items:
        name = ""
        for cand in (
            it.get("name"),
            it.get("stock_name"),
            tickers_name_map.get(code),
            single_stock_name,
            (resolved_names or {}).get(code),
        ):
            cleaned = clean_stock_name(cand, code)
            if cleaned:
                name = cleaned
                break
        raw_t.append({
            "code": code,
            "name": name,
            "trigger_price": it.get("trigger_price") if it.get("trigger_price") is not None else it.get("price"),
            "ma10": it.get("ma10"),
            "role": "watch",
        })
    return _sanitize_tickers(raw_t, default_role="watch")


def _b_catalyst(
    base: dict[str, Any],
    p: dict[str, Any],
    *,
    resolved_names: dict[str, str] | None = None,
) -> dict[str, Any]:
    # Real upstream matched_symbols may hold only {code6, is_held, matched_by}; never read is_held.
    tickers = _extract_catalyst_entries(p, resolved_names=resolved_names)
    theme = _ws(p.get("theme"))
    tags = [str(p[k]).strip() for k in ("match_kind", "trigger_mode") if p.get(k) and _SAFE_ASCII_TAG_RE.fullmatch(str(p[k]).strip())]
    if theme:
        title = f"盘中催化：{theme}"
    elif tickers:
        first_name = tickers[0].get("name") or ""
        title = f"盘中催化：{first_name}({tickers[0]['code'][:6]})" if first_name else f"盘中催化：{tickers[0]['code']}"
    else:
        title = "盘中突发催化"
    parts = ([f"主题{theme}"] if theme else []) + ([f"30m独立作者{int(p['distinct_authors_30m'])}位"] if _is_num(p.get("distinct_authors_30m")) else [])
    if isinstance(p.get("hard_catalyst_verbs"), list) and p["hard_catalyst_verbs"]: parts.append("动词:" + "/".join(_ws(str(v)) for v in p["hard_catalyst_verbs"][:4] if v))
    if ex := _ws(p.get("excerpt")): parts.append(ex)
    return {**base, "category": "sentinel_catalyst", "market_light": normalize_market_light(p.get("market_light")), "tags": _dedupe_tags(tags), "title": _truncate_text(title, TITLE_MAX_LEN), "summary": _truncate_text("，".join(parts) or title, SUMMARY_MAX_LEN), "tickers": tickers, "boards": []}


def _clean_mainline_leader_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    seen: set[str] = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        raw_status = it.get("status")
        if raw_status is not None and (not isinstance(raw_status, str) or raw_status.strip().lower() not in ("valid", "ok")):
            continue
        norm_code = normalize_stock_code(it.get("code") or it.get("symbol") or it.get("thscode") or it.get("code6"))
        if not norm_code or norm_code in seen:
            continue
        name = clean_stock_name(it.get("name"), norm_code)
        if not name or is_st_delisting_or_pt_name(name) or scan_timeline_privacy(name):
            continue
        raw_price = it.get("trigger_price") if it.get("trigger_price") is not None else it.get("price")
        if raw_price is not None:
            pv = _fnum(raw_price)
            if pv is None or pv <= 0.0:
                continue
            price_val: float | None = round(pv, 4)
        else:
            price_val = None
        if "amount" in it and it.get("amount") is not None:
            av = _fnum(it.get("amount"))
            if av is None or av <= 0.0:
                continue
        chg = _fnum(it.get("change_pct"))
        if "change_pct" in it and it.get("change_pct") is not None and (chg is None or chg <= -100.0):
            continue
        seen.add(norm_code)
        cleaned.append({
            "code": norm_code,
            "name": name,
            "trigger_price": price_val,
            "change_pct": round(chg, 4) if chg is not None else None,
            "ma10": None,
            "role": "sector_leader",
        })
        if len(cleaned) >= BOARD_LEADERS_LIMIT:
            break
    return cleaned


def _b_mainline(
    base: dict[str, Any],
    p: dict[str, Any],
    *,
    top_leaders: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    bcode, bname = _ws(p.get("code")), _ws(p.get("name"))
    is_4b, guard = str(p.get("trigger_channel") or "").strip() == "counter_trend_alpha", p.get("red_light_guard") is True
    tags = ["counter_trend_alpha" if is_4b else "mainline_15m_surge"] + (["red_light_guard"] if guard else [])
    dchg = _fnum(p.get("daily_change_pct"))
    tchg = dchg if dchg is not None else _fnum(p.get("absolute_return_pct"))
    boards = _sanitize_boards([{"code": bcode, "name": bname, "trigger_chg_pct": tchg}]) if bcode and bname else []
    payload_leaders = p.get("top_leaders") if isinstance(p.get("top_leaders"), list) and p.get("top_leaders") else None
    leader_source = (
        [it for it in top_leaders if isinstance(it, dict)]
        if top_leaders
        else ([it for it in payload_leaders if isinstance(it, dict)] if payload_leaders else None)
    )
    if leader_source is not None:
        cleaned_leaders = _clean_mainline_leader_items(leader_source)
        raw_t = [
            {"code": it["code"], "name": it["name"], "trigger_price": it["trigger_price"], "ma10": None, "role": "sector_leader"}
            for it in cleaned_leaders
        ]
        leaders_for_summary = cleaned_leaders
    else:
        raw_tickers = [it for it in (p.get("tickers") if isinstance(p.get("tickers"), list) else []) if isinstance(it, dict)]
        cleaned_tickers = _clean_mainline_leader_items(raw_tickers)
        raw_t = [
            {"code": it["code"], "name": it["name"], "trigger_price": it["trigger_price"], "ma10": None, "role": "sector_leader"}
            for it in cleaned_tickers
        ]
        leaders_for_summary = [it for it in cleaned_tickers if it.get("change_pct") is not None]
    pfx, label = ("逆势主线" if is_4b else "主线加速"), (f"{bname}({bcode})" if bcode else (bname or "板块"))
    parts = [f"{pfx} {label}"] + ([f"当日 {tchg:+.2f}%"] if tchg is not None else [])
    alpha, rel = _fnum(p.get("alpha_pct")), _fnum(p.get("relative_strength_pct"))
    if (is_4b and alpha is not None) or (rel is None and alpha is not None): parts.append(f"超额 {alpha:+.2f}pp")
    elif rel is not None: parts.append(f"相对强度 {rel:+.2f}pp")
    if (yi := _fnum(p.get("amount_yi"))) is not None: parts.append(f"成交 {yi:.1f}亿")
    if _is_num(p.get("finagent_catalyst_count")): parts.append(f"24h催化作者 {int(p['finagent_catalyst_count'])}")
    core_text = _ws("，".join(parts))
    guard_suffix = "；红灯只观察不追高" if guard else ""
    avail = SUMMARY_MAX_LEN - len(guard_suffix)
    summary_body = core_text
    if leaders_for_summary and len(core_text) < avail:
        for k in range(min(BOARD_LEADERS_LIMIT, len(leaders_for_summary)), 0, -1):
            line_k = format_top_leaders_line(leaders_for_summary, limit=k, privacy_checker=scan_timeline_privacy)
            if not line_k:
                continue
            cand_body = f"{core_text}；核心领涨：{line_k}"
            if len(cand_body) <= avail:
                summary_body = cand_body
                break
    return {
        **base, "category": "sentinel_mainline", "market_light": normalize_market_light(p.get("market_light")),
        "tags": _dedupe_tags(tags), "title": _truncate_text(f"{pfx}：{label}", TITLE_MAX_LEN),
        "summary": _truncate_text(summary_body, SUMMARY_MAX_LEN, preserve_suffix=guard_suffix),
        "tickers": _sanitize_tickers(raw_t, default_role="sector_leader"), "boards": boards,
    }


_SENTINEL_BUILDERS = {"position_defense": _b_defense, "market_light_shift": _b_light, "catalyst_alert": _b_catalyst, "sector_mainline_surge": _b_mainline}


def build_event_from_sentinel_event(
    event: dict[str, Any],
    *,
    source: str = "runtime_intraday_sentinel",
    resolved_names: dict[str, str] | None = None,
    top_leaders: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(event, dict): return None
    ev_type, event_id = str(event.get("event_type") or "").strip(), _ws(event.get("event_id"))
    if (builder := _SENTINEL_BUILDERS.get(ev_type)) is None or ev_type in FILTERED_SENTINEL_EVENT_TYPES or not event_id: return None
    try: td = validate_trade_date(event.get("trade_date"))
    except ValueError: return None
    p = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    # Prefer trigger timestamp over ack timestamp to avoid up to 15m ordering drift.
    ts, dk = _normalize_timestamp(event.get("created_at") or p.get("snapshot_time") or event.get("acked_at"), td), f"sentinel:{event_id}"
    base = {
        "schema_version": SCHEMA_VERSION, "event_id": _make_event_id(td, ts, dk), "trade_date": td, "timestamp": ts,
        "source": source if source in ALLOWED_SOURCES else "runtime_intraday_sentinel",
        "artifact_url": sanitize_artifact_url(p.get("artifact_url") or event.get("artifact_url")), "dedupe_key": dk,
    }
    if ev_type == "catalyst_alert":
        return _b_catalyst(base, p, resolved_names=resolved_names)
    if ev_type == "sector_mainline_surge":
        return _b_mainline(base, p, top_leaders=top_leaders)
    return builder(base, p)


def mirror_state_chain_observation(
    observation: dict[str, Any], *, market_light: Any = None, artifact_url: Any = None,
    timeline_dir: Path | str | None = None, runtime_dir: Path | str | None = None,
) -> dict[str, Any]:
    if not isinstance(observation, dict): return {"written": False, "skipped": True, "reason": "invalid_observation"}
    rec = build_event_from_state_chain(observation, str(observation.get("trade_date") or ""), market_light=market_light, artifact_url=artifact_url, source="runtime_state_chain")
    return {"written": False, "skipped": True, "reason": "empty_record"} if rec is None else append_timeline_event(rec, timeline_dir=timeline_dir, runtime_dir=runtime_dir, replace_on_dedupe=True)


def mirror_sentinel_delivered_event(
    event: dict[str, Any],
    *,
    timeline_dir: Path | str | None = None,
    runtime_dir: Path | str | None = None,
    resolve_missing_names: bool = True,
    resolve_board_leaders: bool = True,
    quote_name_fetcher: Callable[[list[str], float], dict[str, str]] | None = None,
    board_leaders_fetcher: Callable[[str, str | None, float], list[dict[str, Any]]] | None = None,
    sector_heatmap_url: str | None = None,
) -> dict[str, Any]:
    if not isinstance(event, dict): return {"written": False, "skipped": True, "reason": "invalid_event"}
    if event.get("status") is not None and str(event["status"]).strip().lower() != "delivered": return {"written": False, "skipped": True, "reason": "non_delivered_status"}
    if (ev_type := str(event.get("event_type") or "").strip()) in FILTERED_SENTINEL_EVENT_TYPES: return {"written": False, "skipped": True, "reason": "filtered_event_type", "event_type": ev_type}
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}

    # All loopback enrichment happens strictly BEFORE append_timeline_event acquires _timeline_lock.
    resolved_names: dict[str, str] | None = None
    if ev_type == "catalyst_alert" and resolve_missing_names:
        pre_entries = _extract_catalyst_entries(payload)
        missing_codes = [t["code"] for t in pre_entries if not t.get("name")]
        if missing_codes:
            try:
                if quote_name_fetcher is not None:
                    raw_names = quote_name_fetcher(list(missing_codes), BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC)
                else:
                    raw_names = fetch_batch_quote_names(
                        missing_codes,
                        base_url=sector_heatmap_url,
                        timeout=BATCH_QUOTE_NAMES_MAX_TIMEOUT_SEC,
                    )
                if isinstance(raw_names, dict):
                    safe_names: dict[str, str] = {}
                    for raw_code, raw_name in raw_names.items():
                        norm_code = normalize_stock_code(raw_code)
                        if not norm_code:
                            continue
                        cleaned = clean_stock_name(raw_name, norm_code)
                        if cleaned and not scan_timeline_privacy(cleaned):
                            safe_names[norm_code] = cleaned
                    if safe_names:
                        resolved_names = safe_names
            except Exception:
                resolved_names = None

    top_leaders: list[dict[str, Any]] | None = None
    if (
        ev_type == "sector_mainline_surge"
        and resolve_board_leaders
        and "top_leaders" not in payload
        and not payload.get("tickers")
    ):
        board_code = _ws(payload.get("code"))
        universe = _ws(payload.get("universe")) or None
        if board_code:
            try:
                if board_leaders_fetcher is not None:
                    raw_leaders = board_leaders_fetcher(board_code, universe, BOARD_LEADERS_MAX_TIMEOUT_SEC)
                else:
                    raw_leaders = fetch_board_top_leaders(
                        board_code,
                        universe=universe,
                        base_url=sector_heatmap_url,
                        timeout=BOARD_LEADERS_MAX_TIMEOUT_SEC,
                    )
                if isinstance(raw_leaders, list):
                    top_leaders = [row for row in raw_leaders if isinstance(row, dict)][:BOARD_LEADERS_LIMIT]
            except Exception:
                top_leaders = None

    if (
        rec := build_event_from_sentinel_event(
            event,
            source="runtime_intraday_sentinel",
            resolved_names=resolved_names,
            top_leaders=top_leaders,
        )
    ) is None:
        return {"written": False, "skipped": True, "reason": "unsupported_event", "event_type": ev_type}
    return append_timeline_event(rec, timeline_dir=timeline_dir, runtime_dir=runtime_dir, replace_on_dedupe=False)


def backfill_trade_date(
    trade_date: str, *, state_chain_dir: Path | str, sentinel_dir: Path | str,
    timeline_dir: Path | str, dry_run: bool = False,
) -> dict[str, Any]:
    """Single-lock atomic sanitized backfill reusing runtime_state_chain red/green logic."""
    from runtime_state_chain import _is_effective_red_light, evaluate_rolling_green_light
    td, sc_dir, sn_dir = validate_trade_date(trade_date), Path(state_chain_dir).expanduser().resolve(), Path(sentinel_dir).expanduser().resolve()
    tdir = resolve_timeline_dir(timeline_dir)
    day_path = timeline_file_path(td, tdir)
    by_slot, sn_cands, sources = {}, [], []
    filtered = skipped_status = unsupported = parse_errors = 0

    if (sc_file := sc_dir / f"{td}.jsonl").is_file() and not sc_file.is_symlink():
        sources.append(str(sc_file))
        green_hit = evaluate_rolling_green_light(sc_dir, as_of_date=td).get("green_light_status") == "hit"
        obs_rows, corrupt = _read_existing_records(sc_file); parse_errors += corrupt
        for obs in obs_rows:
            if str(obs.get("trade_date") or "") != td: continue
            flags = obs.get("flags") if isinstance(obs.get("flags"), dict) else {}
            exp = flags.get("market_light")
            derived = "red" if _is_effective_red_light(flags) else ("green" if green_hit else (exp or "yellow"))
            if derived == "green" and exp == "yellow_intraday_repair": derived = "yellow_intraday_repair"
            if (rec := build_event_from_state_chain(obs, td, market_light=derived, source="backfill_cli")) is not None: by_slot[rec["dedupe_key"]] = rec

    if (arch := sn_dir / "archive").is_dir() and not arch.is_symlink():
        sources.append(str(arch))
        for entry in sorted(arch.glob("*.json")):
            if not entry.is_file() or entry.is_symlink(): continue
            try:
                ev = json.loads(entry.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                parse_errors += 1
                continue
            if not isinstance(ev, dict):
                parse_errors += 1
                continue
            if str(ev.get("trade_date") or "") != td:
                continue
            if str(ev.get("status") or "").strip().lower() != "delivered":
                skipped_status += 1
                continue
            if str(ev.get("event_type") or "").strip() in FILTERED_SENTINEL_EVENT_TYPES:
                filtered += 1
                continue
            if (rec := build_event_from_sentinel_event(ev, source="backfill_cli")) is not None:
                sn_cands.append(rec)
            else:
                unsupported += 1

    raw_cands = sorted([*by_slot.values(), *sn_cands], key=_sort_key)
    prepared, blocked, reasons = [], 0, []
    for cand in raw_cands:
        try:
            clean, err = _prepare_candidate(cand)
        except ValueError:
            parse_errors += 1
            continue
        if err is not None or clean is None:
            if err and err.get("blocked"):
                blocked += 1
                reasons.append({"dedupe_key": cand.get("dedupe_key"), "hits": err.get("privacy_hits", [])})
            else:
                parse_errors += 1
            continue
        prepared.append(clean)

    protected, written, would_write, skipped_dup, truncated = {r["dedupe_key"] for r in prepared}, 0, 0, 0, False
    if dry_run:
        _m, would_write, skipped_dup, truncated = _plan_merge(_read_existing_records(day_path)[0], prepared, replace_on_dedupe=False, protected_keys=protected)
    elif prepared:
        with _timeline_lock(tdir):
            day_path = timeline_file_path(td, tdir)
            merged, written, skipped_dup, truncated = _plan_merge(_read_existing_records(day_path)[0], prepared, replace_on_dedupe=False, protected_keys=protected)
            if written > 0: atomic_write_text(day_path, "\n".join(_dump(r) for r in merged) + "\n")
    return {
        "trade_date": td, "dry_run": dry_run, "path": str(day_path), "sources_checked": sources,
        "candidates": len(raw_cands), "written": written, "would_write": would_write, "skipped_duplicate": skipped_dup,
        "privacy_blocked": blocked, "blocked_reasons": reasons, "filtered_events": filtered,
        "sentinel_skipped_status": skipped_status, "skipped_unsupported": unsupported, "parse_errors": parse_errors, "truncated": truncated,
    }


def inspect_trade_date(trade_date: str, *, timeline_dir: Path | str | None = None, runtime_dir: Path | str | None = None) -> dict[str, Any]:
    td, tdir = validate_trade_date(trade_date), resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
    day_path = timeline_file_path(td, tdir)
    if not day_path.is_file():
        return {"trade_date": td, "path": str(day_path), "exists": False, "record_count": 0, "corrupt_lines": 0, "file_bytes": 0, "category_counts": {}, "light_chain": [], "privacy_ok": True, "privacy_violations": []}
    records, corrupt = _read_existing_records(day_path)
    records.sort(key=_sort_key)
    cats, chain, viols = {}, [], []
    for rec in records:
        c = str(rec.get("category") or "unknown")
        cats[c] = cats.get(c, 0) + 1
        if (light := normalize_market_light(rec.get("market_light"))) is not None and (not chain or chain[-1] != light): chain.append(light)
        if hits := scan_timeline_privacy(rec): viols.append({"event_id": rec.get("event_id"), "hits": hits})
    return {
        "trade_date": td, "path": str(day_path), "exists": True, "record_count": len(records), "corrupt_lines": corrupt,
        "file_bytes": day_path.stat().st_size, "category_counts": cats, "light_chain": chain, "privacy_ok": not viols, "privacy_violations": viols,
    }


def _normalize_emit_slot(raw_slot: Any) -> tuple[str, str]:
    if not isinstance(raw_slot, str) or not raw_slot.strip():
        raise ValueError("slot is required")
    text = raw_slot.strip().lower()
    if text == "close":
        return "15:00", "slot_1500"
    if m := _EMIT_SLOT_TIME_RE.fullmatch(text):
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            return f"{hh:02d}:{mm:02d}", f"slot_{hh:02d}{mm:02d}"
        raise ValueError("invalid emit slot time")
    if text in ALLOWED_NAMED_SLOTS:
        return text, f"slot_{text}"
    raise ValueError("unsupported emit slot")


def _parse_emit_market_light(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("invalid market_light")
    low = value.strip().lower()
    if low == "none":
        return None
    if low in ALLOWED_MARKET_LIGHTS:
        return low
    raise ValueError("unsupported market_light")


def parse_ticker_spec(spec: str) -> dict[str, Any] | None:
    if not isinstance(spec, str) or not spec.strip():
        return None
    parts = spec.split(":", 4)
    code = normalize_a_stock_code(parts[0])
    if not code:
        return None
    name = _ws(parts[1])[:32] if len(parts) > 1 else ""
    trigger_price = _pnum(parts[2]) if len(parts) > 2 else None
    ma10 = _pnum(parts[3]) if len(parts) > 3 else None
    raw_role = parts[4].strip() if len(parts) > 4 else ""
    return {
        "code": code,
        "name": name,
        "trigger_price": trigger_price,
        "ma10": ma10,
        "role": raw_role if raw_role else "watch",
    }


def parse_board_spec(spec: str) -> dict[str, Any] | None:
    if not isinstance(spec, str) or not spec.strip():
        return None
    parts = spec.split(":", 2)
    code = _ws(parts[0])[:24]
    if not code:
        return None
    name = (_ws(parts[1])[:32] if len(parts) > 1 else "") or code[:32]
    raw_chg = parts[2].strip() if len(parts) > 2 else ""
    if raw_chg.endswith("%"):
        raw_chg = raw_chg[:-1].strip()
    chg = _fnum(raw_chg)
    return {
        "code": code,
        "name": name,
        "trigger_chg_pct": round(chg, 4) if chg is not None else None,
    }


def _load_emit_payload_file(path: str | Path) -> dict[str, Any]:
    p = Path(path).expanduser()
    if p.is_symlink():
        raise ValueError("refusing symlink payload file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(p, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("refusing symlink payload file") from exc
        raise ValueError("unable to open payload file") from exc
    with os.fdopen(fd, "rb") as fh:
        st = os.fstat(fh.fileno())
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("payload file must be a regular file")
        if st.st_size > MAX_DAILY_BYTES:
            raise ValueError(f"payload file exceeds maximum size ({MAX_DAILY_BYTES} bytes)")
        raw_bytes = fh.read(MAX_DAILY_BYTES + 1)
    if len(raw_bytes) > MAX_DAILY_BYTES:
        raise ValueError(f"payload file exceeds maximum size ({MAX_DAILY_BYTES} bytes)")
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("payload file must contain valid UTF-8 JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("payload file must contain a JSON object")
    return data


def emit_timeline_event(
    *,
    trade_date: str | None = None,
    slot: str | None = None,
    title: str | None = None,
    summary: str | None = None,
    timestamp: str | None = None,
    category: str | None = None,
    source: str | None = None,
    market_light: str | None = None,
    artifact_url: str | None = None,
    tickers: list[Any] | None = None,
    boards: list[Any] | None = None,
    tags: list[str] | None = None,
    dedupe_key: str | None = None,
    replace_on_dedupe: bool | None = None,
    payload_file: str | Path | None = None,
    timeline_dir: Path | str | None = None,
    runtime_dir: Path | str | None = None,
    dry_run: bool = False,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Validate, privacy-gate, and deterministically emit a scheduled timeline event."""
    payload = _load_emit_payload_file(payload_file) if payload_file is not None else {}

    def _pick(cli_val: Any, key: str, default: Any = None) -> Any:
        return cli_val if cli_val is not None else payload.get(key, default)

    raw_inputs: dict[str, Any] = {
        "trade_date": trade_date,
        "slot": slot,
        "title": title,
        "summary": summary,
        "timestamp": timestamp,
        "category": category,
        "source": source,
        "market_light": market_light,
        "artifact_url": artifact_url,
        "tickers": tickers,
        "boards": boards,
        "tags": tags,
        "dedupe_key": dedupe_key,
    }
    pre_hits = sorted(set(scan_timeline_privacy(payload)) | set(scan_timeline_privacy(raw_inputs)))
    if pre_hits:
        try:
            safe_td = validate_trade_date(_pick(trade_date, "trade_date"))
            safe_tdir = resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
            safe_path: str | None = str(timeline_file_path(safe_td, safe_tdir))
        except ValueError:
            safe_path = None
        out: dict[str, Any] = {"written": False, "skipped": True, "blocked": True, "reason": "privacy_blocked", "privacy_hits": pre_hits, "path": safe_path}
        if dry_run:
            out["dry_run"] = True
            out["would_write"] = False
        return out

    td = validate_trade_date(_pick(trade_date, "trade_date"))
    tdir = resolve_timeline_dir(timeline_dir, runtime_dir=runtime_dir)
    timeline_file_path(td, tdir)
    norm_slot, slot_tag = _normalize_emit_slot(_pick(slot, "slot"))

    raw_title = _pick(title, "title")
    raw_summary = _pick(summary, "summary")
    if not isinstance(raw_title, str) or not raw_title.strip():
        raise ValueError("title is required")
    if not isinstance(raw_summary, str) or not raw_summary.strip():
        raise ValueError("summary is required")

    raw_cat = _pick(category, "category", "scheduled_brief")
    cat = raw_cat.strip() if isinstance(raw_cat, str) else ""
    if cat not in ALLOWED_CATEGORIES:
        raise ValueError("unsupported timeline category")

    raw_src = _pick(source, "source", "scheduled_cli")
    src = raw_src.strip() if isinstance(raw_src, str) else ""
    if src not in ALLOWED_SOURCES:
        raise ValueError("unsupported timeline source")

    light = _parse_emit_market_light(_pick(market_light, "market_light", "none"))

    raw_ts = _pick(timestamp, "timestamp")
    ts = parse_cst_timestamp((now if now is not None else dt.datetime.now(SHANGHAI)) if raw_ts is None else raw_ts)

    raw_dk = _pick(dedupe_key, "dedupe_key")
    if raw_dk is None:
        dk = f"scheduled:{td}:{norm_slot}"
    elif isinstance(raw_dk, str):
        norm_dk = _ws(raw_dk)
        if not norm_dk or len(norm_dk) > 128:
            raise ValueError("invalid dedupe_key")
        dk = norm_dk
    else:
        raise ValueError("invalid dedupe_key")

    if replace_on_dedupe is not None:
        rep = bool(replace_on_dedupe)
    elif "replace_on_dedupe" in payload:
        if not isinstance(payload["replace_on_dedupe"], bool):
            raise ValueError("payload replace_on_dedupe must be a boolean")
        rep = payload["replace_on_dedupe"]
    else:
        rep = True

    payload_tickers = payload.get("tickers")
    if payload_tickers is not None and not isinstance(payload_tickers, list):
        raise ValueError("payload tickers must be a list")
    merged_tickers: dict[str, dict[str, Any]] = {}
    for item in [*(payload_tickers or []), *(tickers or [])]:
        if (norm := _normalize_ticker_item(item, allow_spec=True, enforce_role=False)) is not None:
            merged_tickers[norm["code"]] = norm

    payload_boards = payload.get("boards")
    if payload_boards is not None and not isinstance(payload_boards, list):
        raise ValueError("payload boards must be a list")
    merged_boards: dict[str, dict[str, Any]] = {}
    for item in [*(payload_boards or []), *(boards or [])]:
        if (norm := _normalize_board_item(item, allow_spec=True, fallback_name_to_code=True)) is not None:
            merged_boards[norm["code"]] = norm

    payload_tags = payload.get("tags")
    if payload_tags is not None and not isinstance(payload_tags, list):
        raise ValueError("payload tags must be a list")
    merged_tags = [slot_tag, *(payload_tags or []), *(tags or [])]

    raw_artifact = _pick(artifact_url, "artifact_url")
    candidate: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "trade_date": td,
        "timestamp": ts,
        "category": cat,
        "source": src,
        "market_light": light,
        "tags": merged_tags,
        "title": raw_title,
        "summary": raw_summary,
        "tickers": list(merged_tickers.values()),
        "boards": list(merged_boards.values()),
        "artifact_url": raw_artifact,
        "dedupe_key": dk,
    }
    return append_timeline_event(
        candidate,
        timeline_dir=timeline_dir,
        runtime_dir=runtime_dir,
        replace_on_dedupe=rep,
        dry_run=dry_run,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sanitized trade timeline JSONL feed producer (Schema v1)")
    sub = parser.add_subparsers(dest="command", required=True)
    p_em = sub.add_parser("emit")
    p_em.add_argument("--trade-date", default=None)
    p_em.add_argument("--slot", default=None)
    p_em.add_argument("--title", default=None)
    p_em.add_argument("--summary", default=None)
    p_em.add_argument("--timestamp", default=None)
    p_em.add_argument("--category", default=None)
    p_em.add_argument("--source", default=None)
    p_em.add_argument("--market-light", choices=("green", "yellow", "yellow_intraday_repair", "red", "none"), default=None)
    p_em.add_argument("--artifact-url", default=None)
    p_em.add_argument("--ticker", action="append", default=None)
    p_em.add_argument("--board", action="append", default=None)
    p_em.add_argument("--tag", action="append", default=None)
    p_em.add_argument("--dedupe-key", default=None)
    p_em.add_argument("--no-replace", action="store_true")
    p_em.add_argument("--payload-file", default=None)
    p_em.add_argument("--timeline-dir", default=None)
    p_em.add_argument("--dry-run", action="store_true")
    p_bf = sub.add_parser("backfill")
    p_bf.add_argument("--trade-date", required=True)
    p_bf.add_argument("--timeline-dir", default=None)
    p_bf.add_argument("--state-chain-dir", default=None)
    p_bf.add_argument("--sentinel-dir", default=None)
    p_bf.add_argument("--dry-run", action="store_true")
    p_in = sub.add_parser("inspect")
    p_in.add_argument("--trade-date", required=True)
    p_in.add_argument("--timeline-dir", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "emit":
            res = emit_timeline_event(
                trade_date=args.trade_date,
                slot=args.slot,
                title=args.title,
                summary=args.summary,
                timestamp=args.timestamp,
                category=args.category,
                source=args.source,
                market_light=args.market_light,
                artifact_url=args.artifact_url,
                tickers=args.ticker,
                boards=args.board,
                tags=args.tag,
                dedupe_key=args.dedupe_key,
                replace_on_dedupe=False if args.no_replace else None,
                payload_file=args.payload_file,
                timeline_dir=args.timeline_dir,
                dry_run=bool(args.dry_run),
            )
            print(_dump(res))
            if res.get("blocked"):
                return 2
            if not res.get("written") and not res.get("would_write") and res.get("reason") not in (None, "duplicate_dedupe_key"):
                return 1
            return 0
        if args.command == "backfill":
            rt = resolve_runtime_dir(None)
            res = backfill_trade_date(
                args.trade_date,
                state_chain_dir=Path(args.state_chain_dir).expanduser().resolve() if args.state_chain_dir else rt,
                sentinel_dir=Path(args.sentinel_dir).expanduser().resolve() if args.sentinel_dir else (rt / "sentinel"),
                timeline_dir=resolve_timeline_dir(args.timeline_dir), dry_run=bool(args.dry_run),
            )
        else:
            res = inspect_trade_date(args.trade_date, timeline_dir=args.timeline_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        err_msg = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        if scan_timeline_privacy(err_msg):
            err_msg = "invalid input"
        print(json.dumps({"status": "error", "error": err_msg}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
