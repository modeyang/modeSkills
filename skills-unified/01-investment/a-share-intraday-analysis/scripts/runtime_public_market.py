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
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLI = "hithink-finance"
DEFAULT_HITHINK_TIMEOUT = 18.0
DEFAULT_HTTP_TIMEOUT = 6.0
DEFAULT_SECTOR_HEATMAP_TIMEOUT = 4.0
DEFAULT_SECTOR_HEATMAP_URL = "http://127.0.0.1:18975"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
UA_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://quote.eastmoney.com/",
}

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
INDEX_ORDER = {code: idx for idx, (code, _, _) in enumerate(CORE_INDICES)}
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


def _default_hithink_call(args: list[str], timeout: float = DEFAULT_HITHINK_TIMEOUT) -> dict[str, Any]:
    completed = subprocess.run(
        [CLI, *args, "--format", "json"],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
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
        if added == 0 or len(batch) < min(page_size, 1):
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
) -> dict[str, Any] | None:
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
                return None
            pairs = [(row.get("f3"), row.get("f6")) for row in ordered_rows]
            stats = compute_breadth_stats(pairs, raw_count=len(ordered_rows))
            stats["total"] = reported_total if reported_total is not None else len(ordered_rows)
            stats["returned"] = len(ordered_rows)
            stats["truncated"] = reported_total is not None and len(ordered_rows) < reported_total
            return stats
        except Exception as exc:
            if attempt == 1:
                gaps.append(f"东财宽度备源失败(2次): {str(exc)[:120]}")
            elif sleep_fn:
                sleep_fn(0.5)
    return None


def _fetch_tencent_breadth(
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any] | None:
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
        gaps.append(f"腾讯rank宽度备源失败: {str(exc)[:120]}（已去重取得{len(ordered_rows)}条）")

    if not ordered_rows:
        return None

    pairs: list[tuple[float | None, float | None]] = []
    for row in ordered_rows:
        pct = parse_finite_float(row.get("zdf"))
        amt_wan = parse_finite_float(row.get("turnover"))
        amt_yuan = amt_wan * 10000.0 if amt_wan is not None else None
        pairs.append((pct, amt_yuan))

    stats = compute_breadth_stats(pairs, raw_count=len(ordered_rows))
    stats["total"] = reported_total if reported_total is not None else len(ordered_rows)
    stats["returned"] = len(ordered_rows)
    stats["truncated"] = reported_total is not None and len(ordered_rows) < reported_total
    return stats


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
        stats, _, _ = _fetch_hithink_breadth(hithink_call, gaps, timeout=hithink_timeout)
        if stats and stats["valid_count"] > 0:
            return {
                "source": "hithink-finance",
                "scope": "hithink全市场A股快照样本",
                "degraded": bool(stats.get("truncated")),
                "breadth": stats,
                "gaps": gaps,
            }
        gaps.append("hithink全市场快照返回空有效样本")
    except Exception as exc:
        gaps.append(f"hithink全市场快照失败: {str(exc)[:120]}")

    em_stats = _fetch_eastmoney_breadth(http_get, gaps, timeout=http_timeout, sleep_fn=sleep_fn)
    best_stats = em_stats
    best_source = "eastmoney_clist"
    best_scope = "东财全A含ST（与ex-ST口径不可直接对比）"

    if not em_stats or em_stats["valid_count"] < 4000:
        tx_stats = _fetch_tencent_breadth(http_get, gaps, timeout=http_timeout, sleep_fn=sleep_fn)
        if tx_stats and (not best_stats or tx_stats["valid_count"] > best_stats["valid_count"]):
            best_stats = tx_stats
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
        }

    gaps.append("全市场宽度三腿全部不可用")
    return {
        "source": "unavailable",
        "scope": "unavailable",
        "degraded": True,
        "breadth": None,
        "gaps": gaps,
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
        gaps.append(f"hithink指数失败: {str(exc)[:120]}")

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
        gaps.append(f"腾讯指数备源失败: {str(exc)[:120]}")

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
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    """Paginate through special limit-up/limit-down/limit-break pool (--size 200 --page N)."""
    by_code: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    reported_total: int | None = None
    total_pages: int | None = None

    for page in range(1, MAX_POOL_PAGES + 1):
        data = hithink_call(
            ["special", pool_subcommand, "--size", "200", "--page", str(page)],
            timeout=timeout,
        )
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


def collect_pools_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> dict[str, Any]:
    """Collect limit-up, limit-down, and limit-break pools and board height distribution."""
    gaps: list[str] = []
    results: dict[str, list[dict[str, Any]] | None] = {
        "limit_up": None,
        "limit_down": None,
        "limit_break": None,
    }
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
            if truncated:
                gaps.append(f"{subcmd}分页截断: returned={len(rows)} < total={reported_total}")
        except Exception as exc:
            gaps.append(f"hithink {subcmd}失败: {str(exc)[:120]}")

    lu_rows = results["limit_up"]
    ld_rows = results["limit_down"]
    lb_rows = results["limit_break"]

    lu_count = len(lu_rows) if lu_rows is not None else None
    ld_count = len(ld_rows) if ld_rows is not None else None
    lb_count = len(lb_rows) if lb_rows is not None else None

    break_rate: float | None = None
    if lu_count is not None and lb_count is not None:
        denom = lu_count + lb_count
        break_rate = round(lb_count / denom, 6) if denom > 0 else 0.0

    boards: dict[str, int] = {}
    max_board: int | None = None
    if lu_rows is not None:
        counts: dict[int, int] = {}
        for row in lu_rows:
            raw_cnt = row.get("continue_day_cnt")
            if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool) and raw_cnt >= 1:
                counts[raw_cnt] = counts.get(raw_cnt, 0) + 1
        boards = {str(k): counts[k] for k in sorted(counts)}
        max_board = max(counts) if counts else 0

    any_ok = any(v is not None for v in (lu_count, ld_count, lb_count))
    all_ok = all(v is not None for v in (lu_count, ld_count, lb_count))
    return {
        "source": "hithink-finance" if any_ok else "unavailable",
        "degraded": not all_ok or bool(gaps),
        "pools": {
            "limit_up_count": lu_count,
            "limit_down_count": ld_count,
            "limit_break_count": lb_count,
            "break_rate": break_rate,
            "boards": boards,
            "max_board": max_board,
        },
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
    r"\b(?:account|account_id|quantity|cost|market_value|pnl|profit|liability|"
    r"broker|raw|cash|position_id|hold_rate|hold_profit|rzrqFundKey|fund_key)\b",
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


def _validate_rotation_summary(
    rot_payload: Any,
    *,
    trade_date: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """Enforce strict freshness & trade-date gate on /api/rotation/summary payload."""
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
    for field_name, ts_val in ts_candidates:
        obs_date, err = _parse_shanghai_date(ts_val)
        if err is not None:
            invalid_fields.append(f"{field_name}格式无效")
        elif obs_date is not None:
            observed_dates.append((field_name, obs_date))
            if obs_date < trade_date:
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

    summary = rot_payload.get("summary") if isinstance(rot_payload.get("summary"), dict) else {}
    return (
        {
            "snapshot_id": rot_payload.get("snapshot_id"),
            "snapshot_time": rot_payload.get("snapshot_time"),
            "provider_observed_at": rot_payload.get("provider_observed_at"),
            "stale": False,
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
    trade_date: str | None = None,
    gaps: list[str] | None = None,
) -> dict[str, Any]:
    base = base_url.rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in LOOPBACK_HOSTS:
        raise RuntimeError(f"sector-heatmap base_url must be loopback: {base}")

    target_date = trade_date or dt.datetime.now(SHANGHAI).date().isoformat()
    gap_sink = gaps if gaps is not None else []

    ind_payload = _http_json(f"{base}/api/boards?kind=industry", http_get, timeout=timeout)
    con_payload = _http_json(f"{base}/api/boards?kind=concept", http_get, timeout=timeout)
    rotation_summary: dict[str, Any] | None = None
    try:
        rot_payload = _http_json(
            f"{base}/api/rotation/summary?universe=industry&window=5&view=summary",
            http_get,
            timeout=timeout,
        )
    except Exception as exc:
        gap_sink.append(
            f"sector-heatmap轮动摘要获取失败(目标交易日={target_date}): "
            f"{_sanitize_gap_text(exc, max_len=100)}"
        )
    else:
        rotation_summary, rot_gap = _validate_rotation_summary(
            rot_payload,
            trade_date=target_date,
        )
        if rot_gap:
            gap_sink.append(rot_gap)

    return {
        "industry": _summarize_heatmap_boards(ind_payload),
        "concept": _summarize_heatmap_boards(con_payload),
        "rotation": rotation_summary,
    }


def _collect_sectors_from_hithink(
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
    max_catalog_codes: int = 200,
) -> dict[str, Any] | None:
    """Fallback sector leg: dynamically fetch index catalog + index snapshot (no hardcoded list)."""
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
    }


def collect_sectors_leg(
    *,
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    sector_heatmap_url: str | None = None,
    heatmap_timeout: float = DEFAULT_SECTOR_HEATMAP_TIMEOUT,
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    trade_date: str | None = None,
) -> dict[str, Any]:
    """Prefer local sector-heatmap (4s timeout); degrade to hithink index catalog + snapshot."""
    gaps: list[str] = []
    target_date = trade_date or dt.datetime.now(SHANGHAI).date().isoformat()
    base_url = sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
    try:
        sectors = _collect_sectors_from_heatmap(
            http_get,
            base_url,
            timeout=heatmap_timeout,
            trade_date=target_date,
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
        gaps.append(f"hithink板块降级失败: {str(exc)[:120]}")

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
    previous_2plus_pool_verified: bool = False,
    promotion_2plus_rate: float | None = None,
) -> dict[str, Any]:
    """Compute objective red-light booleans without inventing green lights or promotion rates."""
    down_ratio = (breadth or {}).get("down_ratio")
    median_pct = (breadth or {}).get("median_pct")
    break_rate = (pools or {}).get("break_rate")

    red_breadth_hit = bool(
        down_ratio is not None
        and median_pct is not None
        and down_ratio > 0.70
        and median_pct <= -1.0
    )
    red_break_hit = bool(break_rate is not None and break_rate > 0.35)

    flags: dict[str, Any] = {
        "red_breadth_hit": red_breadth_hit,
        "red_break_hit": red_break_hit,
        "any_red_light_hit": red_breadth_hit or red_break_hit,
        "promotion_2plus_status": "verified" if (previous_2plus_pool_verified and promotion_2plus_rate is not None) else "unverified",
        "promotion_2plus_rate": promotion_2plus_rate if (previous_2plus_pool_verified and promotion_2plus_rate is not None) else None,
    }
    return flags


def collect_public_market(
    *,
    mode: str = "breadth",
    slot: str | None = None,
    trade_date: str | None = None,
    hithink_call: Callable[..., dict[str, Any]] | None = None,
    http_get: Callable[..., str] | None = None,
    sector_heatmap_url: str | None = None,
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
    heatmap_timeout: float = DEFAULT_SECTOR_HEATMAP_TIMEOUT,
    now: dt.datetime | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Collect full public market snapshot concurrently across 4 independent legs."""
    ht_fn = hithink_call or _default_hithink_call
    net_fn = http_get or _default_http_get
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    target_trade_date = (
        dt.date.fromisoformat(trade_date.strip()).isoformat()
        if trade_date is not None
        else current.date().isoformat()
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
        )
        fut_sectors = pool.submit(
            collect_sectors_leg,
            hithink_call=ht_fn,
            http_get=net_fn,
            sector_heatmap_url=sector_heatmap_url,
            heatmap_timeout=heatmap_timeout,
            hithink_timeout=hithink_timeout,
            trade_date=target_trade_date,
        )

        breadth_res = fut_breadth.result()
        indices_res = fut_indices.result()
        pools_res = fut_pools.result()
        sectors_res = fut_sectors.result()

    gaps = [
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
    breadth = breadth_res["breadth"]
    pools = pools_res["pools"]
    flags = evaluate_hard_flags(breadth, pools)
    usable_as_baseline = bool(
        breadth is not None
        and breadth.get("valid_count", 0) >= 4000
        and not breadth.get("truncated", False)
    )

    return {
        "schema_version": 1,
        "privacy_scope": "public_market_only",
        "mode": mode,
        "slot": slot or current.strftime("%H:%M"),
        "trade_date": target_trade_date,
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
        "gaps": gaps,
        "disclaimer": "仅供理论学习和理论练习使用，不构成投资建议",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Public A-share intraday market collector")
    parser.add_argument("--mode", choices=("breadth", "close"), default="breadth")
    parser.add_argument("--slot", default=None, help="Slot label such as 10:30, 11:30, 14:40, 15:05")
    parser.add_argument(
        "--trade-date",
        default=None,
        help="Target trade date YYYY-MM-DD in Asia/Shanghai (default: current CST date)",
    )
    parser.add_argument("--sector-heatmap-url", default=None, help="Override loopback sector-heatmap base URL")
    parser.add_argument("--hithink-timeout", type=float, default=DEFAULT_HITHINK_TIMEOUT)
    args = parser.parse_args(argv)

    snapshot = collect_public_market(
        mode=args.mode,
        slot=args.slot,
        trade_date=args.trade_date,
        sector_heatmap_url=args.sector_heatmap_url,
        hithink_timeout=args.hithink_timeout,
    )
    print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
