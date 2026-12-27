#!/usr/bin/env python3
"""Public-only A-share intraday market collector with multi-leg failover.

Strictly physically isolated from private portfolio data: never imports or opens
portfolio.sqlite and never accepts private account/holdings parameters.

Collects four independent legs concurrently via ThreadPoolExecutor:
  1. Market breadth (3-leg failover: hithink market snapshot -> Eastmoney clist -> Tencent rank)
  2. Core 6 indices normalized to a single schema (hithink index snapshot -> Tencent qt)
  3. Limit-up / limit-down / limit-break pools (hithink special paginated pools)
  4. Sector strength & rotation (local sector-heatmap HTTP 4s -> hithink index catalog+snapshot)

Outputs objective atomic metrics and hard red-light booleans only (never fabricates
green lights or promotion rates).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import statistics
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from runtime_calendar import (
    atomic_write_text,
    check_trading_day,
    resolve_runtime_dir,
)
from runtime_duckdb_lock import run_hithink_command
from runtime_regime_context import (
    BREADTH_THRESHOLDS_3Y,
    load_regime_context_cache,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLI = "hithink-finance"
DEFAULT_HITHINK_TIMEOUT = 18.0
DEFAULT_HTTP_TIMEOUT = 6.0
DEFAULT_SECTOR_HEATMAP_TIMEOUT = 8.0
DEFAULT_SECTOR_ROTATION_TIMEOUT = 15.0
DEFAULT_SECTOR_HEATMAP_URL = "http://127.0.0.1:18975"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
UA_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://quote.eastmoney.com/",
}
ST_OR_NEW_NAME_RE = re.compile(
    r"^(?:(?:XD|XR|DR)\s*)?(?:\*?\s*ST|S\*?\s*ST|退市|[NC]\s*(?=[\u4e00-\u9fff]))|退(?:\s*-[UW]+)?$",
    re.IGNORECASE,
)
MIN_SECTOR_BREADTH_COVERAGE = 0.80
FINAL_RELAY_SLOT_MINUTES = 14 * 60 + 40
PRE_MARKET_CUTOFF_MINUTES = 9 * 60 + 30

# Fixed 6 core A-share indices with explicit Chinese names (hithink index snapshot omits name).
CORE_INDICES: tuple[tuple[str, str, str], ...] = (
    ("000001.SH", "上证指数", "sh000001"),
    ("399001.SZ", "深证成指", "sz399001"),
    ("399006.SZ", "创业板指", "sz399006"),
    ("000688.SH", "科创50", "sh000688"),
    ("000300.SH", "沪深300", "sh000300"),
    ("899050.BJ", "北证50", "bj899050"),
)
INDEX_NAME_BY_CODE = {code: name for code, name, _ in CORE_INDICES}
INDEX_CODE_BY_TX = {tx: code for code, _, tx in CORE_INDICES}
_TX_MARKET_TO_SUFFIX = {"1": "SH", "51": "SZ", "62": "BJ"}

MAX_HITHINK_BREADTH_PAGES = 20
MAX_EASTMONEY_PAGES = 25
MAX_TENCENT_RANK_PAGES = 40
MAX_POOL_PAGES = 25
HITHINK_INDEX_BATCH_SIZE = 100


def parse_finite_float(value: Any) -> float | None:
    """Parse finite float; returns None for None, bool, '-', '', NaN, Inf."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped or stripped in ("-", "--", "N/A", "null", "None"):
            return None
        value = stripped
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed):
        return None
    return parsed


def compute_breadth_stats(
    rows: list[tuple[float | None, float | None]],
    *,
    raw_count: int | None = None,
) -> dict[str, Any]:
    """Compute exact market breadth metrics after filtering invalid/suspended pct rows.

    Each element of rows is (change_pct, turnover_yuan).
    flat is strictly counted over valid finite rows only (never raw_count - up - down).
    """
    total_rows = raw_count if raw_count is not None else len(rows)
    valid_pcts: list[float] = []
    turnover_sum = 0.0
    turnover_valid = 0

    for pct, turnover in rows:
        p = parse_finite_float(pct)
        if p is not None:
            valid_pcts.append(p)
        t = parse_finite_float(turnover)
        if t is not None and t >= 0:
            turnover_sum += t
            turnover_valid += 1

    valid_count = len(valid_pcts)
    null_count = max(total_rows - valid_count, 0)
    up = sum(1 for p in valid_pcts if p > 0)
    down = sum(1 for p in valid_pcts if p < 0)
    flat = sum(1 for p in valid_pcts if p == 0)
    ge_plus_5 = sum(1 for p in valid_pcts if p >= 5.0)
    le_minus_5 = sum(1 for p in valid_pcts if p <= -5.0)

    median_pct = round(statistics.median(valid_pcts), 4) if valid_pcts else None
    down_ratio = round(down / valid_count, 6) if valid_count > 0 else None
    up_ratio = round(up / valid_count, 6) if valid_count > 0 else None
    turnover_yuan = round(turnover_sum, 2) if turnover_valid > 0 else None

    return {
        "raw_count": total_rows,
        "valid_count": valid_count,
        "null_count": null_count,
        "up": up,
        "down": down,
        "flat": flat,
        "median_pct": median_pct,
        "ge_plus_5": ge_plus_5,
        "le_minus_5": le_minus_5,
        "down_ratio": down_ratio,
        "up_ratio": up_ratio,
        "turnover_yuan": turnover_yuan,
    }


def is_st_or_new_name(name: Any) -> bool:
    """Unified reproducible ST / delisting / newly-listed predicate by NFKC-normalized stock name.

    Matches (case-insensitive after NFKC normalization for full-width ASCII):
      * Optional XD/XR/DR prefix + ST / *ST / SST / S*ST / 退市
      * Leading `N` or `C` immediately followed by a CJK character (avoids `TCL科技`, keeps `S佳通` excluded)
      * Trailing `退` (optionally followed by `-U`/`-W`)
    """
    if not isinstance(name, str):
        return False
    cleaned = unicodedata.normalize("NFKC", name).strip()
    if not cleaned:
        return False
    return bool(ST_OR_NEW_NAME_RE.search(cleaned))


def _is_pool_row_st_or_new(row: dict[str, Any], *, has_flags: bool) -> bool:
    if has_flags and (bool(row.get("is_st")) or bool(row.get("is_new"))):
        return True
    return is_st_or_new_name(row.get("name"))


def _infer_thscode(raw_code: Any) -> str | None:
    if not isinstance(raw_code, str):
        return None
    text = raw_code.strip().upper()
    if not text:
        return None
    if "." in text:
        base, suffix = text.split(".", 1)
        if len(base) == 6 and base.isdigit() and suffix in ("SH", "SZ", "BJ"):
            return f"{base}.{suffix}"
        return text
    if len(text) == 8 and text[:2] in ("SH", "SZ", "BJ") and text[2:].isdigit():
        return f"{text[2:]}.{text[:2]}"
    if len(text) == 6 and text.isdigit():
        if text.startswith(("4", "8", "92")):
            return f"{text}.BJ"
        if text.startswith(("6", "90")):
            return f"{text}.SH"
        return f"{text}.SZ"
    return None


def _parse_slot_minutes(slot: str | None) -> int | None:
    if not isinstance(slot, str):
        return None
    cleaned = slot.strip().lower()
    if cleaned == "close":
        return 15 * 60
    match = re.match(r"^(\d{1,2}):(\d{2})(?::\d{2})?$", cleaned)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour * 60 + minute
    if len(cleaned) == 4 and cleaned.isdigit():
        hour, minute = int(cleaned[:2]), int(cleaned[2:])
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour * 60 + minute
    return None


def is_provisional_relay_slot(mode: str, slot: str | None) -> bool:
    """Return True when slot is before 14:40 intraday (promotion_2plus is provisional only)."""
    if str(mode or "").strip().lower() == "close":
        return False
    if isinstance(slot, str) and slot.strip().lower() in ("14:40", "15:00", "close"):
        return False
    mins = _parse_slot_minutes(slot)
    if mins is None:
        return True
    return mins < FINAL_RELAY_SLOT_MINUTES


def _is_pre_market_slot(mode: str, slot: str | None) -> bool:
    if str(mode or "").strip().lower() == "close":
        return False
    mins = _parse_slot_minutes(slot)
    if mins is None:
        return False
    return mins < PRE_MARKET_CUTOFF_MINUTES


def _date_to_shanghai_ms(trade_date: str) -> int:
    day = dt.date.fromisoformat(trade_date)
    stamp = dt.datetime(day.year, day.month, day.day, 0, 0, tzinfo=SHANGHAI)
    return int(stamp.timestamp() * 1000)


def pools_cache_path(trade_date: str, runtime_dir: str | Path | None = None) -> Path:
    return resolve_runtime_dir(runtime_dir) / f"pools_{trade_date}.json"


def _default_hithink_call(args: list[str], timeout: float = DEFAULT_HITHINK_TIMEOUT) -> dict[str, Any]:
    completed = run_hithink_command(args, cli=CLI, timeout=timeout)
    for stream in (completed.stdout, completed.stderr):
        if not stream:
            continue
        try:
            env = json.loads(stream)
        except json.JSONDecodeError:
            continue
        if isinstance(env, dict):
            if env.get("ok") is True:
                return env.get("data") or {}
            raise RuntimeError(str(env.get("error", "unavailable"))[:160])
    raise RuntimeError(f"unreadable hithink response (rc={completed.returncode})")


def _default_http_get(url: str, timeout: float = DEFAULT_HTTP_TIMEOUT, encoding: str = "utf-8") -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "http":
        if parsed.hostname not in LOOPBACK_HOSTS:
            raise RuntimeError("plain http is only allowed for loopback hosts")
    elif parsed.scheme != "https":
        raise RuntimeError(f"unsupported URL scheme: {parsed.scheme}")
    req = urllib.request.Request(url, headers=UA_HEADERS, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode(encoding, errors="replace")


def _http_json(url: str, http_get: Callable[..., str], timeout: float = DEFAULT_HTTP_TIMEOUT) -> Any:
    raw = http_get(url, timeout=timeout, encoding="utf-8")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"non-JSON response from {url[:80]}: {exc}") from exc


# ------------------------------------------------------------------ Leg 1: Breadth

def _fetch_hithink_breadth(
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    page_size: int = 6000,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
    pct_out: dict[str, float] | None = None,
) -> tuple[dict[str, Any] | None, int | None, bool]:
    """Fetch full A-share snapshot from hithink with offset pagination & returned vs total check."""
    by_code: dict[str, dict[str, Any]] = {}
    ordered_rows: list[dict[str, Any]] = []
    offset = 0
    reported_total: int | None = None

    for _ in range(MAX_HITHINK_BREADTH_PAGES):
        data = hithink_call(
            ["market", "snapshot", "--limit", str(page_size), "--offset", str(offset)],
            timeout=timeout,
        )
        batch = data.get("item") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            raise RuntimeError("hithink market snapshot missing item list")
        if reported_total is None and isinstance(data.get("total"), int):
            reported_total = data["total"]
        if not batch:
            break
        added = 0
        for idx, row in enumerate(batch):
            if not isinstance(row, dict):
                continue
            key = str(row.get("thscode") or row.get("ticker") or f"__row_{offset}_{idx}")
            if key not in by_code:
                by_code[key] = row
                ordered_rows.append(row)
                added += 1
        offset += len(batch)
        if reported_total is not None and len(ordered_rows) >= reported_total:
            break
        if added == 0:
            break
        # If upstream returned fewer rows than requested and total is reached or unknown, stop.
        if reported_total is None and len(batch) < page_size:
            break

    if not ordered_rows:
        return None, reported_total, False

    truncated = reported_total is not None and len(ordered_rows) < reported_total
    if truncated:
        gaps.append(
            f"hithink宽度截断: returned={len(ordered_rows)} < total={reported_total}"
        )

    pairs = [
        (row.get("price_change_ratio_pct"), row.get("turnover"))
        for row in ordered_rows
    ]
    if pct_out is not None:
        for row in ordered_rows:
            code = _infer_thscode(row.get("thscode") or row.get("ticker"))
            pct = parse_finite_float(row.get("price_change_ratio_pct"))
            if code and pct is not None:
                pct_out[code] = pct
    stats = compute_breadth_stats(pairs, raw_count=len(ordered_rows))
    stats["total"] = reported_total if reported_total is not None else len(ordered_rows)
    stats["returned"] = len(ordered_rows)
    stats["truncated"] = truncated
    return stats, reported_total, truncated


def _fetch_eastmoney_breadth(
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any] | None, dict[str, float]]:
    """Second leg: Eastmoney clist full-A pagination with code deduplication."""
    for attempt in range(2):
        by_code: dict[str, dict[str, Any]] = {}
        ordered_rows: list[dict[str, Any]] = []
        reported_total: int | None = None
        try:
            for pn in range(1, MAX_EASTMONEY_PAGES + 1):
                url = (
                    f"https://push2.eastmoney.com/api/qt/clist/get?pn={pn}&pz=500&po=1&np=1"
                    "&fltt=2&invt=2&fid=f12"
                    "&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
                    "&fields=f2,f3,f6,f12,f14"
                )
                payload = _http_json(url, http_get, timeout=timeout)
                data = payload.get("data") if isinstance(payload, dict) else None
                batch = (data or {}).get("diff") or []
                if isinstance((data or {}).get("total"), int):
                    reported_total = data["total"]
                if not batch:
                    break
                for idx, row in enumerate(batch):
                    if not isinstance(row, dict):
                        continue
                    code = str(row.get("f12") or f"__em_{pn}_{idx}")
                    if code not in by_code:
                        by_code[code] = row
                        ordered_rows.append(row)
                if reported_total is not None and len(ordered_rows) >= reported_total:
                    break
                if sleep_fn:
                    sleep_fn(0.2)
            if not ordered_rows:
                return None, {}
            pairs = [(row.get("f3"), row.get("f6")) for row in ordered_rows]
            pct_by_code: dict[str, float] = {}
            for row in ordered_rows:
                code = _infer_thscode(row.get("f12"))
                pct = parse_finite_float(row.get("f3"))
                if code and pct is not None:
                    pct_by_code[code] = pct
            stats = compute_breadth_stats(pairs, raw_count=len(ordered_rows))
            stats["total"] = reported_total if reported_total is not None else len(ordered_rows)
            stats["returned"] = len(ordered_rows)
            stats["truncated"] = reported_total is not None and len(ordered_rows) < reported_total
            return stats, pct_by_code
        except Exception as exc:
            if attempt == 1:
                gaps.append(f"东财宽度备源失败(2次): {_sanitize_gap_text(exc, max_len=120)}")
            elif sleep_fn:
                sleep_fn(0.5)
    return None, {}


def _fetch_tencent_breadth(
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, Any] | None, dict[str, float]]:
    """Third leg: Tencent aStock rank list with dynamic pagination and code deduplication."""
    by_code: dict[str, dict[str, Any]] = {}
    ordered_rows: list[dict[str, Any]] = []
    reported_total: int | None = None
    offset = 0

    try:
        for _ in range(MAX_TENCENT_RANK_PAGES):
            url = (
                "https://proxy.finance.qq.com/cgi/cgi-bin/rank/hs/getBoardRankList"
                f"?board_code=aStock&sort_type=PriceRatio&direct=down&offset={offset}&count=200"
            )
            payload = _http_json(url, http_get, timeout=timeout)
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, dict):
                break
            batch = data.get("rank_list") or []
            if isinstance(data.get("total"), int):
                reported_total = data["total"]
            if not batch:
                break
            for idx, row in enumerate(batch):
                if not isinstance(row, dict):
                    continue
                code = str(row.get("code") or row.get("symbol") or row.get("stock_code") or f"__tx_{offset}_{idx}")
                if code not in by_code:
                    by_code[code] = row
                    ordered_rows.append(row)
            offset += len(batch)
            if reported_total is not None and offset >= reported_total:
                break
            if sleep_fn:
                sleep_fn(0.1)
    except Exception as exc:
        gaps.append(f"腾讯rank宽度备源失败: {_sanitize_gap_text(exc, max_len=120)}（已去重取得{len(ordered_rows)}条）")

    if not ordered_rows:
        return None, {}

    pairs: list[tuple[float | None, float | None]] = []
    pct_by_code: dict[str, float] = {}
    for row in ordered_rows:
        pct = parse_finite_float(row.get("zdf"))
        amt_wan = parse_finite_float(row.get("turnover"))
        amt_yuan = amt_wan * 10000.0 if amt_wan is not None else None
        pairs.append((pct, amt_yuan))
        code = _infer_thscode(row.get("code") or row.get("symbol") or row.get("stock_code"))
        if code and pct is not None:
            pct_by_code[code] = pct

    stats = compute_breadth_stats(pairs, raw_count=len(ordered_rows))
    stats["total"] = reported_total if reported_total is not None else len(ordered_rows)
    stats["returned"] = len(ordered_rows)
    stats["truncated"] = reported_total is not None and len(ordered_rows) < reported_total
    return stats, pct_by_code


def collect_breadth_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run 3-leg breadth failover: hithink -> Eastmoney -> Tencent."""
    gaps: list[str] = []
    try:
        pct_by_code: dict[str, float] = {}
        stats, _, _ = _fetch_hithink_breadth(
            hithink_call, gaps, timeout=hithink_timeout, pct_out=pct_by_code
        )
        if stats and stats["valid_count"] > 0:
            return {
                "source": "hithink-finance",
                "scope": "hithink全市场A股快照样本",
                "degraded": bool(stats.get("truncated")),
                "breadth": stats,
                "gaps": gaps,
                "_pct_by_code": pct_by_code,
            }
        gaps.append("hithink全市场快照返回空有效样本")
    except Exception as exc:
        gaps.append(f"hithink全市场快照失败: {_sanitize_gap_text(exc, max_len=120)}")

    em_stats, em_pct = _fetch_eastmoney_breadth(http_get, gaps, timeout=http_timeout, sleep_fn=sleep_fn)
    best_stats = em_stats
    best_pct = em_pct
    best_source = "eastmoney_clist"
    best_scope = "东财全A含ST（与ex-ST口径不可直接对比）"

    if not em_stats or em_stats["valid_count"] < 4000:
        tx_stats, tx_pct = _fetch_tencent_breadth(http_get, gaps, timeout=http_timeout, sleep_fn=sleep_fn)
        if tx_stats and (not best_stats or tx_stats["valid_count"] > best_stats["valid_count"]):
            best_stats = tx_stats
            best_pct = tx_pct
            best_source = "tencent_rank"
            best_scope = "腾讯aStock榜单去重样本（非完整全A口径）"

    if best_stats and best_stats["valid_count"] > 0:
        if best_stats["valid_count"] < 4000:
            gaps.append(
                f"宽度分页不完整: valid={best_stats['valid_count']}/{best_stats.get('total')}，降级为样本"
            )
        return {
            "source": best_source,
            "scope": best_scope,
            "degraded": True,
            "breadth": best_stats,
            "gaps": gaps,
            "_pct_by_code": best_pct,
        }

    gaps.append("全市场宽度三腿全部不可用")
    return {
        "source": "unavailable",
        "scope": "unavailable",
        "degraded": True,
        "breadth": None,
        "gaps": gaps,
        "_pct_by_code": {},
    }


# ------------------------------------------------------------------ Leg 2: Indices

def _normalize_index_row(
    *,
    code: str,
    name: str | None,
    last: Any,
    prev: Any,
    open_px: Any,
    high: Any,
    low: Any,
    change_pct: Any,
    turnover_yuan: Any,
) -> dict[str, Any]:
    return {
        "code": code,
        "name": name or INDEX_NAME_BY_CODE.get(code, code),
        "last": parse_finite_float(last),
        "prev": parse_finite_float(prev),
        "open": parse_finite_float(open_px),
        "high": parse_finite_float(high),
        "low": parse_finite_float(low),
        "change_pct": parse_finite_float(change_pct),
        "turnover_yuan": parse_finite_float(turnover_yuan),
    }


def parse_tencent_qt_indices(raw_text: str) -> list[dict[str, Any]]:
    """Parse qt.gtimg.cn response for the 6 core indices into unified schema."""
    by_code: dict[str, dict[str, Any]] = {}
    for line in raw_text.splitlines():
        if '"' not in line:
            continue
        prefix = line.split("=", 1)[0].strip()
        tx_key = prefix[2:] if prefix.startswith("v_") else ""
        fields = line.split('"')[1].split("~")
        if len(fields) < 35:
            continue
        code = INDEX_CODE_BY_TX.get(tx_key)
        if not code:
            suffix = _TX_MARKET_TO_SUFFIX.get(fields[0])
            if suffix and len(fields[2]) == 6:
                code = f"{fields[2]}.{suffix}"
        if not code or code not in INDEX_NAME_BY_CODE:
            continue
        amt_wan = parse_finite_float(fields[37]) if len(fields) > 37 else None
        turnover_yuan = round(amt_wan * 10000.0, 2) if amt_wan is not None else None
        by_code[code] = _normalize_index_row(
            code=code,
            name=INDEX_NAME_BY_CODE.get(code) or fields[1],
            last=fields[3],
            prev=fields[4],
            open_px=fields[5],
            high=fields[33],
            low=fields[34],
            change_pct=fields[32],
            turnover_yuan=turnover_yuan,
        )
    return [by_code[code] for code, _, _ in CORE_INDICES if code in by_code]


def collect_indices_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> dict[str, Any]:
    """Fetch 6 core indices with unified schema (hithink primary -> Tencent fallback)."""
    gaps: list[str] = []
    codes_arg = ",".join(code for code, _, _ in CORE_INDICES)
    try:
        data = hithink_call(["index", "snapshot", "--thscodes", codes_arg], timeout=hithink_timeout)
        items = data.get("item") if isinstance(data, dict) else None
        if isinstance(items, list) and items:
            normalized: dict[str, dict[str, Any]] = {}
            for row in items:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("thscode") or "")
                if code not in INDEX_NAME_BY_CODE:
                    continue
                normalized[code] = _normalize_index_row(
                    code=code,
                    name=row.get("name") or INDEX_NAME_BY_CODE[code],
                    last=row.get("last_price"),
                    prev=row.get("prev_price"),
                    open_px=row.get("open_price"),
                    high=row.get("high_price"),
                    low=row.get("low_price"),
                    change_pct=row.get("price_change_ratio_pct"),
                    turnover_yuan=row.get("turnover"),
                )
            ordered = [normalized[code] for code, _, _ in CORE_INDICES if code in normalized]
            if ordered:
                missing = [code for code, _, _ in CORE_INDICES if code not in normalized]
                if missing:
                    gaps.append(f"hithink指数缺失: {','.join(missing)}")
                return {
                    "source": "hithink-finance",
                    "degraded": bool(missing),
                    "indices": ordered,
                    "gaps": gaps,
                }
        gaps.append("hithink指数返回空列表")
    except Exception as exc:
        gaps.append(f"hithink指数失败: {_sanitize_gap_text(exc, max_len=120)}")

    try:
        tx_codes = ",".join(tx for _, _, tx in CORE_INDICES)
        raw = http_get(f"https://qt.gtimg.cn/q={tx_codes}", timeout=http_timeout, encoding="gbk")
        ordered = parse_tencent_qt_indices(raw)
        if ordered:
            present = {row["code"] for row in ordered}
            missing = [code for code, _, _ in CORE_INDICES if code not in present]
            if missing:
                gaps.append(f"腾讯指数备源缺失: {','.join(missing)}")
            return {
                "source": "tencent_qt",
                "degraded": True,
                "indices": ordered,
                "gaps": gaps,
            }
        gaps.append("腾讯指数备源返回空列表")
    except Exception as exc:
        gaps.append(f"腾讯指数备源失败: {_sanitize_gap_text(exc, max_len=120)}")

    return {
        "source": "unavailable",
        "degraded": True,
        "indices": [],
        "gaps": gaps,
    }


# ------------------------------------------------------------------ Leg 3: Pools

def _fetch_hithink_pool(
    pool_subcommand: str,
    hithink_call: Callable[..., dict[str, Any]],
    *,
    date_ms: int | None = None,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    """Paginate through special limit-up/limit-down/limit-break pool (--size 200 --page N)."""
    by_code: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    reported_total: int | None = None
    total_pages: int | None = None

    for page in range(1, MAX_POOL_PAGES + 1):
        cmd = ["special", pool_subcommand, "--size", "200", "--page", str(page)]
        if date_ms is not None:
            cmd.extend(["--date-ms", str(date_ms)])
        data = hithink_call(cmd, timeout=timeout)
        items = data.get("item") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise RuntimeError(f"special {pool_subcommand} missing item list")
        pagination = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
        if isinstance(pagination.get("total"), int):
            reported_total = pagination["total"]
        if isinstance(pagination.get("pages"), int):
            total_pages = pagination["pages"]

        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            key = str(item.get("thscode") or item.get("ticker") or f"__p_{page}_{idx}")
            if key not in by_code:
                by_code[key] = item
                rows.append(item)

        if not items:
            break
        if total_pages is not None and page >= total_pages:
            break
        if reported_total is not None and len(rows) >= reported_total:
            break
        if total_pages is None and len(items) < 200:
            break

    truncated = reported_total is not None and len(rows) < reported_total
    return rows, reported_total, truncated


def _normalize_pool_members(
    rows: list[dict[str, Any]],
    *,
    has_flags: bool,
) -> tuple[list[dict[str, Any]], int, int]:
    """Filter ST/delisting/new stocks and return (ex_st_new_members, filtered_count, missing_name_count).

    Fail-closed accounting: any row missing a non-empty `name` (when not already flagged ST/new)
    is counted in `missing_name_count` so callers emit an explicit data_gap instead of silently passing.
    """
    kept: list[dict[str, Any]] = []
    filtered = 0
    missing_name_count = 0
    for row in rows:
        raw_name = row.get("name")
        has_valid_name = isinstance(raw_name, str) and bool(unicodedata.normalize("NFKC", raw_name).strip())
        if _is_pool_row_st_or_new(row, has_flags=has_flags):
            filtered += 1
            continue
        if not has_valid_name:
            missing_name_count += 1
        code = _infer_thscode(row.get("thscode") or row.get("ticker")) or str(
            row.get("thscode") or row.get("ticker") or ""
        )
        raw_cnt = row.get("continue_day_cnt")
        cnt = raw_cnt if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool) and raw_cnt >= 1 else None
        kept.append({
            "thscode": code,
            "name": str(raw_name or ""),
            "continue_day_cnt": cnt,
        })
    return kept, filtered, missing_name_count


def _load_cached_limit_up_pool(trade_date: str, runtime_dir: str | Path | None) -> list[dict[str, Any]] | None:
    if runtime_dir is None:
        return None
    path = pools_cache_path(trade_date, runtime_dir=runtime_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("trade_date") != trade_date:
        return None
    members = data.get("ex_st_new_limit_up")
    if isinstance(members, list):
        return [m for m in members if isinstance(m, dict) and isinstance(m.get("thscode"), str)]
    return None


def _save_limit_up_pool_cache(
    trade_date: str,
    ex_members: list[dict[str, Any]],
    *,
    raw_count: int,
    filtered_count: int,
    runtime_dir: str | Path | None,
) -> None:
    if runtime_dir is None:
        return
    path = pools_cache_path(trade_date, runtime_dir=runtime_dir)
    payload = {
        "schema_version": 1,
        "trade_date": trade_date,
        "caliber": "ex_st_new",
        "raw_count": raw_count,
        "filtered_st_or_new": filtered_count,
        "ex_st_new_count": len(ex_members),
        "ex_st_new_limit_up": ex_members,
    }
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def load_or_fetch_prev_limit_up_pool(
    prev_trade_date: str,
    *,
    hithink_call: Callable[..., dict[str, Any]],
    runtime_dir: str | Path | None = None,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> tuple[list[dict[str, Any]] | None, str, str | None]:
    """Load T-1 ex_st_new limit-up pool from cache or backfill via `--date-ms` (zero cold-start)."""
    cached = _load_cached_limit_up_pool(prev_trade_date, runtime_dir=runtime_dir)
    if cached is not None:
        return cached, "cache", None
    try:
        date_ms = _date_to_shanghai_ms(prev_trade_date)
        raw_rows, reported_total, truncated = _fetch_hithink_pool(
            "limit-up-pool",
            hithink_call,
            date_ms=date_ms,
            timeout=timeout,
        )
        ex_members, filtered_cnt, missing_names = _normalize_pool_members(raw_rows, has_flags=True)
        if missing_names > 0:
            return (
                None,
                "missing_name_gap",
                f"T-1({prev_trade_date})涨停池存在{missing_names}条空名称记录(fail-closed拒作ST过滤基线)",
            )
        if not truncated:
            _save_limit_up_pool_cache(
                prev_trade_date,
                ex_members,
                raw_count=len(raw_rows),
                filtered_count=filtered_cnt,
                runtime_dir=runtime_dir,
            )
            return ex_members, "backfill_date_ms", None
        return (
            None,
            "truncated",
            f"T-1({prev_trade_date})涨停池回补截断: returned={len(raw_rows)} < total={reported_total}",
        )
    except Exception as exc:
        return None, "failed", f"T-1({prev_trade_date})涨停池回补失败: {_sanitize_gap_text(exc, max_len=100)}"


def compute_promotion_rates(
    today_ex_lu: list[dict[str, Any]] | None,
    prev_ex_lu: list[dict[str, Any]] | None,
    *,
    prev_trade_date: str | None = None,
) -> dict[str, Any]:
    """Compute exact ex_st_new 1->2 and 2+ promotion rates; zero denominator returns None + empty_prev_pool."""
    if today_ex_lu is None or prev_ex_lu is None:
        return {
            "promotion_1to2_rate": None,
            "promotion_1to2_status": "unverified",
            "promotion_2plus_rate": None,
            "promotion_2plus_status": "unverified",
            "promotion_counts": {
                "prev_trade_date": prev_trade_date,
                "prev_1_count": None,
                "today_1to2_count": None,
                "prev_2plus_count": None,
                "today_2plus_count": None,
            },
        }

    today_codes = {m["thscode"] for m in today_ex_lu if m.get("thscode")}
    prev_1_codes = {m["thscode"] for m in prev_ex_lu if m.get("thscode") and m.get("continue_day_cnt") == 1}
    prev_2plus_codes = {
        m["thscode"]
        for m in prev_ex_lu
        if m.get("thscode") and isinstance(m.get("continue_day_cnt"), int) and m["continue_day_cnt"] >= 2
    }

    hit_1to2 = len(today_codes & prev_1_codes)
    hit_2plus = len(today_codes & prev_2plus_codes)

    if len(prev_1_codes) == 0:
        rate_1to2, status_1to2 = None, "empty_prev_pool"
    else:
        rate_1to2, status_1to2 = round(hit_1to2 / len(prev_1_codes), 6), "verified"

    if len(prev_2plus_codes) == 0:
        rate_2plus, status_2plus = None, "empty_prev_pool"
    else:
        rate_2plus, status_2plus = round(hit_2plus / len(prev_2plus_codes), 6), "verified"

    return {
        "promotion_1to2_rate": rate_1to2,
        "promotion_1to2_status": status_1to2,
        "promotion_2plus_rate": rate_2plus,
        "promotion_2plus_status": status_2plus,
        "promotion_counts": {
            "prev_trade_date": prev_trade_date,
            "prev_1_count": len(prev_1_codes),
            "today_1to2_count": hit_1to2,
            "prev_2plus_count": len(prev_2plus_codes),
            "today_2plus_count": hit_2plus,
        },
    }


def compute_yesterday_limit_up_median(
    prev_ex_lu: list[dict[str, Any]] | None,
    pct_by_code: dict[str, float],
) -> dict[str, Any]:
    """Compute today's median change_pct of T-1 ex_st_new limit-up stocks using zero extra network calls."""
    if prev_ex_lu is None:
        return {
            "yesterday_limit_up_median_pct": None,
            "yesterday_limit_up_matched_count": 0,
            "yesterday_limit_up_prev_total": None,
        }
    prev_codes = [m["thscode"] for m in prev_ex_lu if m.get("thscode")]
    matched_pcts = [
        pct_by_code[code]
        for code in prev_codes
        if code in pct_by_code and parse_finite_float(pct_by_code[code]) is not None
    ]
    return {
        "yesterday_limit_up_median_pct": round(statistics.median(matched_pcts), 4) if matched_pcts else None,
        "yesterday_limit_up_matched_count": len(matched_pcts),
        "yesterday_limit_up_prev_total": len(prev_codes),
    }


def collect_pools_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    trade_date: str | None = None,
    prev_trade_date: str | None = None,
    runtime_dir: str | Path | None = None,
    persist_today_close_cache: bool = False,
) -> dict[str, Any]:
    """Collect unified ex_st_new limit-up/down/break pools, board heights, and T-1 promotion metrics."""
    gaps: list[str] = []
    results: dict[str, list[dict[str, Any]] | None] = {
        "limit_up": None,
        "limit_down": None,
        "limit_break": None,
    }
    truncated_flags: dict[str, bool] = {"limit_up": False, "limit_down": False, "limit_break": False}
    cmd_map = {
        "limit_up": "limit-up-pool",
        "limit_down": "limit-down-pool",
        "limit_break": "limit-break-pool",
    }

    for key, subcmd in cmd_map.items():
        try:
            rows, reported_total, truncated = _fetch_hithink_pool(
                subcmd, hithink_call, timeout=hithink_timeout
            )
            results[key] = rows
            truncated_flags[key] = truncated
            if truncated:
                gaps.append(f"{subcmd}分页截断: returned={len(rows)} < total={reported_total}")
        except Exception as exc:
            gaps.append(f"hithink {subcmd}失败: {_sanitize_gap_text(exc, max_len=120)}")

    lu_raw = results["limit_up"]
    ld_raw = results["limit_down"]
    lb_raw = results["limit_break"]

    lu_ex, lu_filtered, lu_missing_names = (
        _normalize_pool_members(lu_raw, has_flags=True) if lu_raw is not None else (None, 0, 0)
    )
    ld_ex, ld_filtered, ld_missing_names = (
        _normalize_pool_members(ld_raw, has_flags=False) if ld_raw is not None else (None, 0, 0)
    )
    lb_ex, lb_filtered, lb_missing_names = (
        _normalize_pool_members(lb_raw, has_flags=False) if lb_raw is not None else (None, 0, 0)
    )
    for pool_label, missing_cnt in (
        ("limit-up-pool", lu_missing_names),
        ("limit-down-pool", ld_missing_names),
        ("limit-break-pool", lb_missing_names),
    ):
        if missing_cnt > 0:
            gaps.append(
                f"data_gap:{pool_label}存在{missing_cnt}条空名称记录(ST/次新过滤fail-closed告警)"
            )

    if persist_today_close_cache and trade_date and lu_ex is not None and not truncated_flags["limit_up"]:
        try:
            _save_limit_up_pool_cache(
                trade_date,
                lu_ex,
                raw_count=len(lu_raw or []),
                filtered_count=lu_filtered,
                runtime_dir=runtime_dir,
            )
        except Exception as exc:
            gaps.append(f"当日收盘涨停池缓存写入失败: {_sanitize_gap_text(exc, max_len=80)}")

    lu_count = len(lu_ex) if lu_ex is not None else None
    ld_count = len(ld_ex) if ld_ex is not None else None
    lb_count = len(lb_ex) if lb_ex is not None else None

    break_rate: float | None = None
    if lu_count is not None and lb_count is not None:
        denom = lu_count + lb_count
        break_rate = round(lb_count / denom, 6) if denom > 0 else 0.0

    boards: dict[str, int] = {}
    max_board: int | None = None
    if lu_ex is not None:
        counts: dict[int, int] = {}
        for row in lu_ex:
            cnt = row.get("continue_day_cnt")
            if isinstance(cnt, int) and cnt >= 1:
                counts[cnt] = counts.get(cnt, 0) + 1
        boards = {str(k): counts[k] for k in sorted(counts)}
        max_board = max(counts) if counts else 0

    prev_ex_lu: list[dict[str, Any]] | None = None
    prev_pool_source: str | None = None
    if prev_trade_date:
        prev_ex_lu, prev_pool_source, prev_gap = load_or_fetch_prev_limit_up_pool(
            prev_trade_date,
            hithink_call=hithink_call,
            runtime_dir=runtime_dir,
            timeout=hithink_timeout,
        )
        if prev_gap:
            gaps.append(prev_gap)

    promo = compute_promotion_rates(lu_ex, prev_ex_lu, prev_trade_date=prev_trade_date)

    any_ok = any(v is not None for v in (lu_count, ld_count, lb_count))
    all_ok = all(v is not None for v in (lu_count, ld_count, lb_count))
    return {
        "source": "hithink-finance" if any_ok else "unavailable",
        "degraded": not all_ok or bool(gaps),
        "pools": {
            "caliber": "ex_st_new",
            "limit_up_count": lu_count,
            "limit_down_count": ld_count,
            "limit_break_count": lb_count,
            "break_rate": break_rate,
            "boards": boards,
            "max_board": max_board,
            "raw_counts": {
                "limit_up_count": len(lu_raw) if lu_raw is not None else None,
                "limit_down_count": len(ld_raw) if ld_raw is not None else None,
                "limit_break_count": len(lb_raw) if lb_raw is not None else None,
                "st_or_new_filtered": {
                    "limit_up": lu_filtered if lu_raw is not None else None,
                    "limit_down": ld_filtered if ld_raw is not None else None,
                    "limit_break": lb_filtered if lb_raw is not None else None,
                },
                "missing_name_counts": {
                    "limit_up": lu_missing_names if lu_raw is not None else None,
                    "limit_down": ld_missing_names if ld_raw is not None else None,
                    "limit_break": lb_missing_names if lb_raw is not None else None,
                },
            },
            "ex_st_new": {
                "limit_up_count": lu_count,
                "limit_down_count": ld_count,
                "limit_break_count": lb_count,
                "break_rate": break_rate,
                "boards": boards,
                "max_board": max_board,
            },
            "prev_pool_source": prev_pool_source,
            **promo,
            "yesterday_limit_up_median_pct": None,
            "yesterday_limit_up_matched_count": 0,
            "yesterday_limit_up_prev_total": len(prev_ex_lu) if prev_ex_lu is not None else None,
        },
        "_prev_ex_lu": prev_ex_lu,
        "gaps": gaps,
    }


# ------------------------------------------------------------------ Leg 4: Sectors

def _summarize_heatmap_boards(payload: Any, top_n: int = 8) -> dict[str, Any]:
    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {"top": [], "bottom": [], "count": 0}
    cleaned = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        pct = parse_finite_float(row.get("change_pct"))
        cleaned.append({
            "code": row.get("code") or row.get("symbol"),
            "name": row.get("name"),
            "change_pct": pct,
            "turnover_yuan": parse_finite_float(row.get("turnover") or row.get("amount")),
        })
    valid = [r for r in cleaned if r["change_pct"] is not None]
    valid_sorted = sorted(valid, key=lambda r: r["change_pct"], reverse=True)
    return {
        "top": valid_sorted[:top_n],
        "bottom": list(reversed(valid_sorted[-5:])) if len(valid_sorted) >= 5 else [],
        "count": len(valid_sorted),
    }


_ISO_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_GAP_PRIVACY_WORD_RE = re.compile(
    r"\b(?:account_id|position_id|hold_rate|hold_profit|rzrqFundKey|fund_key|"
    r"t1_cost|t1_cost_est_pnl|available_cash|total_asset|total_assets)\b",
    re.IGNORECASE,
)
_GAP_STATIC_TOKENS: tuple[str, ...] = (
    "#sec-6",
    "b-ledger",
    "portfolio-sync",
    'class="sensitive"',
    "data-privacy",
)


def _sanitize_gap_text(text: Any, max_len: int = 120) -> str:
    """Scrub upstream diagnostic text so gap strings never trip downstream public privacy gates."""
    cleaned = str(text or "").replace("\n", " ").replace("\r", " ").strip()[:max_len]
    for token in _GAP_STATIC_TOKENS:
        cleaned = re.sub(re.escape(token), "[filtered]", cleaned, flags=re.IGNORECASE)
    return _GAP_PRIVACY_WORD_RE.sub("[filtered]", cleaned)


def _parse_shanghai_date(value: Any) -> tuple[str | None, str | None]:
    """Parse an ISO-8601 date or timestamp into an Asia/Shanghai YYYY-MM-DD string.

    Returns (date_iso, error_reason). Both are None when value is absent (None or blank).
    """
    if value is None:
        return None, None
    if not isinstance(value, str):
        return None, "非字符串时间"
    raw_ts = value.strip()
    if not raw_ts:
        return None, None
    if _ISO_DATE_ONLY_RE.fullmatch(raw_ts):
        try:
            return dt.date.fromisoformat(raw_ts).isoformat(), None
        except ValueError:
            return None, "非法日期"
    norm_ts = f"{raw_ts[:-1]}+00:00" if raw_ts.endswith(("Z", "z")) else raw_ts
    try:
        parsed = dt.datetime.fromisoformat(norm_ts)
    except ValueError:
        return None, "非法时间戳"
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    else:
        parsed = parsed.astimezone(SHANGHAI)
    return parsed.date().isoformat(), None


def _extract_mainline_breadth_from_matrix(
    rot_payload: dict[str, Any],
) -> dict[str, Any]:
    """Extract mainline industry single-day breadth ratio from sector-heatmap `view=matrix`.

    Returns `status="unverified"` whenever `breadth_provenance.membership_partial` is True
    or effective sector breadth coverage is below 80%.
    """
    provenance = rot_payload.get("breadth_provenance")
    if isinstance(provenance, dict) and provenance.get("membership_partial") is True:
        return {
            "mainline_breadth_ratio": None,
            "mainline_breadth_status": "unverified",
            "mainline_name": None,
            "mainline_code": None,
            "mainline_breadth_reason": "membership_partial=true",
        }

    rows = rot_payload.get("rows")
    if not isinstance(rows, list) or not rows:
        return {
            "mainline_breadth_ratio": None,
            "mainline_breadth_status": "unverified",
            "mainline_name": None,
            "mainline_code": None,
            "mainline_breadth_reason": "matrix_rows_empty",
        }

    coverage = rot_payload.get("coverage") if isinstance(rot_payload.get("coverage"), dict) else {}
    total_sectors = coverage.get("total")
    if not isinstance(total_sectors, int) or total_sectors <= 0:
        total_sectors = len(rows)

    valid_rows: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        breadth = row.get("breadth")
        if not isinstance(breadth, dict):
            continue
        if breadth.get("membership_partial") is True:
            continue
        row_cov_pct = parse_finite_float(breadth.get("coverage_pct"))
        if row_cov_pct is None or row_cov_pct < MIN_SECTOR_BREADTH_COVERAGE * 100.0:
            continue
        adv_pct = parse_finite_float(breadth.get("advancer_share_pct"))
        if adv_pct is None or adv_pct < 0 or adv_pct > 100:
            continue
        valid_rows.append({
            "code": str(row.get("code") or ""),
            "name": str(row.get("name") or ""),
            "daily_change_pct": parse_finite_float(row.get("daily_change_pct")),
            "relative_strength_pct": parse_finite_float(row.get("relative_strength_pct")),
            "advancer_ratio": round(adv_pct / 100.0, 4),
        })

    sector_coverage_ratio = len(valid_rows) / max(total_sectors, 1)
    if sector_coverage_ratio < MIN_SECTOR_BREADTH_COVERAGE:
        return {
            "mainline_breadth_ratio": None,
            "mainline_breadth_status": "unverified",
            "mainline_name": None,
            "mainline_code": None,
            "mainline_breadth_reason": (
                f"coverage_below_80pct({len(valid_rows)}/{total_sectors}={sector_coverage_ratio:.2%})"
            ),
        }

    by_code = {r["code"]: r for r in valid_rows if r["code"]}
    chosen: dict[str, Any] | None = None
    summary = rot_payload.get("summary") if isinstance(rot_payload.get("summary"), dict) else {}
    for item in summary.get("strengthening") or []:
        if isinstance(item, dict) and str(item.get("code") or "") in by_code:
            chosen = by_code[str(item["code"])]
            break

    if chosen is None:
        ranked = sorted(
            valid_rows,
            key=lambda r: (
                r["daily_change_pct"] if r["daily_change_pct"] is not None else -1e9,
                r["advancer_ratio"],
            ),
            reverse=True,
        )
        chosen = ranked[0] if ranked else None

    if chosen is None:
        return {
            "mainline_breadth_ratio": None,
            "mainline_breadth_status": "unverified",
            "mainline_name": None,
            "mainline_code": None,
            "mainline_breadth_reason": "no_mainline_candidate",
        }

    return {
        "mainline_breadth_ratio": chosen["advancer_ratio"],
        "mainline_breadth_status": "verified",
        "mainline_name": chosen["name"] or chosen["code"],
        "mainline_code": chosen["code"] or None,
        "mainline_breadth_reason": None,
    }


def _validate_rotation_summary(
    rot_payload: Any,
    *,
    trade_date: str,
    slot: str | None = None,
    mode: str = "breadth",
    prev_trade_date: str | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Enforce freshness & trade-date gate on /api/rotation/summary payload.

    Explicitly distinguishes true `stale` snapshots from `prev_session_expected`
    during pre-market slots (< 09:30 CST) when observations align with prev_trade_date.
    """
    if not isinstance(rot_payload, dict):
        return None, f"sector-heatmap轮动快照已拦截(目标交易日={trade_date}): 响应非JSON对象"

    raw_sid = rot_payload.get("snapshot_id")
    sid_clean = (
        _sanitize_gap_text(raw_sid, max_len=32)
        if isinstance(raw_sid, str) and raw_sid.strip()
        else ""
    )
    reasons: list[str] = []

    stale_val = rot_payload.get("stale")
    if isinstance(stale_val, str):
        is_stale = stale_val.strip().lower() not in ("", "false", "0")
    else:
        is_stale = bool(stale_val)
    if is_stale:
        reasons.append("stale=true")

    freshness_val = rot_payload.get("freshness")
    if isinstance(freshness_val, str) and freshness_val.strip().lower() in ("stale", "expired"):
        reasons.append(f"freshness={_sanitize_gap_text(freshness_val, max_len=24)}")

    collection_state = rot_payload.get("collection_state")
    if collection_state != "ready":
        state_str = (
            _sanitize_gap_text(collection_state, max_len=32)
            if collection_state is not None
            else "missing"
        )
        reasons.append(f"collection_state={state_str}")

    benchmark_raw = rot_payload.get("benchmark")
    if benchmark_raw is not None and not isinstance(benchmark_raw, dict):
        reasons.append("benchmark格式无效")
        benchmark_obs: Any = None
    else:
        benchmark_obs = benchmark_raw.get("observed_at") if isinstance(benchmark_raw, dict) else None

    ts_candidates: tuple[tuple[str, Any], ...] = (
        ("snapshot_time", rot_payload.get("snapshot_time")),
        ("provider_observed_at", rot_payload.get("provider_observed_at")),
        ("benchmark.observed_at", benchmark_obs),
    )
    observed_dates: list[tuple[str, str]] = []
    invalid_fields: list[str] = []
    allow_prev_session = bool(_is_pre_market_slot(mode, slot) and prev_trade_date)
    matched_prev_session = False

    for field_name, ts_val in ts_candidates:
        obs_date, err = _parse_shanghai_date(ts_val)
        if err is not None:
            invalid_fields.append(f"{field_name}格式无效")
        elif obs_date is not None:
            observed_dates.append((field_name, obs_date))
            if obs_date < trade_date:
                if allow_prev_session and obs_date == prev_trade_date:
                    matched_prev_session = True
                else:
                    reasons.append(f"{field_name}={obs_date}(落后于{trade_date})")
            elif obs_date > trade_date:
                reasons.append(f"{field_name}={obs_date}(非目标交易日{trade_date})")

    if invalid_fields:
        reasons.extend(invalid_fields)
    elif not observed_dates:
        reasons.append(
            "缺少可核验观测时间(snapshot_time/provider_observed_at/benchmark.observed_at)"
        )

    if reasons:
        sid_prefix = f"snapshot_id={sid_clean}, " if sid_clean else ""
        gap_msg = (
            f"sector-heatmap轮动快照已拦截({sid_prefix}目标交易日={trade_date}): "
            + "; ".join(reasons)
        )
        return None, gap_msg

    date_alignment = "prev_session_expected" if matched_prev_session else "current_session"
    summary = rot_payload.get("summary") if isinstance(rot_payload.get("summary"), dict) else {}
    return (
        {
            "snapshot_id": rot_payload.get("snapshot_id"),
            "snapshot_time": rot_payload.get("snapshot_time"),
            "provider_observed_at": rot_payload.get("provider_observed_at"),
            "stale": False,
            "date_alignment": date_alignment,
            "window": rot_payload.get("window"),
            "collection_state": rot_payload.get("collection_state"),
            "benchmark": benchmark_raw if isinstance(benchmark_raw, dict) else None,
            "strengthening": (summary.get("strengthening") or [])[:5],
            "weakening": (summary.get("weakening") or [])[:5],
        },
        None,
    )


def _collect_sectors_from_heatmap(
    http_get: Callable[..., str],
    base_url: str,
    timeout: float,
    *,
    rotation_timeout: float | None = None,
    trade_date: str | None = None,
    slot: str | None = None,
    mode: str = "breadth",
    prev_trade_date: str | None = None,
    gaps: list[str] | None = None,
) -> dict[str, Any]:
    base = base_url.rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOOPBACK_HOSTS:
        raise RuntimeError(f"sector-heatmap base_url must be loopback: {base}")

    target_date = trade_date or dt.datetime.now(SHANGHAI).date().isoformat()
    gap_sink = gaps if gaps is not None else []
    rot_to = rotation_timeout if rotation_timeout is not None else max(timeout, DEFAULT_SECTOR_ROTATION_TIMEOUT)

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_ind = pool.submit(_http_json, f"{base}/api/boards?kind=industry", http_get, timeout)
        fut_con = pool.submit(_http_json, f"{base}/api/boards?kind=concept", http_get, timeout)
        fut_rot = pool.submit(
            _http_json,
            f"{base}/api/rotation/summary?universe=industry&window=5&view=matrix&limit=400",
            http_get,
            rot_to,
        )

        ind_err: Exception | None = None
        con_err: Exception | None = None
        ind_payload: Any = None
        con_payload: Any = None
        try:
            ind_payload = fut_ind.result()
        except Exception as exc:
            ind_err = exc
        try:
            con_payload = fut_con.result()
        except Exception as exc:
            con_err = exc

        if ind_err is not None and con_err is not None:
            raise ind_err
        if ind_err is not None:
            gap_sink.append(f"sector-heatmap行业榜获取失败: {_sanitize_gap_text(ind_err, max_len=100)}")
        if con_err is not None:
            gap_sink.append(f"sector-heatmap概念榜获取失败: {_sanitize_gap_text(con_err, max_len=100)}")

        rotation_summary: dict[str, Any] | None = None
        mainline_info: dict[str, Any] = {
            "mainline_breadth_ratio": None,
            "mainline_breadth_status": "unverified",
            "mainline_name": None,
            "mainline_code": None,
            "mainline_breadth_reason": "rotation_unavailable",
        }
        try:
            rot_payload = fut_rot.result()
        except Exception as exc:
            gap_sink.append(
                f"sector-heatmap轮动摘要获取失败(目标交易日={target_date}): "
                f"{_sanitize_gap_text(exc, max_len=100)}"
            )
        else:
            rotation_summary, rot_gap = _validate_rotation_summary(
                rot_payload,
                trade_date=target_date,
                slot=slot,
                mode=mode,
                prev_trade_date=prev_trade_date,
            )
            if rot_gap:
                gap_sink.append(rot_gap)
            elif isinstance(rot_payload, dict):
                if rotation_summary and rotation_summary.get("date_alignment") == "prev_session_expected":
                    mainline_info = {
                        "mainline_breadth_ratio": None,
                        "mainline_breadth_status": "unverified",
                        "mainline_name": None,
                        "mainline_code": None,
                        "mainline_breadth_reason": "prev_session_only",
                    }
                elif isinstance(rot_payload.get("rows"), list) or isinstance(rot_payload.get("breadth_provenance"), dict):
                    mainline_info = _extract_mainline_breadth_from_matrix(rot_payload)
                    if mainline_info["mainline_breadth_status"] == "unverified":
                        reason = mainline_info.get("mainline_breadth_reason") or "unverified"
                        gap_sink.append(f"sector-heatmap主线行业宽度未验证: {reason}")
                else:
                    mainline_info = {
                        "mainline_breadth_ratio": None,
                        "mainline_breadth_status": "unverified",
                        "mainline_name": None,
                        "mainline_code": None,
                        "mainline_breadth_reason": "matrix_rows_missing",
                    }

    result: dict[str, Any] = {
        "industry": _summarize_heatmap_boards(ind_payload),
        "concept": _summarize_heatmap_boards(con_payload),
        "rotation": rotation_summary,
        "mainline_breadth_ratio": mainline_info["mainline_breadth_ratio"],
        "mainline_breadth_status": mainline_info["mainline_breadth_status"],
    }
    if mainline_info["mainline_name"]:
        result["mainline_name"] = mainline_info["mainline_name"]
    if mainline_info["mainline_code"]:
        result["mainline_code"] = mainline_info["mainline_code"]
    if mainline_info.get("mainline_breadth_reason"):
        result["mainline_breadth_reason"] = mainline_info["mainline_breadth_reason"]
    return result


def _collect_sectors_from_hithink(
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
    max_catalog_codes: int = 400,
) -> dict[str, Any] | None:
    """Fallback sector leg: dynamically fetch index catalog + index snapshot (up to 400 industries)."""
    catalog = hithink_call(["index", "catalog", "--tag", "industry"], timeout=timeout)
    items = catalog.get("item") if isinstance(catalog, dict) else None
    if not isinstance(items, list) or not items:
        raise RuntimeError("hithink index catalog industry returned empty list")

    name_map: dict[str, str] = {}
    codes: list[str] = []
    for row in items:
        if not isinstance(row, dict):
            continue
        code = row.get("thscode")
        name = row.get("name")
        if isinstance(code, str) and code and code not in name_map:
            name_map[code] = str(name or code)
            codes.append(code)
            if len(codes) >= max_catalog_codes:
                break

    rows: list[dict[str, Any]] = []
    for start in range(0, len(codes), HITHINK_INDEX_BATCH_SIZE):
        chunk = codes[start : start + HITHINK_INDEX_BATCH_SIZE]
        snap = hithink_call(["index", "snapshot", "--thscodes", ",".join(chunk)], timeout=timeout)
        for item in (snap.get("item") if isinstance(snap, dict) else None) or []:
            if not isinstance(item, dict):
                continue
            code = str(item.get("thscode") or "")
            pct = parse_finite_float(item.get("price_change_ratio_pct"))
            if pct is None:
                continue
            rows.append({
                "code": code,
                "name": name_map.get(code, code),
                "change_pct": pct,
                "turnover_yuan": parse_finite_float(item.get("turnover")),
            })

    if not rows:
        return None

    rows.sort(key=lambda r: r["change_pct"], reverse=True)
    if len(items) > max_catalog_codes:
        gaps.append(f"hithink板块降级仅采样前{max_catalog_codes}/{len(items)}个行业指数")
    return {
        "industry": {
            "top": rows[:8],
            "bottom": list(reversed(rows[-5:])) if len(rows) >= 5 else [],
            "count": len(rows),
        },
        "concept": {"top": [], "bottom": [], "count": 0},
        "rotation": None,
        "mainline_breadth_ratio": None,
        "mainline_breadth_status": "unverified",
    }


def collect_sectors_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    sector_heatmap_url: str | None = None,
    heatmap_timeout: float = DEFAULT_SECTOR_HEATMAP_TIMEOUT,
    rotation_timeout: float | None = None,
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    trade_date: str | None = None,
    slot: str | None = None,
    mode: str = "breadth",
    prev_trade_date: str | None = None,
) -> dict[str, Any]:
    """Prefer local sector-heatmap (concurrent boards+matrix); degrade to hithink index catalog + snapshot."""
    gaps: list[str] = []
    target_date = trade_date or dt.datetime.now(SHANGHAI).date().isoformat()
    base_url = sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
    try:
        sectors = _collect_sectors_from_heatmap(
            http_get,
            base_url,
            timeout=heatmap_timeout,
            rotation_timeout=rotation_timeout,
            trade_date=target_date,
            slot=slot,
            mode=mode,
            prev_trade_date=prev_trade_date,
            gaps=gaps,
        )
        return {
            "source": "sector-heatmap",
            "degraded": bool(gaps),
            "sectors": sectors,
            "gaps": gaps,
        }
    except Exception as exc:
        gaps.append(f"sector-heatmap不可达({base_url}): {_sanitize_gap_text(exc, max_len=100)}")

    try:
        sectors = _collect_sectors_from_hithink(hithink_call, gaps, timeout=hithink_timeout)
        if sectors:
            return {
                "source": "hithink-finance(index-catalog)",
                "degraded": True,
                "sectors": sectors,
                "gaps": gaps,
            }
        gaps.append("hithink板块降级返回空数据")
    except Exception as exc:
        gaps.append(f"hithink板块降级失败: {_sanitize_gap_text(exc, max_len=120)}")

    return {
        "source": "unavailable",
        "degraded": True,
        "sectors": None,
        "gaps": gaps,
    }


# ------------------------------------------------------------------ Assembly

def evaluate_hard_flags(
    breadth: dict[str, Any] | None,
    pools: dict[str, Any] | None,
    *,
    mode: str = "breadth",
    slot: str | None = None,
    previous_2plus_pool_verified: bool | None = None,
    promotion_2plus_rate: float | None = None,
) -> dict[str, Any]:
    """Compute SOUL.md-aligned red-light booleans without inventing green lights.

    Red light fires ONLY on:
      * `red_breadth_hit`: down_ratio > 0.70 AND median_pct <= -1.0
      * `red_relay_hit`: non-provisional slot (14:40 / 15:00 / close) AND
        verified promotion_2plus_rate < 0.20 AND break_rate > 0.35

    Never triggers red light from `break_rate > 0.35` alone or during provisional morning slots.
    """
    down_ratio = (breadth or {}).get("down_ratio")
    median_pct = (breadth or {}).get("median_pct")
    break_rate = (pools or {}).get("break_rate")

    provisional = is_provisional_relay_slot(mode, slot)

    if promotion_2plus_rate is not None:
        p2_rate = parse_finite_float(promotion_2plus_rate)
        p2_status = "verified" if (previous_2plus_pool_verified is not False and p2_rate is not None) else "unverified"
    else:
        p2_rate = parse_finite_float((pools or {}).get("promotion_2plus_rate"))
        p2_status = str((pools or {}).get("promotion_2plus_status") or ("verified" if p2_rate is not None else "unverified"))
        if previous_2plus_pool_verified is False:
            p2_rate = None
            p2_status = "unverified"

    p1_rate = parse_finite_float((pools or {}).get("promotion_1to2_rate"))
    p1_status = str((pools or {}).get("promotion_1to2_status") or ("verified" if p1_rate is not None else "unverified"))

    red_breadth_hit = bool(
        down_ratio is not None
        and median_pct is not None
        and down_ratio > 0.70
        and median_pct <= -1.0
    )
    break_rate_gt_35 = bool(break_rate is not None and break_rate > 0.35)
    red_relay_hit = bool(
        (not provisional)
        and p2_status == "verified"
        and p2_rate is not None
        and p2_rate < 0.20
        and break_rate_gt_35
    )
    any_red = red_breadth_hit or red_relay_hit

    return {
        "red_breadth_hit": red_breadth_hit,
        "red_relay_hit": red_relay_hit,
        "break_rate_gt_35": break_rate_gt_35,
        "any_red_light_hit": any_red,
        "market_light": "red" if any_red else "yellow",
        "promotion_2plus_provisional": provisional,
        "promotion_2plus_status": p2_status,
        "promotion_2plus_rate": p2_rate if p2_status == "verified" else None,
        "promotion_1to2_status": p1_status,
        "promotion_1to2_rate": p1_rate if p1_status == "verified" else None,
    }


def _load_prior_regime_context(
    runtime_dir: str | Path | None,
    *,
    mode: str,
    trade_date: str,
    prev_trade_date: str | None,
) -> tuple[dict[str, Any] | None, str, str | None]:
    """Read-only loader for close-only `regime_context_*.json` with strict intraday anti-lookahead.

    In intraday (`mode == 'breadth'`) mode:
      * Strictly reads ONLY cached files with date <= prev_trade_date AND strictly < trade_date.
      * NEVER reads today's close regime_context, NEVER invokes DuckDB, `index history`, or `build_sector_panel.py`.
    In close (`mode == 'close'`) mode:
      * Expects today's `trade_date` cache; if only an earlier date exists, marks `loaded_stale` + gap.
    """
    is_intraday = str(mode or "").strip().lower() != "close"
    if is_intraday:
        max_date = prev_trade_date if (prev_trade_date and prev_trade_date < trade_date) else None
        return load_regime_context_cache(
            runtime_dir,
            max_date=max_date,
            strictly_before_date=trade_date,
            expected_date=max_date,
            require_close_only=True,
        )
    return load_regime_context_cache(
        runtime_dir,
        max_date=trade_date,
        expected_date=trade_date,
        require_close_only=True,
    )


def _compute_intraday_index_spreads(indices: list[dict[str, Any]]) -> dict[str, float | None]:
    """Compute zero-extra-network intraday broad-index change spreads (in percentage points)."""
    pct_by_code = {
        str(row.get("code") or ""): parse_finite_float(row.get("change_pct"))
        for row in indices
        if isinstance(row, dict)
    }
    hs300 = pct_by_code.get("000300.SH")
    gem = pct_by_code.get("399006.SZ")
    star50 = pct_by_code.get("000688.SH")
    bj50 = pct_by_code.get("899050.BJ")

    def _diff(lhs: float | None, rhs: float | None) -> float | None:
        if lhs is None or rhs is None:
            return None
        return round(lhs - rhs, 4)

    return {
        "gem_minus_hs300": _diff(gem, hs300),
        "star50_minus_hs300": _diff(star50, hs300),
        "bj50_minus_hs300": _diff(bj50, hs300),
    }


def _compute_realtime_extreme_panic_tag(
    breadth: dict[str, Any] | None,
    *,
    usable_as_baseline: bool,
) -> bool | None:
    if not usable_as_baseline or not isinstance(breadth, dict) or breadth.get("truncated") is True:
        return None
    down_ratio = parse_finite_float(breadth.get("down_ratio"))
    median_pct = parse_finite_float(breadth.get("median_pct"))
    valid_count = breadth.get("valid_count")
    le_minus_5 = breadth.get("le_minus_5")
    le_minus_5_ratio: float | None = None
    if (
        isinstance(valid_count, int)
        and not isinstance(valid_count, bool)
        and valid_count > 0
        and isinstance(le_minus_5, int)
        and not isinstance(le_minus_5, bool)
    ):
        le_minus_5_ratio = le_minus_5 / valid_count
    if down_ratio is None and median_pct is None and le_minus_5_ratio is None:
        return None
    return bool(
        (down_ratio is not None and down_ratio > BREADTH_THRESHOLDS_3Y["down_ratio"]["freeze_p90"])
        or (median_pct is not None and median_pct <= BREADTH_THRESHOLDS_3Y["median_pct"]["freeze_p10"])
        or (
            le_minus_5_ratio is not None
            and le_minus_5_ratio >= BREADTH_THRESHOLDS_3Y["le_minus_5_ratio"]["stampede_p93"]
        )
    )


def _build_regime_context_summary(
    cached_regime: dict[str, Any] | None,
    *,
    cache_status: str,
    mode: str,
    breadth: dict[str, Any] | None,
    usable_as_baseline: bool,
    indices: list[dict[str, Any]],
) -> dict[str, Any]:
    """Assemble orthogonal intraday/close regime context summary without violating session boundaries."""
    is_intraday = str(mode or "").strip().lower() != "close"
    volume_baseline_session = "close_only_not_applied_intraday" if is_intraday else "close_only"
    panic_basis = "close_only_reference" if is_intraday else "close_only"
    intraday_spreads = _compute_intraday_index_spreads(indices)
    extreme_panic_tag = _compute_realtime_extreme_panic_tag(
        breadth,
        usable_as_baseline=usable_as_baseline,
    )

    if not isinstance(cached_regime, dict):
        return {
            "regime_context_status": "missing_cache",
            "style_as_of": None,
            "volume_baseline_session": volume_baseline_session,
            "extreme_panic_threshold_basis": panic_basis,
            "personal_style_fit": "unverified",
            "size_axis": None,
            "growth_dividend_axis": None,
            "microcap_risk": None,
            "intraday_index_spreads_pct": intraday_spreads,
            "market_tags": {
                "extreme_panic_tag": extreme_panic_tag,
                "personal_style_fit": "unverified",
                "microcap_stampede_risk": None,
            },
        }

    style = cached_regime.get("style_regime") if isinstance(cached_regime.get("style_regime"), dict) else {}
    tags = cached_regime.get("market_tags") if isinstance(cached_regime.get("market_tags"), dict) else {}
    personal_style_fit = str(style.get("personal_style_fit") or "unverified")
    size_state = (style.get("size_axis") or {}).get("state") if isinstance(style.get("size_axis"), dict) else None
    gd_state = (
        (style.get("growth_dividend_axis") or {}).get("state")
        if isinstance(style.get("growth_dividend_axis"), dict)
        else None
    )
    micro_state = (style.get("microcap_risk") or {}).get("state") if isinstance(style.get("microcap_risk"), dict) else None
    micro_risk_flag = tags.get("microcap_stampede_risk")
    if not isinstance(micro_risk_flag, bool):
        micro_risk_flag = (micro_state == "microcap_stampede_risk") if isinstance(micro_state, str) else None

    return {
        "regime_context_status": cache_status,
        "style_as_of": str(cached_regime.get("as_of_trade_date") or "")[:10] or None,
        "volume_baseline_session": volume_baseline_session,
        "extreme_panic_threshold_basis": panic_basis,
        "personal_style_fit": personal_style_fit,
        "size_axis": size_state,
        "growth_dividend_axis": gd_state,
        "microcap_risk": micro_state,
        "intraday_index_spreads_pct": intraday_spreads,
        "market_tags": {
            "extreme_panic_tag": extreme_panic_tag,
            "personal_style_fit": personal_style_fit,
            "microcap_stampede_risk": micro_risk_flag,
        },
    }


def _resolve_prev_trade_date(
    trade_date: str,
    *,
    explicit_prev: str | None,
    runtime_dir: str | Path | None,
) -> tuple[str | None, str | None]:
    if explicit_prev:
        return dt.date.fromisoformat(explicit_prev.strip()).isoformat(), None
    if runtime_dir is None:
        return None, None
    try:
        code, info = check_trading_day(trade_date, runtime_dir=runtime_dir, allow_refresh=False)
        prev = info.get("prev_trade_date")
        if isinstance(prev, str) and prev:
            return prev, None
        reason = info.get("reason") or f"calendar_code={code}"
        return None, f"本地交易日历未解析出上一交易日({trade_date}): {_sanitize_gap_text(reason, max_len=80)}"
    except Exception as exc:
        return None, f"本地交易日历解析上一交易日异常({trade_date}): {_sanitize_gap_text(exc, max_len=80)}"


def collect_public_market(
    *,
    mode: str = "breadth",
    slot: str | None = None,
    trade_date: str | None = None,
    prev_trade_date: str | None = None,
    runtime_dir: str | Path | None = None,
    hithink_call: Callable[..., dict[str, Any]] | None = None,
    http_get: Callable[..., str] | None = None,
    sector_heatmap_url: str | None = None,
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
    heatmap_timeout: float = DEFAULT_SECTOR_HEATMAP_TIMEOUT,
    rotation_timeout: float | None = None,
    now: dt.datetime | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Collect full public market snapshot concurrently across 4 independent legs."""
    ht_fn = hithink_call or _default_hithink_call
    net_fn = http_get or _default_http_get
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    effective_slot = slot or current.strftime("%H:%M")
    target_trade_date = (
        dt.date.fromisoformat(trade_date.strip()).isoformat()
        if trade_date is not None
        else current.date().isoformat()
    )
    resolved_prev_date, prev_date_gap = _resolve_prev_trade_date(
        target_trade_date,
        explicit_prev=prev_trade_date,
        runtime_dir=runtime_dir,
    )
    # Anti-lookahead guard: only persist today's close limit-up pool in close mode or >= 15:00 slot.
    slot_mins = _parse_slot_minutes(effective_slot)
    persist_today_close = bool(
        runtime_dir is not None
        and (mode == "close" or (slot_mins is not None and slot_mins >= 15 * 60))
    )

    with ThreadPoolExecutor(max_workers=4) as pool:
        fut_breadth = pool.submit(
            collect_breadth_leg,
            hithink_call=ht_fn,
            http_get=net_fn,
            hithink_timeout=hithink_timeout,
            http_timeout=http_timeout,
            sleep_fn=sleep_fn,
        )
        fut_indices = pool.submit(
            collect_indices_leg,
            hithink_call=ht_fn,
            http_get=net_fn,
            hithink_timeout=hithink_timeout,
            http_timeout=http_timeout,
        )
        fut_pools = pool.submit(
            collect_pools_leg,
            hithink_call=ht_fn,
            hithink_timeout=hithink_timeout,
            trade_date=target_trade_date,
            prev_trade_date=resolved_prev_date,
            runtime_dir=runtime_dir,
            persist_today_close_cache=persist_today_close,
        )
        fut_sectors = pool.submit(
            collect_sectors_leg,
            hithink_call=ht_fn,
            http_get=net_fn,
            sector_heatmap_url=sector_heatmap_url,
            heatmap_timeout=heatmap_timeout,
            rotation_timeout=rotation_timeout,
            hithink_timeout=hithink_timeout,
            trade_date=target_trade_date,
            slot=effective_slot,
            mode=mode,
            prev_trade_date=resolved_prev_date,
        )

        breadth_res = fut_breadth.result()
        indices_res = fut_indices.result()
        pools_res = fut_pools.result()
        sectors_res = fut_sectors.result()

    breadth = breadth_res["breadth"]
    pools = pools_res["pools"]
    usable_as_baseline = bool(
        breadth is not None
        and breadth.get("valid_count", 0) >= 4000
        and not breadth.get("truncated", False)
    )
    cached_regime, regime_cache_status, regime_gap = _load_prior_regime_context(
        runtime_dir,
        mode=mode,
        trade_date=target_trade_date,
        prev_trade_date=resolved_prev_date,
    )
    regime_context_summary = _build_regime_context_summary(
        cached_regime,
        cache_status=regime_cache_status,
        mode=mode,
        breadth=breadth,
        usable_as_baseline=usable_as_baseline,
        indices=indices_res["indices"],
    )

    gaps = [
        *([prev_date_gap] if prev_date_gap else []),
        *([regime_gap] if regime_gap else []),
        *breadth_res["gaps"],
        *indices_res["gaps"],
        *pools_res["gaps"],
        *sectors_res["gaps"],
    ]
    source_chain = {
        "breadth": breadth_res["source"],
        "indices": indices_res["source"],
        "pools": pools_res["source"],
        "sectors": sectors_res["source"],
    }
    prev_ex_lu = pools_res.get("_prev_ex_lu")
    pct_by_code = breadth_res.get("_pct_by_code") or {}
    if isinstance(pools, dict):
        yday_stats = compute_yesterday_limit_up_median(prev_ex_lu, pct_by_code)
        pools.update(yday_stats)

    flags = evaluate_hard_flags(breadth, pools, mode=mode, slot=effective_slot)

    return {
        "schema_version": 1,
        "privacy_scope": "public_market_only",
        "mode": mode,
        "slot": effective_slot,
        "trade_date": target_trade_date,
        "prev_trade_date": resolved_prev_date,
        "captured_at": current.isoformat(timespec="seconds"),
        "source_chain": source_chain,
        "scope": breadth_res["scope"],
        "degraded": any(
            leg["degraded"] for leg in (breadth_res, indices_res, pools_res, sectors_res)
        ),
        "usable_as_baseline": usable_as_baseline,
        "breadth": breadth,
        "indices": indices_res["indices"],
        "pools": pools,
        "sectors": sectors_res["sectors"],
        "flags": flags,
        "market_tags": regime_context_summary["market_tags"],
        "regime_context_summary": regime_context_summary,
        "gaps": gaps,
        "disclaimer": "仅供理论学习和理论练习使用，不构成投资建议",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Public A-share intraday market collector")
    parser.add_argument("--mode", choices=("breadth", "close"), default="breadth")
    parser.add_argument("--slot", default=None, help="Slot label such as 09:26, 10:30, 11:30, 14:40, 15:00")
    parser.add_argument(
        "--trade-date",
        default=None,
        help="Target trade date YYYY-MM-DD in Asia/Shanghai (default: current CST date)",
    )
    parser.add_argument(
        "--prev-trade-date",
        default=None,
        help="Previous trading date YYYY-MM-DD for T-1 limit-up pool promotion metrics",
    )
    parser.add_argument("--runtime-dir", default=None, help="Override runtime dir for pools/calendar cache")
    parser.add_argument("--sector-heatmap-url", default=None, help="Override loopback sector-heatmap base URL")
    parser.add_argument("--hithink-timeout", type=float, default=DEFAULT_HITHINK_TIMEOUT)
    parser.add_argument("--heatmap-timeout", type=float, default=DEFAULT_SECTOR_HEATMAP_TIMEOUT)
    parser.add_argument("--rotation-timeout", type=float, default=DEFAULT_SECTOR_ROTATION_TIMEOUT)
    args = parser.parse_args(argv)

    resolved_dir = resolve_runtime_dir(args.runtime_dir)
    snapshot = collect_public_market(
        mode=args.mode,
        slot=args.slot,
        trade_date=args.trade_date,
        prev_trade_date=args.prev_trade_date,
        runtime_dir=resolved_dir,
        sector_heatmap_url=args.sector_heatmap_url,
        hithink_timeout=args.hithink_timeout,
        heatmap_timeout=args.heatmap_timeout,
        rotation_timeout=args.rotation_timeout,
    )
    print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
