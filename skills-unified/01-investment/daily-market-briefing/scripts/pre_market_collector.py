#!/usr/bin/env python3
"""Deterministic, self-contained A-share pre-market skeleton collector.

Pure Python 3 standard library. Physically isolated from private portfolio data:
never imports, opens, or accepts paths to portfolio.sqlite, never reads
review.md / signals/, never emits executive_summary.kpis (delegated to
pre_market_renderer.py automatic 4-card derivation), and never bare-imports
sibling skills via sys.path (invokes sibling scripts strictly via subprocess).

Four independent data legs:
  Leg 1 (Calendar):    subprocess runtime_calendar.py --check-today --date <date>
                       with fallback derivation from calendar_<year>.json.
  Leg 2 (A-share):     strictly SERIAL hithink-finance CLI calls (preventing local
                       DuckDB file lock contention): 6 core indices (Tencent fallback),
                       full-A breadth + median_pct, full industry (320) & cn_concept (390)
                       rankings (100/batch), and 2-day matched limit-up/down/break pools
                       with overlap red-line and strict intersection 2+ promotion rate.
  Leg 3 (Overseas):    3-source cross-asset feed:
                       - Tencent qt.gtimg.cn (US indices, tech/semi, China ADR) with
                         stale/lagging US-date filtering
                       - Yahoo Chart API (indices/futures/rates only, serial + 0.25s delay,
                         ^TNX in bp, Monday electronic-session contamination guard)
                       - Eastmoney push2 (HSI/HSTECH/N225/FTSE/GDAXI, CN00Y, USDCNH)
  Leg 4 (FinAgent):    subprocess finagent_overnight_export.py (graceful degradation
                       when absent or ok=false; never reads evidence.portfolio).

Validates the resulting skeleton via schema.validate_pre_market_data() before
writing output.
"""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import json
import math
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time
from typing import Any, Callable
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from schema import validate_pre_market_data  # noqa: E402

SHANGHAI = ZoneInfo("Asia/Shanghai")
NEW_YORK = ZoneInfo("America/New_York")

CLI_HITHINK = "hithink-finance"
DEFAULT_HITHINK_TIMEOUT = 20.0
DEFAULT_HTTP_TIMEOUT = 8.0
DEFAULT_YAHOO_INTERVAL = 0.25
DEFAULT_SUBPROCESS_TIMEOUT = 15.0

DEFAULT_CALENDAR_SCRIPT = (
    Path.home()
    / ".agents/skills/a-share-intraday-analysis/scripts/runtime_calendar.py"
)
DEFAULT_CALENDAR_CACHE_DIR = Path.home() / ".local/share/modebot-intraday"
DEFAULT_FINAGENT_SCRIPT = (
    Path.home()
    / ".agents/skills/finagent-monitor/scripts/finagent_overnight_export.py"
)

INTRADAY_CUTOFF_TIME = dt.time(9, 15)
MAX_HITHINK_BREADTH_PAGES = 20
MAX_POOL_PAGES = 25
HITHINK_INDEX_BATCH_SIZE = 100
US_STALE_MAX_DAYS = 7

UA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
}

CORE_INDICES: tuple[tuple[str, str, str], ...] = (
    ("000001.SH", "上证指数", "sh000001"),
    ("399001.SZ", "深证成指", "sz399001"),
    ("399006.SZ", "创业板指", "sz399006"),
    ("000688.SH", "科创50", "sh000688"),
    ("000300.SH", "沪深300", "sh000300"),
    ("899050.BJ", "北证50", "bj899050"),
)
CORE_INDEX_NAMES = {code: name for code, name, _ in CORE_INDICES}
CORE_INDEX_BY_TX = {tx: code for code, _, tx in CORE_INDICES}

# Overseas Tencent US quotes: (tx_symbol, bucket, display_name, is_index)
TENCENT_US_SPECS: tuple[tuple[str, str, str, bool], ...] = (
    ("usDJI", "us_indices", "道琼斯", True),
    ("usINX", "us_indices", "标普500", True),
    ("usIXIC", "us_indices", "纳斯达克", True),
    ("usNVDA", "tech_semi", "英伟达", False),
    ("usTSM", "tech_semi", "台积电", False),
    ("usAMD", "tech_semi", "AMD", False),
    ("usAVGO", "tech_semi", "博通", False),
    ("usMU", "tech_semi", "美光", False),
    ("usAAPL", "tech_semi", "苹果", False),
    ("usMSFT", "tech_semi", "微软", False),
    ("usTSLA", "tech_semi", "特斯拉", False),
    ("usKWEB", "china_adr_global", "中概互联ETF", False),
    ("usBABA", "china_adr_global", "阿里巴巴", False),
    ("usPDD", "china_adr_global", "拼多多", False),
)

# Yahoo Chart API: indices / futures / rates ONLY (never US individual stocks)
# (symbol, bucket, display_name, kind) where kind in {"index", "rate_bp", "future"}
YAHOO_SPECS: tuple[tuple[str, str, str, str], ...] = (
    ("^SOX", "us_indices", "费城半导体", "index"),
    ("^VIX", "tech_semi", "VIX波动率", "index"),
    ("^TNX", "commodities_fx", "美债10Y收益率", "rate_bp"),
    ("DX-Y.NYB", "commodities_fx", "美元指数", "index"),
    ("GC=F", "commodities_fx", "COMEX黄金", "future"),
    ("CL=F", "commodities_fx", "WTI原油", "future"),
    ("BZ=F", "commodities_fx", "布伦特原油", "future"),
)

# Eastmoney push2 global indices, A50 continuous futures, and USDCNH
# (secid, code, bucket, display_name, unit_hint)
EASTMONEY_SPECS: tuple[tuple[str, str, str, str, str], ...] = (
    ("100.HSI", "HSI", "china_adr_global", "恒生指数", "index"),
    ("124.HSTECH", "HSTECH", "china_adr_global", "恒生科技", "index"),
    ("100.N225", "N225", "china_adr_global", "日经225", "index"),
    ("100.FTSE", "FTSE", "china_adr_global", "英国富时100", "index"),
    ("100.GDAXI", "GDAXI", "china_adr_global", "德国DAX30", "index"),
    ("104.CN00Y", "CN00Y", "commodities_fx", "富时A50连续", "future"),
    ("133.USDCNH", "USDCNH", "commodities_fx", "离岸人民币", "fx"),
)

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")
_TX_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def parse_finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, str):
        s = val.strip()
        if not s or s in ("-", "--", "N/A", "null", "None"):
            return None
        val = s
    try:
        parsed = float(val)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def normalize_iso_date(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    m = _ISO_DATE_RE.match(s)
    if m:
        iso = s
    else:
        m2 = _COMPACT_DATE_RE.match(s)
        if not m2:
            return None
        iso = f"{m2.group(1)}-{m2.group(2)}-{m2.group(3)}"
    try:
        dt.date.fromisoformat(iso)
    except ValueError:
        return None
    return iso


def date_to_shanghai_midnight_ms(iso_date: str) -> int:
    day = dt.date.fromisoformat(iso_date)
    midnight = dt.datetime(day.year, day.month, day.day, 0, 0, 0, tzinfo=SHANGHAI)
    return int(midnight.timestamp() * 1000)


def _default_subprocess_runner(
    argv: list[str],
    timeout: float,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout)


def _default_hithink_call(
    args: list[str],
    timeout: float = DEFAULT_HITHINK_TIMEOUT,
) -> dict[str, Any]:
    completed = subprocess.run(
        [CLI_HITHINK, *args, "--format", "json"],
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


def _default_http_get(
    url: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    encoding: str = "utf-8",
    headers: dict[str, str] | None = None,
) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https":
        raise RuntimeError(f"only https URLs are permitted: {parsed.scheme}")
    req_headers = dict(UA_HEADERS)
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode(encoding, errors="replace")


# ==============================================================================
# Leg 1: Trading Calendar (subprocess + calendar_<year>.json fallback)
# ==============================================================================

def _load_calendar_dates_from_cache(
    year: int,
    cache_paths: list[Path],
) -> list[str]:
    found: set[str] = set()
    for p in cache_paths:
        if not p.is_file():
            continue
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(obj, dict):
            continue
        for field in (
            "rolling_dates_iso",
            "rolling_dates_compact",
            "dates_iso",
            "dates_compact",
            "dates",
        ):
            vals = obj.get(field)
            if isinstance(vals, list):
                for item in vals:
                    iso = normalize_iso_date(item)
                    if iso:
                        found.add(iso)
    return sorted(found)


def _derive_prev_trade_dates(
    target_iso: str,
    sorted_dates: list[str],
) -> tuple[str | None, str | None]:
    earlier = [d for d in sorted_dates if d < target_iso]
    if not earlier:
        return None, None
    prev1 = earlier[-1]
    prev2 = earlier[-2] if len(earlier) >= 2 else None
    return prev1, prev2


def collect_calendar_leg(
    target_date: str,
    *,
    calendar_script: Path = DEFAULT_CALENDAR_SCRIPT,
    calendar_cache_dir: Path = DEFAULT_CALENDAR_CACHE_DIR,
    subprocess_runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    timeout: float = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Resolve is_trading_day, prev_trade_date, prev2_trade_date via runtime_calendar.py."""
    gaps: list[str] = []
    runner = subprocess_runner or _default_subprocess_runner
    target_year = int(target_date[:4])
    is_trading_day: bool | None = None
    prev_trade_date: str | None = None
    prev2_trade_date: str | None = None
    cache_paths: list[Path] = []
    source = "unavailable"

    if calendar_script.is_file():
        try:
            proc = runner(
                [sys.executable, str(calendar_script), "--check-today", "--date", target_date],
                timeout,
            )
            payload = json.loads(proc.stdout) if proc.stdout.strip() else None
            if isinstance(payload, dict) and payload.get("is_trading_day") is not None:
                is_trading_day = bool(payload["is_trading_day"])
                prev_trade_date = normalize_iso_date(payload.get("prev_trade_date"))
                prev2_trade_date = normalize_iso_date(payload.get("prev2_trade_date"))
                source = "runtime_calendar.py"
                if payload.get("cache_path"):
                    cp = Path(str(payload["cache_path"])).expanduser()
                    cache_paths.append(cp)
                    cache_paths.append(cp.parent / f"calendar_{target_year - 1}.json")
            else:
                gaps.append(
                    f"日历脚本未返回有效交易日判定(rc={proc.returncode})"
                )
        except Exception as exc:
            gaps.append(f"调用 runtime_calendar.py 失败: {str(exc)[:120]}")
    else:
        gaps.append(f"未找到日历脚本 {calendar_script}，尝试读取本地日历缓存")

    cache_paths.extend(
        [
            calendar_cache_dir / f"calendar_{target_year}.json",
            calendar_cache_dir / f"calendar_{target_year - 1}.json",
        ]
    )
    # Deduplicate preserving order
    unique_paths: list[Path] = []
    seen_p: set[Path] = set()
    for p in cache_paths:
        if p not in seen_p:
            seen_p.add(p)
            unique_paths.append(p)

    if is_trading_day is None or prev_trade_date is None or prev2_trade_date is None:
        cached_dates = _load_calendar_dates_from_cache(target_year, unique_paths)
        if cached_dates:
            if is_trading_day is None:
                is_trading_day = target_date in set(cached_dates)
                source = "calendar_cache_json"
            c_prev1, c_prev2 = _derive_prev_trade_dates(target_date, cached_dates)
            if prev_trade_date is None:
                prev_trade_date = c_prev1
            if prev2_trade_date is None:
                prev2_trade_date = c_prev2
        else:
            gaps.append(f"本地日历缓存不可用，无法推算 {target_date} 的前两交易日")

    if is_trading_day is None:
        # Conservative weekday fallback with explicit gap
        wd = dt.date.fromisoformat(target_date).weekday()
        is_trading_day = wd < 5
        gaps.append("日历源不可用，暂按自然工作日推算交易日状态（未核交易所休市表）")
        source = "weekday_fallback"

    if prev_trade_date is None:
        gaps.append("未能确定前一交易日 prev_trade_date")
    if prev2_trade_date is None:
        gaps.append("未能确定前前交易日 prev2_trade_date")

    return {
        "source": source,
        "date": target_date,
        "is_trading_day": is_trading_day,
        "prev_trade_date": prev_trade_date,
        "prev2_trade_date": prev2_trade_date,
        "gaps": gaps,
    }


# ==============================================================================
# Leg 2: A-share Structure & 2-Day Matched Pools (Strictly Serial hithink)
# ==============================================================================

def _parse_tencent_ashare_indices(raw_text: str) -> list[dict[str, Any]]:
    by_code: dict[str, dict[str, Any]] = {}
    for line in raw_text.splitlines():
        if '"' not in line:
            continue
        prefix = line.split("=", 1)[0].strip()
        tx_key = prefix[2:] if prefix.startswith("v_") else ""
        code = CORE_INDEX_BY_TX.get(tx_key)
        if not code:
            continue
        fields = line.split('"')[1].split("~")
        if len(fields) < 35:
            continue
        close_px = parse_finite_float(fields[3])
        pct = parse_finite_float(fields[32])
        if close_px is None or pct is None:
            continue
        amt_wan = parse_finite_float(fields[37]) if len(fields) > 37 else None
        entry: dict[str, Any] = {
            "name": CORE_INDEX_NAMES[code],
            "close": round(close_px, 2),
            "pct": round(pct, 2),
        }
        if amt_wan is not None:
            entry["amount_yi"] = round(amt_wan / 10000.0, 2)
        by_code[code] = entry
    return [by_code[code] for code, _, _ in CORE_INDICES if code in by_code]


def _collect_core_indices(
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    hithink_timeout: float,
    http_timeout: float,
) -> tuple[list[dict[str, Any]], str]:
    codes_arg = ",".join(code for code, _, _ in CORE_INDICES)
    try:
        data = hithink_call(
            ["index", "snapshot", "--thscodes", codes_arg],
            timeout=hithink_timeout,
        )
        items = data.get("item") if isinstance(data, dict) else None
        if isinstance(items, list) and items:
            by_code: dict[str, dict[str, Any]] = {}
            for row in items:
                if not isinstance(row, dict):
                    continue
                code = str(row.get("thscode") or "")
                if code not in CORE_INDEX_NAMES:
                    continue
                close_px = parse_finite_float(row.get("last_price"))
                pct = parse_finite_float(row.get("price_change_ratio_pct"))
                if close_px is None or pct is None:
                    continue
                entry: dict[str, Any] = {
                    "name": CORE_INDEX_NAMES[code],
                    "close": round(close_px, 2),
                    "pct": round(pct, 2),
                }
                turnover = parse_finite_float(row.get("turnover"))
                if turnover is not None and turnover >= 0:
                    entry["amount_yi"] = round(turnover / 1e8, 2)
                by_code[code] = entry
            ordered = [by_code[c] for c, _, _ in CORE_INDICES if c in by_code]
            if ordered:
                missing = [CORE_INDEX_NAMES[c] for c, _, _ in CORE_INDICES if c not in by_code]
                if missing:
                    gaps.append(f"hithink核心指数缺失: {'、'.join(missing)}")
                return ordered, "hithink-finance"
        gaps.append("hithink核心指数返回空列表，降级腾讯行情")
    except Exception as exc:
        gaps.append(f"hithink核心指数失败({str(exc)[:100]})，降级腾讯行情")

    try:
        tx_codes = ",".join(tx for _, _, tx in CORE_INDICES)
        raw = http_get(
            f"https://qt.gtimg.cn/q={tx_codes}",
            timeout=http_timeout,
            encoding="gbk",
        )
        ordered = _parse_tencent_ashare_indices(raw)
        if ordered:
            return ordered, "tencent_qt"
        gaps.append("腾讯核心指数降级返回空列表")
    except Exception as exc:
        gaps.append(f"腾讯核心指数降级失败: {str(exc)[:100]}")
    return [], "unavailable"


def _collect_full_breadth(
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    hithink_timeout: float,
    page_size: int = 6000,
) -> dict[str, Any] | None:
    by_code: dict[str, dict[str, Any]] = {}
    ordered_rows: list[dict[str, Any]] = []
    offset = 0
    reported_total: int | None = None

    try:
        for _ in range(MAX_HITHINK_BREADTH_PAGES):
            data = hithink_call(
                ["market", "snapshot", "--limit", str(page_size), "--offset", str(offset)],
                timeout=hithink_timeout,
            )
            batch = data.get("item") if isinstance(data, dict) else None
            if not isinstance(batch, list):
                raise RuntimeError("market snapshot missing item list")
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
            if reported_total is None and len(batch) < page_size:
                break
    except Exception as exc:
        gaps.append(f"hithink全A宽度采集失败: {str(exc)[:120]}")
        return None

    if not ordered_rows:
        gaps.append("hithink全A宽度返回空样本")
        return None

    total_rows = len(ordered_rows)
    if reported_total is not None and total_rows < reported_total:
        gaps.append(f"hithink全A宽度截断: returned={total_rows} < total={reported_total}")

    valid_pcts: list[float] = []
    turnover_sum = 0.0
    turnover_valid = 0
    for row in ordered_rows:
        pct = parse_finite_float(row.get("price_change_ratio_pct"))
        if pct is not None:
            valid_pcts.append(pct)
        t = parse_finite_float(row.get("turnover"))
        if t is not None and t >= 0:
            turnover_sum += t
            turnover_valid += 1

    up = sum(1 for p in valid_pcts if p > 0)
    down = sum(1 for p in valid_pcts if p < 0)
    flat = sum(1 for p in valid_pcts if p == 0)
    missing_pct = max(total_rows - len(valid_pcts), 0)
    median_pct = round(statistics.median(valid_pcts), 2) if valid_pcts else None

    breadth: dict[str, Any] = {
        "total": total_rows,
        "up": up,
        "down": down,
        "flat": flat,
        "missing_pct": missing_pct,
        "amount_caveat": "同花顺全A快照样本（未剔除ST，非交易所官方合计，缺失涨跌幅样本已剔除后再计中位数与平盘）",
    }
    if turnover_valid > 0:
        breadth["amount_yi"] = round(turnover_sum / 1e8, 2)
    if median_pct is not None:
        breadth["median_pct"] = median_pct
    return breadth


def _collect_sector_rankings(
    tag: str,
    label: str,
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    hithink_timeout: float,
    top_n: int = 10,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    try:
        cat_data = hithink_call(
            ["index", "catalog", "--tag", tag],
            timeout=hithink_timeout,
        )
        cat_items = cat_data.get("item") if isinstance(cat_data, dict) else None
        if not isinstance(cat_items, list) or not cat_items:
            gaps.append(f"hithink {label}目录为空")
            return [], [], 0
    except Exception as exc:
        gaps.append(f"hithink {label}目录拉取失败: {str(exc)[:120]}")
        return [], [], 0

    name_map: dict[str, str] = {}
    codes: list[str] = []
    for row in cat_items:
        if not isinstance(row, dict):
            continue
        code = str(row.get("thscode") or "").strip()
        if code and code not in name_map:
            name_map[code] = str(row.get("name") or code).strip()
            codes.append(code)

    scored: list[dict[str, Any]] = []
    for start in range(0, len(codes), HITHINK_INDEX_BATCH_SIZE):
        chunk = codes[start : start + HITHINK_INDEX_BATCH_SIZE]
        try:
            snap = hithink_call(
                ["index", "snapshot", "--thscodes", ",".join(chunk)],
                timeout=hithink_timeout,
            )
            items = snap.get("item") if isinstance(snap, dict) else None
            if not isinstance(items, list):
                continue
            for item in items:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("thscode") or "")
                pct = parse_finite_float(item.get("price_change_ratio_pct"))
                if pct is None:
                    continue
                scored.append({"name": name_map.get(code, code), "pct": round(pct, 2)})
        except Exception as exc:
            gaps.append(
                f"hithink {label}快照批次({start}-{start + len(chunk)})失败: {str(exc)[:100]}"
            )

    if not scored:
        gaps.append(f"hithink {label}快照无有效涨跌样本")
        return [], [], 0

    scored.sort(key=lambda r: (r["pct"], r["name"]), reverse=True)
    top_up = scored[:top_n]
    bottom_sorted = sorted(scored, key=lambda r: (r["pct"], r["name"]))
    top_down = bottom_sorted[:top_n]
    return top_up, top_down, len(scored)


def _fetch_dated_pool(
    subcmd: str,
    date_ms: int,
    hithink_call: Callable[..., dict[str, Any]],
    *,
    hithink_timeout: float,
) -> tuple[list[dict[str, Any]], int | None, bool]:
    by_code: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    reported_total: int | None = None
    total_pages: int | None = None

    for page in range(1, MAX_POOL_PAGES + 1):
        data = hithink_call(
            [
                "special",
                subcmd,
                "--date-ms",
                str(date_ms),
                "--size",
                "200",
                "--page",
                str(page),
            ],
            timeout=hithink_timeout,
        )
        items = data.get("item") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise RuntimeError(f"special {subcmd} missing item list")
        pagination = data.get("pagination") if isinstance(data.get("pagination"), dict) else {}
        if isinstance(pagination.get("total"), int):
            reported_total = pagination["total"]
        if isinstance(pagination.get("pages"), int):
            total_pages = pagination["pages"]

        for idx, row in enumerate(items):
            if not isinstance(row, dict):
                continue
            code = str(row.get("thscode") or row.get("ticker") or f"__p_{page}_{idx}")
            if code not in by_code:
                by_code[code] = row
                rows.append(row)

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


def _is_st_row(row: dict[str, Any]) -> bool:
    if row.get("is_st") is True:
        return True
    name = str(row.get("name") or "")
    return "ST" in name.upper()


def _row_code(row: dict[str, Any]) -> str:
    return str(row.get("thscode") or row.get("ticker") or "").strip()


def _max_board(lu_rows: list[dict[str, Any]] | None) -> int | None:
    if lu_rows is None:
        return None
    boards = [
        int(r["continue_day_cnt"])
        for r in lu_rows
        if isinstance(r.get("continue_day_cnt"), int)
        and not isinstance(r.get("continue_day_cnt"), bool)
        and r["continue_day_cnt"] >= 1
    ]
    return max(boards) if boards else 0


def _collect_two_day_pools(
    prev_date: str | None,
    prev2_date: str | None,
    hithink_call: Callable[..., dict[str, Any]],
    gaps: list[str],
    *,
    hithink_timeout: float,
) -> dict[str, Any]:
    anomalies: list[dict[str, str]] = []
    if not prev_date:
        gaps.append("缺少 prev_trade_date，跳过两日同口径三池采集")
        return {
            "sentiment_compare": {},
            "ladder": {},
            "reason_tags": [],
            "anomalies": anomalies,
            "break_rate": None,
            "promotion_summary": None,
        }

    def _fetch_day(iso_day: str) -> dict[str, Any]:
        dms = date_to_shanghai_midnight_ms(iso_day)
        day_res: dict[str, Any] = {"date": iso_day, "date_ms": dms, "truncated": []}
        for key, subcmd in (
            ("lu", "limit-up-pool"),
            ("ld", "limit-down-pool"),
            ("broken", "limit-break-pool"),
        ):
            try:
                rows, total, trunc = _fetch_dated_pool(
                    subcmd, dms, hithink_call, hithink_timeout=hithink_timeout
                )
                day_res[key] = rows
                if trunc:
                    day_res["truncated"].append(f"{subcmd}({len(rows)}/{total})")
                    gaps.append(
                        f"{iso_day} {subcmd} 分页截断: returned={len(rows)} < total={total}"
                    )
            except Exception as exc:
                day_res[key] = None
                gaps.append(f"{iso_day} {subcmd} 失败: {str(exc)[:100]}")
        return day_res

    curr_day = _fetch_day(prev_date)
    prev_day = _fetch_day(prev2_date) if prev2_date else None

    curr_lu = curr_day.get("lu")
    curr_ld = curr_day.get("ld")
    curr_br = curr_day.get("broken")

    # Overlap red-line assertion: lu_codes & broken_codes == set()
    break_rate: float | None = None
    overlap_codes: set[str] = set()
    if curr_lu is not None and curr_br is not None:
        lu_codes = {_row_code(r) for r in curr_lu if _row_code(r)}
        br_codes = {_row_code(r) for r in curr_br if _row_code(r)}
        overlap_codes = lu_codes & br_codes
        if overlap_codes:
            overlap_str = "、".join(sorted(overlap_codes)[:5])
            msg = (
                f"{prev_date} 涨停池与炸板池出现 {len(overlap_codes)} 只代码重叠"
                f"（{overlap_str}），触发红灯拒算炸板率"
            )
            gaps.append(msg)
            anomalies.append({"stock": "池重叠红灯", "note": msg})
            break_rate = None
        else:
            denom = len(curr_lu) + len(curr_br)
            break_rate = round((len(curr_br) / denom) * 100.0, 2) if denom > 0 else 0.0

    # Strict 2+ board promotion rate via 2-day limit-up-pool thscode intersection ONLY
    promotion_note = "缺少前前交易日涨停池，未计算 2+板晋级率"
    promotion_summary: dict[str, Any] | None = None
    if curr_lu is not None and prev_day is not None and prev_day.get("lu") is not None:
        prev2_lu = prev_day["lu"]
        curr_lu_codes = {_row_code(r) for r in curr_lu if _row_code(r)}
        prev2_2plus_all = {
            _row_code(r)
            for r in prev2_lu
            if _row_code(r)
            and isinstance(r.get("continue_day_cnt"), int)
            and r["continue_day_cnt"] >= 2
        }
        prev2_2plus_non_st = {
            _row_code(r)
            for r in prev2_lu
            if _row_code(r)
            and not _is_st_row(r)
            and isinstance(r.get("continue_day_cnt"), int)
            and r["continue_day_cnt"] >= 2
        }
        promoted_all = prev2_2plus_all & curr_lu_codes
        promoted_non_st = prev2_2plus_non_st & curr_lu_codes

        all_rate = (
            round((len(promoted_all) / len(prev2_2plus_all)) * 100.0, 2)
            if prev2_2plus_all
            else None
        )
        non_st_rate = (
            round((len(promoted_non_st) / len(prev2_2plus_non_st)) * 100.0, 2)
            if prev2_2plus_non_st
            else None
        )
        all_txt = (
            f"{len(promoted_all)}/{len(prev2_2plus_all)} = {all_rate:.2f}%"
            if all_rate is not None
            else "0/0 (N/A)"
        )
        non_st_txt = (
            f"{len(promoted_non_st)}/{len(prev2_2plus_non_st)} = {non_st_rate:.2f}%"
            if non_st_rate is not None
            else "0/0 (N/A)"
        )
        promotion_note = (
            f"同口径两日涨停池交集 2+板晋级率（{prev2_date}→{prev_date}）："
            f"含ST {all_txt}；非ST {non_st_txt}"
        )
        promotion_summary = {
            "all_promoted": len(promoted_all),
            "all_base": len(prev2_2plus_all),
            "all_rate_pct": all_rate,
            "non_st_promoted": len(promoted_non_st),
            "non_st_base": len(prev2_2plus_non_st),
            "non_st_rate_pct": non_st_rate,
        }

    # Build sentiment_compare
    sentiment_compare: dict[str, Any] = {}
    if any(x is not None for x in (curr_lu, curr_ld, curr_br)):
        sentiment_compare["curr"] = {
            "date": prev_date,
            "lu": len(curr_lu) if curr_lu is not None else None,
            "ld": len(curr_ld) if curr_ld is not None else None,
            "broken": len(curr_br) if curr_br is not None else None,
            "max_board": _max_board(curr_lu),
        }
    if prev_day and any(prev_day.get(k) is not None for k in ("lu", "ld", "broken")):
        prev2_lu = prev_day.get("lu")
        prev2_ld = prev_day.get("ld")
        prev2_br = prev_day.get("broken")
        sentiment_compare["prev"] = {
            "date": prev2_date,
            "lu": len(prev2_lu) if prev2_lu is not None else None,
            "ld": len(prev2_ld) if prev2_ld is not None else None,
            "broken": len(prev2_br) if prev2_br is not None else None,
            "max_board": _max_board(prev2_lu),
        }

    pool_note_parts = [
        f"按北京时间零点 date_ms 分页全量拉取：{prev_date} ({curr_day['date_ms']})"
        + (f" vs {prev2_date} ({prev_day['date_ms']})" if prev_day else "")
    ]
    if overlap_codes:
        pool_note_parts.append(f"涨停/炸板池存在 {len(overlap_codes)} 只重叠，已拒算炸板率")
    elif break_rate is not None:
        pool_note_parts.append(f"涨停/炸板池零重叠，池口径炸板率 {break_rate:.2f}%")
    if curr_lu is not None:
        st_lu = sum(1 for r in curr_lu if _is_st_row(r))
        pool_note_parts.append(f"涨停池含 ST {st_lu} 只（非 ST {len(curr_lu) - st_lu} 只）")
    if curr_ld is not None:
        st_ld = sum(1 for r in curr_ld if _is_st_row(r))
        pool_note_parts.append(f"跌停池含 ST {st_ld} 只")
    if sentiment_compare:
        sentiment_compare["pool_note"] = "；".join(pool_note_parts) + "。"

    # Build ladder & reason_tags from curr_lu
    ladder: dict[str, Any] = {}
    reason_tags: list[dict[str, Any]] = []
    if curr_lu is not None:
        tiers: dict[int, list[dict[str, Any]]] = {}
        first_boards: list[dict[str, Any]] = []
        tag_counter: Counter[str] = Counter()

        for row in curr_lu:
            raw_cnt = row.get("continue_day_cnt")
            cnt = int(raw_cnt) if isinstance(raw_cnt, int) and not isinstance(raw_cnt, bool) and raw_cnt >= 1 else 1
            name = str(row.get("name") or _row_code(row) or "未知")
            reason_raw = str(row.get("limit_up_reason") or row.get("reason") or "").strip()
            tags_split = [t.strip() for t in reason_raw.split("+") if t.strip()]
            for t in tags_split:
                tag_counter[t] += 1
            short_reason = "+".join(tags_split[:2]) if tags_split else ""
            if cnt >= 2:
                entry: dict[str, Any] = {"name": name}
                if short_reason:
                    entry["note"] = short_reason
                tiers.setdefault(cnt, []).append(entry)
            else:
                first_boards.append(row)

        for board_num in sorted(tiers.keys(), reverse=True):
            ladder[str(board_num)] = tiers[board_num]

        # Sort first boards: non-ST first, then by seal_money desc
        first_boards.sort(
            key=lambda r: (
                0 if not _is_st_row(r) else 1,
                -(parse_finite_float(r.get("seal_money")) or 0.0),
            )
        )
        ladder["1_count"] = len(first_boards)
        samples = []
        for r in first_boards[:6]:
            nm = str(r.get("name") or _row_code(r) or "未知")
            rr = str(r.get("limit_up_reason") or r.get("reason") or "").strip()
            s_entry: dict[str, Any] = {"name": nm}
            if rr:
                s_entry["note"] = "+".join([t.strip() for t in rr.split("+") if t.strip()][:2])
            samples.append(s_entry)
        if samples:
            ladder["1_samples"] = samples
        ladder["promotion_note"] = promotion_note

        for tag_name, count in tag_counter.most_common(8):
            reason_tags.append({"tag": tag_name, "count": int(count)})

    return {
        "sentiment_compare": sentiment_compare,
        "ladder": ladder,
        "reason_tags": reason_tags,
        "anomalies": anomalies,
        "break_rate": break_rate,
        "promotion_summary": promotion_summary,
    }


def collect_ashare_leg(
    prev_date: str | None,
    prev2_date: str | None,
    *,
    hithink_call: Callable[..., dict[str, Any]],
    http_get: Callable[..., str],
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> dict[str, Any]:
    """Run all hithink-finance A-share queries strictly SERIALLY."""
    gaps: list[str] = []
    indices, idx_source = _collect_core_indices(
        hithink_call,
        http_get,
        gaps,
        hithink_timeout=hithink_timeout,
        http_timeout=http_timeout,
    )
    breadth = _collect_full_breadth(hithink_call, gaps, hithink_timeout=hithink_timeout)
    ind_up, ind_down, ind_cnt = _collect_sector_rankings(
        "industry", "行业指数", hithink_call, gaps, hithink_timeout=hithink_timeout
    )
    con_up, con_down, con_cnt = _collect_sector_rankings(
        "cn_concept", "概念指数", hithink_call, gaps, hithink_timeout=hithink_timeout
    )
    pools = _collect_two_day_pools(
        prev_date, prev2_date, hithink_call, gaps, hithink_timeout=hithink_timeout
    )
    return {
        "indices_source": idx_source,
        "indices": indices,
        "breadth": breadth,
        "industries_top_up": ind_up,
        "industries_top_down": ind_down,
        "industries_count": ind_cnt,
        "concepts_top_up": con_up,
        "concepts_top_down": con_down,
        "concepts_count": con_cnt,
        "pools": pools,
        "gaps": gaps,
    }


# ==============================================================================
# Leg 3: Overseas 3-Source Feed (Tencent US + Yahoo Chart + Eastmoney)
# ==============================================================================

def _format_price(val: float, *, is_index: bool = False, prefix: str = "") -> str:
    if is_index:
        return f"{prefix}{val:,.2f}"
    if val >= 1000:
        return f"{prefix}{val:,.2f}"
    return f"{prefix}{val:.2f}"


def _collect_tencent_us(
    target_date: dt.date,
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float,
) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "us_indices": [],
        "tech_semi": [],
        "china_adr_global": [],
    }
    tx_map = {sym: (bucket, name, is_idx) for sym, bucket, name, is_idx in TENCENT_US_SPECS}
    query = ",".join(sym for sym, _, _, _ in TENCENT_US_SPECS)

    try:
        raw = http_get(
            f"https://qt.gtimg.cn/q={query}",
            timeout=timeout,
            encoding="gbk",
        )
    except Exception as exc:
        gaps.append(f"腾讯美股行情拉取失败: {str(exc)[:120]}")
        return buckets

    parsed_rows: list[dict[str, Any]] = []
    for line in raw.splitlines():
        if '"' not in line:
            continue
        prefix = line.split("=", 1)[0].strip()
        sym = prefix[2:] if prefix.startswith("v_") else ""
        if sym not in tx_map:
            continue
        bucket, name, is_idx = tx_map[sym]
        fields = line.split('"')[1].split("~")
        if len(fields) < 33:
            continue
        last_px = parse_finite_float(fields[3])
        pct = parse_finite_float(fields[32])
        if last_px is None or pct is None:
            continue
        m_dt = _TX_DATE_RE.search(fields[30])
        if not m_dt:
            gaps.append(f"腾讯美股 {name} 缺失美东日期字段，已跳过")
            continue
        try:
            us_day = dt.date.fromisoformat(m_dt.group(1))
        except ValueError:
            gaps.append(f"腾讯美股 {name} 美东日期非法({m_dt.group(1)})，已跳过")
            continue
        age_days = (target_date - us_day).days
        if age_days > US_STALE_MAX_DAYS:
            gaps.append(
                f"腾讯美股 {name} 行情陈旧({us_day.isoformat()}，距今{age_days}天>7天)，已剔除"
            )
            continue
        if age_days < -1:
            gaps.append(f"腾讯美股 {name} 日期超前({us_day.isoformat()})，已剔除")
            continue
        parsed_rows.append(
            {
                "sym": sym,
                "bucket": bucket,
                "name": name,
                "is_index": is_idx,
                "last": last_px,
                "pct": round(pct, 2),
                "us_day": us_day,
            }
        )

    if not parsed_rows:
        gaps.append("腾讯美股无有效近期行情样本")
        return buckets

    # Select mainstream latest trading date across US symbols and filter lagging rows
    date_counts = Counter(r["us_day"] for r in parsed_rows)
    max_day = max(date_counts.keys())
    # If max_day has at least 2 symbols or represents >= 50% of symbols, use max_day;
    # otherwise pick the most common date (prevents a single outlier date from wiping the group).
    if date_counts[max_day] >= 2 or date_counts[max_day] * 2 >= len(parsed_rows):
        canonical_day = max_day
    else:
        canonical_day = max(date_counts.keys(), key=lambda d: (date_counts[d], d))

    lagging_names: list[str] = []
    for r in parsed_rows:
        if r["us_day"] != canonical_day:
            lagging_names.append(f"{r['name']}({r['us_day'].isoformat()})")
            continue
        mmdd = r["us_day"].strftime("%m-%d")
        val_str = _format_price(
            r["last"],
            is_index=r["is_index"],
            prefix="" if r["is_index"] else "$",
        )
        buckets[r["bucket"]].append(
            {
                "name": r["name"],
                "value": val_str,
                "pct": r["pct"],
                "note": f"{mmdd} 美东收盘",
            }
        )

    if lagging_names:
        gaps.append(
            f"腾讯美股剔除滞后/不同步日期行（主流交易日 {canonical_day.isoformat()}）："
            + "、".join(lagging_names)
        )
    return buckets


def _collect_yahoo_chart(
    target_date: dt.date,
    now_cst: dt.datetime,
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float,
    interval_sec: float = DEFAULT_YAHOO_INTERVAL,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "us_indices": [],
        "tech_semi": [],
        "commodities_fx": [],
    }
    is_monday_premarket = target_date.weekday() == 0 and now_cst.time() < dt.time(16, 0)

    for idx, (sym, bucket, name, kind) in enumerate(YAHOO_SPECS):
        if idx > 0 and interval_sec > 0 and sleep_fn:
            sleep_fn(interval_sec)
        encoded = urllib.parse.quote(sym, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}?range=5d&interval=1d"
        try:
            raw = http_get(url, timeout=timeout, encoding="utf-8")
            payload = json.loads(raw)
        except urllib.error.HTTPError as exc:
            if exc.code == 429:
                gaps.append(f"Yahoo Chart {name}({sym}) 触发 HTTP 429 限流，已降级跳过")
            else:
                gaps.append(f"Yahoo Chart {name}({sym}) HTTP {exc.code} 失败，已降级跳过")
            continue
        except Exception as exc:
            msg = str(exc)
            if "429" in msg:
                gaps.append(f"Yahoo Chart {name}({sym}) 触发 429 限流，已降级跳过")
            else:
                gaps.append(f"Yahoo Chart {name}({sym}) 失败: {msg[:100]}")
            continue

        result_list = ((payload.get("chart") or {}).get("result")) if isinstance(payload, dict) else None
        if not isinstance(result_list, list) or not result_list:
            gaps.append(f"Yahoo Chart {name}({sym}) 返回空 result")
            continue

        res0 = result_list[0] or {}
        meta = res0.get("meta") or {}
        tz_name = str(meta.get("exchangeTimezoneName") or "America/New_York")
        try:
            ex_tz = ZoneInfo(tz_name)
        except Exception:
            ex_tz = NEW_YORK

        timestamps = res0.get("timestamp") or []
        quotes = ((res0.get("indicators") or {}).get("quote")) or []
        closes = (quotes[0].get("close") if quotes and isinstance(quotes[0], dict) else []) or []

        bars: list[tuple[dt.date, float]] = []
        for ts, px in zip(timestamps, closes):
            p = parse_finite_float(px)
            if p is None or not isinstance(ts, (int, float)):
                continue
            local_dt = dt.datetime.fromtimestamp(ts, tz=ex_tz)
            bars.append((local_dt.date(), p))

        if not bars:
            gaps.append(f"Yahoo Chart {name}({sym}) 无有效收盘序列")
            continue

        # Monday 07:30 guard: prevent continuous futures Sunday/Monday electronic bar contamination
        electronic_note = ""
        if kind == "future" and is_monday_premarket:
            cleaned_bars = [
                (d, p)
                for (d, p) in bars
                if d.weekday() not in (5, 6) and d < target_date
            ]
            if len(cleaned_bars) >= 2:
                bars = cleaned_bars
            else:
                electronic_note = "（周一电子盘参考）"
                gaps.append(
                    f"Yahoo {name}({sym}) 周一早盘缺少完整双日收盘序列，按电子盘参考标注"
                )

        last_day, last_px = bars[-1]
        if (target_date - last_day).days > US_STALE_MAX_DAYS:
            gaps.append(f"Yahoo {name}({sym}) 数据陈旧({last_day.isoformat()})，已跳过")
            continue

        prev_px = bars[-2][1] if len(bars) >= 2 else parse_finite_float(meta.get("chartPreviousClose"))
        mmdd = last_day.strftime("%m-%d")

        if kind == "rate_bp":
            val_str = f"{last_px:.3f}%"
            if prev_px is not None:
                bp = (last_px - prev_px) * 100.0
                sign = "+" if bp > 0 else ""
                change_text = f"{sign}{bp:.1f}bp"
            else:
                change_text = "—"
            buckets[bucket].append(
                {
                    "name": name,
                    "value": val_str,
                    "change_text": change_text,
                    "note": f"{mmdd} 收盘利率",
                }
            )
        else:
            if prev_px is None or prev_px == 0:
                gaps.append(f"Yahoo {name}({sym}) 缺少前收基线，无法计算涨跌幅")
                continue
            pct = round(((last_px - prev_px) / prev_px) * 100.0, 2)
            if sym == "GC=F":
                val_str = f"${last_px:,.2f}/oz"
            elif sym in ("CL=F", "BZ=F"):
                val_str = f"${last_px:.2f}/桶"
            else:
                val_str = _format_price(last_px, is_index=True)
            note_kind = "连续期货日线" if kind == "future" else "美东收盘"
            buckets[bucket].append(
                {
                    "name": name,
                    "value": val_str,
                    "pct": pct,
                    "note": f"{mmdd} {note_kind}{electronic_note}",
                }
            )

    return buckets


def _collect_eastmoney_global(
    http_get: Callable[..., str],
    gaps: list[str],
    *,
    timeout: float,
) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "china_adr_global": [],
        "commodities_fx": [],
    }
    secids = ",".join(spec[0] for spec in EASTMONEY_SPECS)
    by_code = {spec[1]: spec for spec in EASTMONEY_SPECS}
    url = (
        "https://push2.eastmoney.com/api/qt/ulist.np/get"
        f"?fltt=2&fields=f12,f13,f14,f2,f3,f4,f18,f124&secids={secids}"
    )

    try:
        raw = http_get(
            url,
            timeout=timeout,
            encoding="utf-8",
            headers={"Referer": "https://quote.eastmoney.com/"},
        )
        payload = json.loads(raw)
    except Exception as exc:
        gaps.append(f"东财欧亚/A50/离岸人民币行情失败: {str(exc)[:120]}")
        return buckets

    diff = ((payload.get("data") or {}).get("diff")) if isinstance(payload, dict) else None
    if not isinstance(diff, list) or not diff:
        gaps.append("东财欧亚/A50/离岸人民币返回空列表")
        return buckets

    found_codes: set[str] = set()
    for item in diff:
        if not isinstance(item, dict):
            continue
        code = str(item.get("f12") or "")
        if code not in by_code:
            continue
        _, _, bucket, name, unit_hint = by_code[code]
        last_px = parse_finite_float(item.get("f2"))
        pct = parse_finite_float(item.get("f3"))
        if last_px is None or pct is None:
            continue
        found_codes.add(code)
        ts = item.get("f124")
        if isinstance(ts, (int, float)) and ts > 0:
            cst_dt = dt.datetime.fromtimestamp(ts, tz=SHANGHAI)
            ts_str = cst_dt.strftime("%m-%d %H:%M CST")
        else:
            ts_str = "东财快照"
        if unit_hint == "fx":
            val_str = f"{last_px:.4f}"
            note = f"{ts_str} 离岸实时"
        elif unit_hint == "future":
            val_str = f"{last_px:,.1f}"
            note = f"{ts_str} 连续合约"
        else:
            val_str = f"{last_px:,.2f}"
            note = f"{ts_str} 东财口径"
        buckets[bucket].append(
            {
                "name": name,
                "value": val_str,
                "pct": round(pct, 2),
                "note": note,
            }
        )

    missing = [spec[3] for spec in EASTMONEY_SPECS if spec[1] not in found_codes]
    if missing:
        gaps.append(f"东财外围缺失品种: {'、'.join(missing)}")
    return buckets


def collect_overseas_leg(
    target_date: dt.date,
    now_cst: dt.datetime,
    *,
    http_get: Callable[..., str],
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    yahoo_interval: float = DEFAULT_YAHOO_INTERVAL,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    gaps: list[str] = []
    tx = _collect_tencent_us(target_date, http_get, gaps, timeout=timeout)
    yh = _collect_yahoo_chart(
        target_date,
        now_cst,
        http_get,
        gaps,
        timeout=timeout,
        interval_sec=yahoo_interval,
        sleep_fn=sleep_fn,
    )
    em = _collect_eastmoney_global(http_get, gaps, timeout=timeout)

    return {
        "us_indices": [*tx["us_indices"], *yh["us_indices"]],
        "tech_semi": [*tx["tech_semi"], *yh["tech_semi"]],
        "china_adr_global": [*tx["china_adr_global"], *em["china_adr_global"]],
        "commodities_fx": [*yh["commodities_fx"], *em["commodities_fx"]],
        "gaps": gaps,
    }


# ==============================================================================
# Leg 4: Overnight FinAgent Clues (Subprocess, Graceful Degradation)
# ==============================================================================

_PRIVATE_CLUE_KEY_RE = re.compile(
    r"portfolio|matched_positions|exposure_score|account_id|fund_key|rzrq",
    re.IGNORECASE,
)


def _contains_private_key(obj: Any) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if _PRIVATE_CLUE_KEY_RE.search(str(k)):
                return True
            if _contains_private_key(v):
                return True
    elif isinstance(obj, list):
        return any(_contains_private_key(elem) for elem in obj)
    return False


def collect_finagent_leg(
    target_date: str,
    *,
    prev_trade_date: str | None = None,
    finagent_script: Path = DEFAULT_FINAGENT_SCRIPT,
    subprocess_runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    timeout: float = DEFAULT_SUBPROCESS_TIMEOUT,
) -> dict[str, Any]:
    """Invoke finagent_overnight_export.py via subprocess; degrade gracefully if missing."""
    gaps: list[str] = []
    if not finagent_script.is_file():
        gaps.append(f"未检测到 FinAgent 隔夜导出脚本({finagent_script})，跳过 X/快讯线索采集")
        return {"x_clues": "", "unverified_items": [], "gaps": gaps}

    runner = subprocess_runner or _default_subprocess_runner
    argv = [sys.executable, str(finagent_script), "--trade-date", target_date]
    if prev_trade_date:
        argv.extend(["--prev-trade-date", prev_trade_date])
    try:
        proc = runner(argv, timeout)
    except Exception as exc:
        gaps.append(f"调用 FinAgent 隔夜导出脚本异常: {str(exc)[:120]}")
        return {"x_clues": "", "unverified_items": [], "gaps": gaps}

    payload: Any = None
    try:
        payload = json.loads(proc.stdout) if proc.stdout.strip() else None
    except json.JSONDecodeError:
        payload = None

    if proc.returncode != 0 or not isinstance(payload, dict) or payload.get("ok") is False:
        reason = None
        if isinstance(payload, dict):
            reason = payload.get("error") or payload.get("reason")
            if not reason and isinstance(payload.get("gaps"), list) and payload["gaps"]:
                reason = "; ".join(str(g) for g in payload["gaps"])
        if not reason:
            reason = f"rc={proc.returncode}"
        gaps.append(f"FinAgent 隔夜导出未就绪({str(reason)[:120]})，已降级跳过")
        return {"x_clues": "", "unverified_items": [], "gaps": gaps}

    raw_items = (
        payload.get("items")
        or payload.get("clues")
        or payload.get("overnight_items")
        or []
    )
    unverified_items: list[dict[str, str]] = []
    titles_for_summary: list[str] = []
    if isinstance(raw_items, list):
        for entry in raw_items:
            if len(unverified_items) >= 5:
                break
            if not isinstance(entry, dict):
                continue
            # Never pass through any private portfolio-shaped fields (recursive)
            if _contains_private_key(entry):
                continue
            author = str(entry.get("author") or "").strip()
            src = str(entry.get("source") or "").strip()
            title = str(entry.get("title") or "").strip()
            if not title:
                if author and src:
                    title = f"{author} [{src}]"
                elif author:
                    title = author
                else:
                    title = "隔夜 X/快讯线索"
            text = str(
                entry.get("title_or_summary")
                or entry.get("text")
                or entry.get("summary")
                or entry.get("content")
                or ""
            ).strip()
            if not text:
                continue
            src_url = str(entry.get("url") or "").strip()
            if src_url.startswith(("http://", "https://")) and src_url not in text:
                text = f"{text}（[线索来源]({src_url})，未核原文）"
            unverified_items.append(
                {
                    "source_tier": "unverified",
                    "title": title[:80],
                    "text": text[:320],
                }
            )
            titles_for_summary.append(title[:36])

    summary_text = str(payload.get("summary") or "").strip()
    if not summary_text and unverified_items:
        summary_text = (
            f"FinAgent 隔夜线索（共采入 {len(unverified_items)} 条待证线索，均未核原文）："
            + "；".join(titles_for_summary)
            + "。"
        )
    return {
        "x_clues": summary_text,
        "unverified_items": unverified_items,
        "gaps": gaps,
    }


# ==============================================================================
# Skeleton Assembly & Gatekeeper
# ==============================================================================

def _build_verdict_tags(
    *,
    is_trading_day: bool,
    breadth: dict[str, Any] | None,
    pools: dict[str, Any],
    overseas: dict[str, Any],
) -> list[dict[str, str]]:
    if not is_trading_day:
        return [
            {"label": "交易状态", "value": "今日 A 股休市", "tone": "neutral"},
            {"label": "盘前策略", "value": "休市复盘 · 不作日内触发", "tone": "neutral"},
        ]

    tags: list[dict[str, str]] = []
    if breadth and breadth.get("total"):
        down_p = (breadth["down"] / breadth["total"]) * 100.0
        med = breadth.get("median_pct")
        med_s = f" · 中位数 {med:+.2f}%" if isinstance(med, (int, float)) else ""
        tone = "down" if down_p >= 65 else ("up" if down_p <= 35 else "warn")
        tags.append(
            {
                "label": "A股前日宽度",
                "value": f"上涨 {breadth['up']} / 下跌 {breadth['down']} ({down_p:.1f}%跌){med_s}",
                "tone": tone,
            }
        )
    curr = (pools.get("sentiment_compare") or {}).get("curr") or {}
    if curr.get("lu") is not None:
        mb = curr.get("max_board")
        br = pools.get("break_rate")
        br_s = f" · 炸板率 {br:.1f}%" if isinstance(br, (int, float)) else " · 炸板率未算"
        tone = "down" if (curr.get("ld") or 0) >= (curr.get("lu") or 0) else "warn"
        tags.append(
            {
                "label": "短线情绪",
                "value": f"涨停 {curr['lu']} / 跌停 {curr.get('ld', '—')} · 最高 {mb if mb is not None else '—'}板{br_s}",
                "tone": tone,
            }
        )
    us_idx = overseas.get("us_indices") or []
    if us_idx:
        parts = [f"{x['name']}{x['pct']:+.2f}%" for x in us_idx[:3] if isinstance(x.get("pct"), (int, float))]
        if parts:
            nas = next((x["pct"] for x in us_idx if "纳斯达克" in x.get("name", "")), 0.0)
            tags.append(
                {
                    "label": "隔夜外围",
                    "value": " · ".join(parts),
                    "tone": "up" if nas > 0.3 else ("down" if nas < -0.3 else "neutral"),
                }
            )
    tags.append(
        {
            "label": "骨架状态",
            "value": "客观采集完成 · 待研判补齐",
            "tone": "neutral",
        }
    )
    return tags[:4]


def _build_objective_facts(
    *,
    prev_date: str | None,
    indices: list[dict[str, Any]],
    breadth: dict[str, Any] | None,
    pools: dict[str, Any],
    overseas: dict[str, Any],
) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    dt_lbl = prev_date or "前一日"
    if breadth and breadth.get("total"):
        med = breadth.get("median_pct")
        med_txt = f"，涨跌幅中位数 {med:+.2f}%" if isinstance(med, (int, float)) else ""
        amt_txt = f"，样本成交额 {breadth['amount_yi']:,.2f} 亿元" if breadth.get("amount_yi") is not None else ""
        idx_bits = [f"{x['name']} {x['pct']:+.2f}%" for x in indices[:4]]
        idx_txt = ("；" + "、".join(idx_bits)) if idx_bits else ""
        facts.append(
            {
                "source_tier": "hithink",
                "title": f"{dt_lbl} A股宽度与主要指数",
                "text": (
                    f"同花顺全A样本 {breadth['total']:,} 只：上涨 {breadth['up']:,}、下跌 {breadth['down']:,}、"
                    f"平盘 {breadth['flat']:,}（缺失 {breadth.get('missing_pct', 0)}）{med_txt}{amt_txt}{idx_txt}。"
                ),
                "caveat": breadth.get("amount_caveat") or "同花顺样本口径，非交易所官方合计。",
            }
        )
    sc = pools.get("sentiment_compare") or {}
    curr = sc.get("curr") or {}
    if curr.get("lu") is not None:
        promo_txt = (pools.get("ladder") or {}).get("promotion_note") or ""
        facts.append(
            {
                "source_tier": "hithink",
                "title": f"{dt_lbl} 涨跌停三池与连板高度",
                "text": (
                    f"涨停 {curr['lu']} 只、跌停 {curr.get('ld', '—')} 只、炸板 {curr.get('broken', '—')} 只，"
                    f"最高 {curr.get('max_board', '—')} 板。{promo_txt}"
                ),
                "caveat": sc.get("pool_note") or "按北京时间零点 date_ms 全分页核对。",
            }
        )
    us_idx = overseas.get("us_indices") or []
    if us_idx:
        us_bits = [
            f"{x['name']} {x.get('value', '')} ({x['pct']:+.2f}%)"
            for x in us_idx
            if isinstance(x.get("pct"), (int, float))
        ]
        if us_bits:
            facts.append(
                {
                    "source_tier": "media",
                    "title": "隔夜外围跨资产快照",
                    "text": "；".join(us_bits) + "。",
                    "caveat": "腾讯美股收盘 + Yahoo Chart 指数/期货/利率 + 东财欧亚与离岸口径，各自按当地交易时段计。",
                }
            )
    return facts


def collect_pre_market_skeleton(
    *,
    target_date: str | None = None,
    allow_intraday_rehearsal: bool = False,
    skip_finagent: bool = False,
    skip_overseas: bool = False,
    calendar_script: Path = DEFAULT_CALENDAR_SCRIPT,
    calendar_cache_dir: Path = DEFAULT_CALENDAR_CACHE_DIR,
    finagent_script: Path = DEFAULT_FINAGENT_SCRIPT,
    hithink_timeout: float = DEFAULT_HITHINK_TIMEOUT,
    http_timeout: float = DEFAULT_HTTP_TIMEOUT,
    yahoo_interval: float = DEFAULT_YAHOO_INTERVAL,
    now: dt.datetime | None = None,
    hithink_call: Callable[..., dict[str, Any]] | None = None,
    http_get: Callable[..., str] | None = None,
    subprocess_runner: Callable[[list[str], float], subprocess.CompletedProcess[str]] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Collect deterministic pre-market Sidecar JSON skeleton across 4 legs."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    date_iso = normalize_iso_date(target_date) if target_date else current.date().isoformat()
    if not date_iso:
        raise ValueError(f"非法日期参数: {target_date!r}（需要 YYYY-MM-DD）")
    target_day = dt.date.fromisoformat(date_iso)

    ht_fn = hithink_call or _default_hithink_call
    net_fn = http_get or _default_http_get

    # Leg 1: Calendar first (fast, determines trading day & intraday gate)
    cal = collect_calendar_leg(
        date_iso,
        calendar_script=calendar_script,
        calendar_cache_dir=calendar_cache_dir,
        subprocess_runner=subprocess_runner,
    )
    is_trading_day: bool = cal["is_trading_day"]
    prev_date: str | None = cal["prev_trade_date"]
    prev2_date: str | None = cal["prev2_trade_date"]

    # Point-in-time intraday contamination gate (>= 09:15 CST on a trading day)
    is_rehearsal_mode = False
    if is_trading_day and target_day == current.date() and current.time() >= INTRADAY_CUTOFF_TIME:
        if not allow_intraday_rehearsal:
            raise RuntimeError(
                f"当前时间 {current.strftime('%Y-%m-%d %H:%M:%S CST')} 已进入交易日 >= 09:15 盘中时段，"
                "拒绝将无日期实时快照标记为前日收盘；若仅用于演练验收，请显式传入 --allow-intraday-rehearsal"
            )
        is_rehearsal_mode = True

    gaps: list[str] = list(cal["gaps"])
    if is_rehearsal_mode:
        gaps.insert(
            0,
            f"盘中演练快照（截点 {current.strftime('%Y-%m-%d %H:%M:%S CST')}），非 07:30 盘前收盘口径；实时指数与全A快照含当日盘中波动",
        )

    # Non-trading day fast skeleton (still optionally pulls overseas & FinAgent)
    ashare_res: dict[str, Any] = {
        "indices_source": "skipped_holiday",
        "indices": [],
        "breadth": None,
        "industries_top_up": [],
        "industries_top_down": [],
        "industries_count": 0,
        "concepts_top_up": [],
        "concepts_top_down": [],
        "concepts_count": 0,
        "pools": {
            "sentiment_compare": {},
            "ladder": {},
            "reason_tags": [],
            "anomalies": [],
            "break_rate": None,
            "promotion_summary": None,
        },
        "gaps": [],
    }
    overseas_res: dict[str, Any] = {
        "us_indices": [],
        "tech_semi": [],
        "china_adr_global": [],
        "commodities_fx": [],
        "gaps": [],
    }
    finagent_res: dict[str, Any] = {"x_clues": "", "unverified_items": [], "gaps": []}

    # Run independent legs concurrently (Leg 2 runs all hithink calls SERIALLY in 1 thread)
    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_ashare = (
            pool.submit(
                collect_ashare_leg,
                prev_date,
                prev2_date,
                hithink_call=ht_fn,
                http_get=net_fn,
                hithink_timeout=hithink_timeout,
                http_timeout=http_timeout,
            )
            if is_trading_day
            else None
        )
        fut_overseas = (
            pool.submit(
                collect_overseas_leg,
                target_day,
                current,
                http_get=net_fn,
                timeout=http_timeout,
                yahoo_interval=yahoo_interval,
                sleep_fn=sleep_fn,
            )
            if not skip_overseas
            else None
        )
        fut_finagent = (
            pool.submit(
                collect_finagent_leg,
                date_iso,
                prev_trade_date=prev_date,
                finagent_script=finagent_script,
                subprocess_runner=subprocess_runner,
            )
            if not skip_finagent
            else None
        )

        if fut_ashare is not None:
            ashare_res = fut_ashare.result()
        if fut_overseas is not None:
            overseas_res = fut_overseas.result()
        if fut_finagent is not None:
            finagent_res = fut_finagent.result()

    gaps.extend(ashare_res["gaps"])
    gaps.extend(overseas_res["gaps"])
    gaps.extend(finagent_res["gaps"])

    market_status = (
        "A股休市"
        if not is_trading_day
        else ("盘中演练快照" if is_rehearsal_mode else "A股未开盘")
    )
    if not is_trading_day:
        notice = (
            f"数据截点：北京时间 {current.strftime('%Y-%m-%d %H:%M:%S')}；"
            f"交易日历确认 {date_iso} 为 A 股休市日。仅供理论学习和理论练习使用，不构成投资建议。"
        )
    elif is_rehearsal_mode:
        notice = (
            f"【盘中演练快照，非 07:30 盘前收盘口径】取数截点：北京时间 {current.strftime('%Y-%m-%d %H:%M:%S')}；"
            f"前两交易日基线 {prev_date or '—'} / {prev2_date or '—'}。仅供理论学习和理论练习使用，不构成投资建议。"
        )
    else:
        notice = (
            f"取数截点：北京时间 {current.strftime('%Y-%m-%d %H:%M:%S')}；"
            f"交易日历确认 {date_iso} 开市，截点时 A 股尚未开盘；国内收盘基线 {prev_date or '—'}。"
            "事实与研判分离，阈值仅作观察条件，仅供理论学习和理论练习使用，不构成投资建议。"
        )

    pools = ashare_res["pools"]
    verdict_tags = _build_verdict_tags(
        is_trading_day=is_trading_day,
        breadth=ashare_res["breadth"],
        pools=pools,
        overseas=overseas_res,
    )
    facts = _build_objective_facts(
        prev_date=prev_date,
        indices=ashare_res["indices"],
        breadth=ashare_res["breadth"],
        pools=pools,
        overseas=overseas_res,
    )

    ashare_structure: dict[str, Any] = {
        "as_of_note": (
            f"同花顺串行采集 · 指数源 {ashare_res['indices_source']} · "
            f"行业 {ashare_res['industries_count']} / 概念 {ashare_res['concepts_count']} 覆盖"
            if is_trading_day
            else "今日 A 股休市，未采集盘前日线快照"
        ),
        "indices": ashare_res["indices"],
        "industries_top_up": ashare_res["industries_top_up"],
        "industries_top_down": ashare_res["industries_top_down"],
        "concepts_top_up": ashare_res["concepts_top_up"],
        "concepts_top_down": ashare_res["concepts_top_down"],
        "watched_sectors": [],
        "media_reviews": [],
        "technical_note": (
            f"pre_market_collector.py 串行采集（日历源={cal['source']}，指数源={ashare_res['indices_source']}，"
            f"行业覆盖={ashare_res['industries_count']}，概念覆盖={ashare_res['concepts_count']}）。"
            + ("当前开启 --allow-intraday-rehearsal，仅作盘中演练快照。" if is_rehearsal_mode else "")
        ),
    }
    if ashare_res["breadth"] is not None:
        ashare_structure["breadth"] = ashare_res["breadth"]

    calendar_items = (
        [
            {
                "time": "09:15–09:25",
                "region": "A股",
                "event": f"集合竞价；日历源确认 {date_iso} 为交易日。",
                "source_tier": "hithink",
            },
            {
                "time": "09:30 / 10:00",
                "region": "A股",
                "event": "连续竞价开市与盘前观察条件首轮验证点。",
            },
        ]
        if is_trading_day
        else [
            {
                "time": date_iso,
                "region": "A股",
                "event": "今日 A 股休市，关注外围变动与节后开盘宽度。",
                "source_tier": "hithink",
            }
        ]
    )

    skeleton: dict[str, Any] = {
        "meta": {
            "title": "A股早盘财经汇总与盘前研判",
            "trade_date": date_iso,
            "prev_trade_date": prev_date or "",
            "prev2_trade_date": prev2_date or "",
            "as_of": current.isoformat(timespec="seconds"),
            "is_trading_day": is_trading_day,
            "market_status": market_status,
            "notice": notice,
            "audit_gap_count": len(gaps),
        },
        "executive_summary": {
            "verdict_tags": verdict_tags,
            "judgment": (
                "今日 A 股休市，待节后结合最新盘面宽度与政策核验更新研判。"
                if not is_trading_day
                else "客观盘前数据骨架已就绪；盘前不预判开盘方向，待补充政策原文核验、产业主线与开盘观察条件。"
            ),
            "facts": facts,
        },
        "ashare_structure": ashare_structure,
        "overseas": {
            "source_tier": "media",
            "source_label": "腾讯美股 + Yahoo Chart + 东财全球",
            "as_of_note": "各品种按当地收盘或标注时段计，不跨日混算",
            "us_indices": overseas_res["us_indices"],
            "tech_semi": overseas_res["tech_semi"],
            "china_adr_global": overseas_res["china_adr_global"],
            "commodities_fx": overseas_res["commodities_fx"],
            "macro_events": [],
            "verified_items": [],
            "unverified_items": finagent_res["unverified_items"],
        },
        "domestic_policy": {
            "nbs_metrics": [],
            "pboc_ops": [],
            "policy_items": [],
            "kb_check": {},
        },
        "hotspots": {
            "source_label": "同花顺特色数据 · 两日同口径三池",
            "as_of_note": (
                f"{prev_date or '—'} vs {prev2_date or '—'} 历史池与连板交集核对"
                if is_trading_day
                else "休市日未采集涨跌停池"
            ),
            "sentiment_compare": pools["sentiment_compare"],
            "ladder": pools["ladder"],
            "reason_tags": pools["reason_tags"],
            "anomalies": pools["anomalies"],
            "sector_directions": [],
            "company_events": [],
            "x_clues": finagent_res["x_clues"],
        },
        "watchlist_calendar": {
            "conditions": [],
            "calendar": calendar_items,
        },
        "audit_gaps": gaps,
    }

    ok, errs = validate_pre_market_data(skeleton)
    if not ok:
        raise ValueError("采集器生成的骨架 JSON 未通过 Schema 自检:\n- " + "\n- ".join(errs))

    return skeleton


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="A股确定性盘前数据采集器（输出严格合规的 pre_market_data.json 骨架）"
    )
    parser.add_argument(
        "--date",
        default=None,
        help="目标日期 YYYY-MM-DD（默认 Asia/Shanghai 当日）",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="输出骨架 JSON 路径（省略则打印到 stdout）",
    )
    parser.add_argument(
        "--allow-intraday-rehearsal",
        action="store_true",
        help="允许在交易日 >=09:15 CST 运行盘中演练采集（将在 meta.notice 与 audit_gaps 显式标注）",
    )
    parser.add_argument(
        "--skip-finagent",
        action="store_true",
        help="跳过隔夜 FinAgent 线索导出",
    )
    parser.add_argument(
        "--skip-overseas",
        action="store_true",
        help="跳过隔夜外围三源采集",
    )
    parser.add_argument(
        "--calendar-script",
        type=Path,
        default=DEFAULT_CALENDAR_SCRIPT,
        help="覆盖 runtime_calendar.py 路径",
    )
    parser.add_argument(
        "--finagent-script",
        type=Path,
        default=DEFAULT_FINAGENT_SCRIPT,
        help="覆盖 finagent_overnight_export.py 路径",
    )
    parser.add_argument(
        "--hithink-timeout",
        type=float,
        default=DEFAULT_HITHINK_TIMEOUT,
        help=f"hithink-finance 单次调用超时秒数（默认 {DEFAULT_HITHINK_TIMEOUT}）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    t0 = time.monotonic()
    try:
        skeleton = collect_pre_market_skeleton(
            target_date=args.date,
            allow_intraday_rehearsal=args.allow_intraday_rehearsal,
            skip_finagent=args.skip_finagent,
            skip_overseas=args.skip_overseas,
            calendar_script=args.calendar_script,
            finagent_script=args.finagent_script,
            hithink_timeout=args.hithink_timeout,
        )
    except RuntimeError as exc:
        print(f"❌ 采集阻断: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"❌ 采集失败: {exc}", file=sys.stderr)
        return 1

    elapsed = time.monotonic() - t0
    rendered_json = json.dumps(skeleton, ensure_ascii=False, indent=2) + "\n"
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered_json, encoding="utf-8")
        print(
            f"✅ 已生成盘前骨架 {args.out} "
            f"(date={skeleton['meta']['trade_date']}, trading={skeleton['meta']['is_trading_day']}, "
            f"gaps={len(skeleton['audit_gaps'])}, elapsed={elapsed:.2f}s)"
        )
    else:
        print(rendered_json, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
