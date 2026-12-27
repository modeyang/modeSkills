#!/usr/bin/env python3
"""Local-only read-only T-1 private holdings intraday overlay (Orca Chat only).

STRICT BOUNDARY:
  * Never sends output to Feishu or writes to public state snapshots.
  * Reads holdings strictly via portfolio-sync/scripts/get_latest_holdings.py
    (read-only, quality-gated, account_id stripped by default).
  * Only 6-digit security codes are sent to public quote endpoints (qt.gtimg.cn /
    hithink-finance market history).
  * Strictly omits VWAP / intraday average price (no minute bars).
  * Always marks snapshot_status="previous_known" and cash_unavailable=True.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import re
import statistics
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from runtime_calendar import (
    DEFAULT_HITHINK_TIMEOUT,
    atomic_write_text,
    check_trading_day,
    resolve_runtime_dir,
)
from runtime_regime_context import (
    DEFAULT_SECTOR_HEATMAP_URL,
    VALID_QUADRANTS,
    fetch_loopback_json,
    is_high_beta_board,
    load_regime_context_cache,
    validate_loopback_base_url,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLI = "hithink-finance"
UA_HEADERS = {"User-Agent": "Mozilla/5.0"}
DEFAULT_SECTOR_HEATMAP_TIMEOUT = 10.0
PRE_MARKET_CUTOFF = dt.time(9, 30)
MARKET_CLOSE_TIME = dt.time(15, 0)

FORCED_LIMITATIONS: list[str] = [
    "T-1 昨收基线，盘中调仓未反映；无实时现金不推断总仓位与账户总回撤；无分钟序列不输出 VWAP"
]

CONCENTRATION_THRESHOLD_PCT = 50.0
ACTIVE_TURNOVER_THRESHOLD_PCT = 5.0
DRAWDOWN_ALERT_THRESHOLD_PCT = 2.5
PCT_MOVE_ALERT_THRESHOLD_PCT = 3.0


def _load_portfolio_holdings_module() -> Any:
    """Dynamically load sibling portfolio-sync/scripts/get_latest_holdings.py."""
    script_path = (
        Path(__file__).resolve().parents[2]
        / "portfolio-sync"
        / "scripts"
        / "get_latest_holdings.py"
    )
    if not script_path.is_file():
        raise FileNotFoundError(f"portfolio-sync helper not found: {script_path}")
    spec = importlib.util.spec_from_file_location("_portfolio_get_latest_holdings", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load module spec from {script_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _parse_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text or text in ("-", "--", "N/A", "null", "None"):
        return None
    try:
        parsed = float(text)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def code_to_tencent_symbol(code: str, exchange: str | None = None) -> str | None:
    """Convert 6-digit code + exchange into Tencent qt symbol (sh/sz/bj + 6 digits)."""
    clean = str(code or "").strip().upper()
    if "." in clean:
        base, suffix = clean.split(".", 1)
        exch = suffix
    else:
        base = clean
        exch = (exchange or "").upper()
        if not exch:
            if base.startswith(("92", "4", "8")):
                exch = "BJ"
            elif base.startswith(("6", "9")):
                exch = "SH"
            elif base.startswith(("0", "2", "3")):
                exch = "SZ"
    prefix_map = {"SH": "sh", "SZ": "sz", "BJ": "bj"}
    prefix = prefix_map.get(exch)
    if not prefix or len(base) != 6 or not base.isdigit():
        return None
    return f"{prefix}{base}"


def parse_tencent_stock_quotes(raw_text: str) -> dict[str, dict[str, Any]]:
    """Parse qt.gtimg.cn response into {thscode: {cur, prev, open, high, low, pct, turn}}.

    Strictly parses only real snapshot fields (f[3], f[4], f[5], f[32], f[33], f[34], f[38])
    and never invents VWAP or intraday average prices.
    """
    market_suffix = {"1": "SH", "51": "SZ", "62": "BJ"}
    out: dict[str, dict[str, Any]] = {}
    for line in raw_text.splitlines():
        if '"' not in line:
            continue
        prefix = line.split("=", 1)[0].strip()
        tx_sym = prefix[2:].lower() if prefix.startswith("v_") else ""
        fields = line.split('"')[1].split("~")
        if len(fields) < 39:
            continue
        code6 = fields[2].strip()
        if len(tx_sym) == 8 and tx_sym[:2] in ("sh", "sz", "bj"):
            thscode = f"{tx_sym[2:]}.{tx_sym[:2].upper()}"
        else:
            suffix = market_suffix.get(fields[0])
            if not suffix or len(code6) != 6:
                continue
            thscode = f"{code6}.{suffix}"
        out[thscode] = {
            "name": fields[1],
            "cur": _parse_float(fields[3]),
            "prev": _parse_float(fields[4]),
            "open": _parse_float(fields[5]),
            "pct": _parse_float(fields[32]),
            "high": _parse_float(fields[33]),
            "low": _parse_float(fields[34]),
            "turn": _parse_float(fields[38]),
            "quote_time_raw": fields[30] if len(fields) > 30 else None,
        }
    return out


def fetch_tencent_quotes(
    tx_symbols: list[str],
    *,
    timeout: float = 6.0,
) -> dict[str, dict[str, Any]]:
    if not tx_symbols:
        return {}
    url = "https://qt.gtimg.cn/q=" + ",".join(tx_symbols)
    req = urllib.request.Request(url, headers=UA_HEADERS, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("gbk", errors="replace")
    return parse_tencent_stock_quotes(raw)


def ma_cache_path(trade_date: str, runtime_dir: str | Path | None = None) -> Path:
    return resolve_runtime_dir(runtime_dir) / f"ma_cache_{trade_date}.json"


def _default_hithink_history(thscode: str, start_ms: int, end_ms: int, timeout: float = DEFAULT_HITHINK_TIMEOUT) -> list[dict[str, Any]]:
    completed = subprocess.run(
        [
            CLI, "market", "history",
            "--thscode", thscode,
            "--start-ms", str(start_ms),
            "--end-ms", str(end_ms),
            "--adjust", "forward",
            "--format", "json",
        ],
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
                items = (env.get("data") or {}).get("item")
                return items if isinstance(items, list) else []
            raise RuntimeError(str(env.get("error", "history unavailable"))[:120])
    raise RuntimeError(f"unreadable market history response for {thscode}")


def refresh_ma_cache(
    thscodes: list[str],
    *,
    trade_date: str | None = None,
    runtime_dir: str | Path | None = None,
    history_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Fetch forward-adjusted MA5/MA10/MA20 for held stocks only and persist ma_cache_YYYY-MM-DD.json."""
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    day_iso = trade_date or current.date().isoformat()
    end_dt = dt.datetime.fromisoformat(f"{day_iso}T23:59:59+08:00")
    start_dt = end_dt - dt.timedelta(days=60)
    start_ms = int(start_dt.timestamp() * 1000)
    end_ms = int(end_dt.timestamp() * 1000)

    fetcher = history_fetcher or _default_hithink_history
    unique_codes = list(dict.fromkeys(c for c in thscodes if c and "." in c))
    entries: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    for code in unique_codes:
        try:
            bars = fetcher(code, start_ms, end_ms)
            closes = [
                c
                for bar in sorted(bars, key=lambda b: b.get("date_ms", 0))
                if isinstance(bar, dict) and (c := _parse_float(bar.get("close_price"))) is not None
            ]
            entries[code] = {
                "bars_count": len(closes),
                "ma5": round(statistics.fmean(closes[-5:]), 4) if len(closes) >= 5 else None,
                "ma10": round(statistics.fmean(closes[-10:]), 4) if len(closes) >= 10 else None,
                "ma20": round(statistics.fmean(closes[-20:]), 4) if len(closes) >= 20 else None,
            }
        except Exception as exc:
            errors.append(f"{code}: {str(exc)[:100]}")

    payload = {
        "schema_version": 1,
        "trade_date": day_iso,
        "adjust": "forward",
        "generated_at": current.isoformat(timespec="seconds"),
        "stocks": entries,
        "errors": errors,
    }
    path = ma_cache_path(day_iso, runtime_dir=runtime_dir)
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return {"cache_path": str(path), **payload}


def load_ma_cache(trade_date: str, runtime_dir: str | Path | None = None) -> dict[str, dict[str, Any]]:
    path = ma_cache_path(trade_date, runtime_dir=runtime_dir)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    stocks = data.get("stocks") if isinstance(data, dict) else None
    return stocks if isinstance(stocks, dict) else {}


def _normalize_thscode(thscode: Any, code: Any, exchange: Any) -> str:
    """Normalize (thscode, code, exchange) into canonical 6-digit.EXCH form when possible."""
    raw = str(thscode or "").strip().upper()
    if "." in raw:
        return raw
    base = str(code or raw).strip().upper()
    if "." in base:
        return base
    if len(base) == 6 and base.isdigit():
        exch = str(exchange or "").strip().upper()
        if not exch:
            if base.startswith(("92", "4", "8")):
                exch = "BJ"
            elif base.startswith(("6", "9")):
                exch = "SH"
            elif base.startswith(("0", "2", "3")):
                exch = "SZ"
        if exch in ("SH", "SZ", "BJ"):
            return f"{base}.{exch}"
    return raw or base


def _resolve_prepost_expected_date(current: dt.datetime, runtime_dir: str | Path | None) -> str:
    """Expected close data date for prepost mode: trade_date after 15:00, else prev_trade_date if known."""
    today_iso = current.date().isoformat()
    local_time = current.timetz().replace(tzinfo=None)
    if local_time >= MARKET_CLOSE_TIME:
        try:
            code, info = check_trading_day(today_iso, runtime_dir=runtime_dir, allow_refresh=False)
            if code == 1 and isinstance(info.get("prev_trade_date"), str) and info["prev_trade_date"]:
                return info["prev_trade_date"]
        except Exception:
            pass
        return today_iso
    if runtime_dir is not None:
        try:
            _, info = check_trading_day(today_iso, runtime_dir=runtime_dir, allow_refresh=False)
            prev = info.get("prev_trade_date")
            if isinstance(prev, str) and prev:
                return prev
        except Exception:
            pass
    return today_iso


def _index_quadrant_payload(
    quadrant_payload: Any,
    *,
    max_date: str | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], str | None]:
    if not isinstance(quadrant_payload, dict):
        return {}, "quadrant_unavailable"
    http_status = quadrant_payload.get("http_status")
    if isinstance(http_status, int) and http_status >= 400:
        err_cat = str(quadrant_payload.get("error_category") or f"http_{http_status}").strip()
        return {}, f"quadrant_http_{http_status}:{err_cat}"
    err_cat = str(quadrant_payload.get("error_category") or "").strip().lower()
    if err_cat:
        return {}, f"quadrant_error:{err_cat}"
    if quadrant_payload.get("stale") is True:
        return {}, "quadrant_stale"
    coll_state = str(quadrant_payload.get("collection_state") or "").strip().lower()
    if coll_state in ("warming", "stale", "error", "failed"):
        return {}, f"quadrant_{coll_state}"
    provenance = quadrant_payload.get("breadth_provenance")
    if isinstance(provenance, dict) and provenance.get("membership_partial") is True:
        return {}, "membership_partial"
    if quadrant_payload.get("membership_partial") is True:
        return {}, "membership_partial"

    rows = quadrant_payload.get("rows")
    if not isinstance(rows, list) or not rows:
        return {}, "quadrant_rows_empty"

    indexed: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        pts = row.get("points")
        if not code or not isinstance(pts, list):
            continue
        sorted_pts = sorted(
            [
                p for p in pts
                if isinstance(p, dict)
                and isinstance(p.get("date"), str)
                and (max_date is None or p["date"][:10] <= max_date)
            ],
            key=lambda p: p["date"],
        )
        indexed[code] = sorted_pts
    return indexed, None


def _evaluate_holding_sector_quadrant(
    stock_boards: Any,
    quadrant_by_code: dict[str, list[dict[str, Any]]],
    *,
    quadrant_global_err: str | None,
    expected_date: str | None = None,
) -> dict[str, Any]:
    """Evaluate single-shot industry deterioration (strong_improving -> strong_weakening)."""
    base_unverified: dict[str, Any] = {
        "sector_quadrant_status": "unverified",
        "sector_quadrant_deterioration_alert": False,
        "primary_industry": None,
        "sub_industries": [],
        "prev_date": None,
        "prev_quadrant": None,
        "curr_date": None,
        "curr_quadrant": None,
        "reason": None,
    }
    if not isinstance(stock_boards, dict):
        return {**base_unverified, "reason": "stock_boards_unavailable"}
    http_status = stock_boards.get("http_status")
    if isinstance(http_status, int) and http_status >= 400:
        err_cat = str(stock_boards.get("error_category") or f"http_{http_status}").strip()
        return {**base_unverified, "reason": f"stock_boards_http_{http_status}:{err_cat}"}
    err_cat = str(stock_boards.get("error_category") or "").strip().lower()
    if err_cat in ("membership_cache_warming", "warming") or stock_boards.get("membership_refreshing") is True:
        return {**base_unverified, "reason": "membership_cache_warming"}
    if err_cat:
        return {**base_unverified, "reason": f"stock_boards_error:{err_cat}"}
    if stock_boards.get("membership_stale") is True:
        return {**base_unverified, "reason": "membership_stale"}
    if stock_boards.get("partial") is True or stock_boards.get("membership_partial") is True:
        return {**base_unverified, "reason": "membership_partial"}

    industries = stock_boards.get("industry")
    if not isinstance(industries, list) or not industries:
        return {**base_unverified, "reason": "industry_membership_empty"}

    primary_l2: dict[str, str] | None = None
    sub_l3: list[dict[str, str]] = []
    fallback_ind: dict[str, str] | None = None
    for row in industries:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        name = str(row.get("name") or code).strip()
        if not code:
            continue
        item = {"code": code, "name": name}
        if fallback_ind is None:
            fallback_ind = item
        if code.startswith("881") and code.endswith(".TI") and primary_l2 is None:
            primary_l2 = item
        elif code.startswith("884") and code.endswith(".TI"):
            sub_l3.append(item)

    chosen = primary_l2 or (sub_l3[0] if sub_l3 else fallback_ind)
    base_unverified["primary_industry"] = primary_l2 or chosen
    base_unverified["sub_industries"] = sub_l3

    if chosen is None:
        return {**base_unverified, "reason": "industry_code_missing"}
    if quadrant_global_err is not None:
        return {**base_unverified, "reason": quadrant_global_err}

    points = quadrant_by_code.get(chosen["code"])
    if not points or len(points) < 2:
        return {**base_unverified, "reason": "quadrant_points_insufficient"}

    prev_pt, curr_pt = points[-2], points[-1]
    prev_q = prev_pt.get("quadrant")
    curr_q = curr_pt.get("quadrant")
    prev_date = str(prev_pt.get("date") or "")[:10] or None
    curr_date = str(curr_pt.get("date") or "")[:10] or None

    if expected_date is not None and curr_date is not None and curr_date < expected_date:
        return {
            **base_unverified,
            "prev_date": prev_date,
            "prev_quadrant": prev_q,
            "curr_date": curr_date,
            "curr_quadrant": curr_q,
            "reason": f"quadrant_stale(curr_date={curr_date}<expected={expected_date})",
        }

    if prev_q not in VALID_QUADRANTS or curr_q not in VALID_QUADRANTS:
        return {
            **base_unverified,
            "prev_date": prev_date,
            "prev_quadrant": prev_q,
            "curr_date": curr_date,
            "curr_quadrant": curr_q,
            "reason": "quadrant_point_null_or_invalid",
        }

    deteriorated = bool(prev_q == "strong_improving" and curr_q == "strong_weakening")
    return {
        "sector_quadrant_status": "verified",
        "sector_quadrant_deterioration_alert": deteriorated,
        "primary_industry": primary_l2 or chosen,
        "sub_industries": sub_l3,
        "prev_date": prev_date,
        "prev_quadrant": prev_q,
        "curr_date": curr_date,
        "curr_quadrant": curr_q,
        "reason": None,
    }


def build_private_holdings_view(
    *,
    mode: str = "intraday",
    db_path: str | Path | None = None,
    account_id: str | None = None,
    holdings_date: str | None = None,
    allow_last_complete: bool = False,
    runtime_dir: str | Path | None = None,
    refresh_ma: bool = False,
    regime_context_path: str | Path | None = None,
    sector_heatmap_url: str | None = None,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
    history_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    stock_boards_fetcher: Callable[[str], dict[str, Any]] | None = None,
    quadrant_fetcher: Callable[[], dict[str, Any]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Assemble local-only T-1 private holdings view with live quote alerts.

    Modes:
      * `intraday` (default): strictly silent on daily regime/quadrant overlays (backward-compatible).
      * `prepost`: overlays latest close `regime_context_*.json` + `sector-heatmap` stock-boards &
        quadrant to emit targeted `style_headwind_alert` and single-shot
        `sector_quadrant_deterioration_alert`.
    """
    normalized_mode = str(mode or "intraday").strip().lower()
    if normalized_mode not in ("intraday", "prepost"):
        raise ValueError(f"unsupported mode: {mode!r} (expected 'intraday' or 'prepost')")

    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    trade_date = current.date().isoformat()
    holdings_mod = _load_portfolio_holdings_module()
    holdings_res = holdings_mod.get_latest_holdings(
        account_id=account_id,
        db_path=db_path,
        date=holdings_date,
        include_account_id=False,
        allow_last_complete=allow_last_complete,
    )

    gaps: list[str] = []
    if holdings_res.get("status") != "observed":
        reason = holdings_res.get("reason") or f"holdings_status={holdings_res.get('status')}"
        gaps.append(f"holdings_unverified_or_unavailable: {reason}")
        out_unobs: dict[str, Any] = {
            "schema_version": 1,
            "channel_boundary": "local_orca_chat_only",
            "mode": normalized_mode,
            "status": holdings_res.get("status", "unavailable"),
            "snapshot_status": "previous_known",
            "cash_unavailable": True,
            "limitations": list(FORCED_LIMITATIONS),
            "trade_date": trade_date,
            "captured_at": current.isoformat(timespec="seconds"),
            "holdings_date": holdings_res.get("date"),
            "holdings_source_time": holdings_res.get("source_time"),
            "positions": [],
            "alerts": [],
            "gaps": gaps,
        }
        return out_unobs

    if holdings_res.get("stale_newer_unverified"):
        gaps.append(
            f"stale_newer_unverified: {holdings_res.get('newer_unverified_reason', 'newer snapshot unverified')}"
        )

    raw_positions = holdings_res.get("positions") or []
    tx_symbols: list[str] = []
    thscodes: list[str] = []
    for pos in raw_positions:
        thscode = pos.get("thscode") or ""
        if thscode:
            thscodes.append(thscode)
        sym = code_to_tencent_symbol(pos.get("code", ""), pos.get("exchange"))
        if sym:
            tx_symbols.append(sym)

    quotes: dict[str, dict[str, Any]] = {}
    if tx_symbols:
        q_fn = quote_fetcher or fetch_tencent_quotes
        try:
            quotes = q_fn(tx_symbols)
        except Exception as exc:
            gaps.append(f"tencent_quote_failed: {str(exc)[:120]}")

    ma_cache_info: dict[str, Any] | None = None
    if refresh_ma and thscodes:
        try:
            ma_cache_info = refresh_ma_cache(
                thscodes,
                trade_date=trade_date,
                runtime_dir=runtime_dir,
                history_fetcher=history_fetcher,
                now=current,
            )
            ma_map = ma_cache_info.get("stocks") or {}
        except Exception as exc:
            gaps.append(f"ma_cache_refresh_failed: {str(exc)[:120]}")
            ma_map = {}
    else:
        ma_map = load_ma_cache(trade_date, runtime_dir=runtime_dir)

    # Prepost-only overlays (strictly skipped in intraday mode).
    prepost_regime_summary: dict[str, Any] | None = None
    prepost_regime_fresh = False
    prepost_expected_date = _resolve_prepost_expected_date(current, runtime_dir)
    personal_style_fit = "unverified"
    quadrant_by_code: dict[str, list[dict[str, Any]]] = {}
    quadrant_global_err: str | None = None
    sb_fn: Callable[[str], dict[str, Any]] | None = None

    if normalized_mode == "prepost":
        regime_data, regime_status, regime_err = load_regime_context_cache(
            runtime_dir,
            max_date=trade_date,
            expected_date=prepost_expected_date,
            explicit_path=regime_context_path,
            require_close_only=True,
        )
        if regime_err:
            gaps.append(regime_err)
        if isinstance(regime_data, dict):
            style = regime_data.get("style_regime") if isinstance(regime_data.get("style_regime"), dict) else {}
            tags = regime_data.get("market_tags") if isinstance(regime_data.get("market_tags"), dict) else {}
            personal_style_fit = str(style.get("personal_style_fit") or "unverified")
            prepost_regime_fresh = regime_status == "loaded"
            prepost_regime_summary = {
                "regime_context_status": regime_status,
                "as_of_trade_date": regime_data.get("as_of_trade_date"),
                "personal_style_fit": personal_style_fit if prepost_regime_fresh else "unverified",
                "microcap_stampede_risk": tags.get("microcap_stampede_risk"),
            }
        else:
            prepost_regime_summary = {
                "regime_context_status": "missing_cache",
                "as_of_trade_date": None,
                "personal_style_fit": "unverified",
                "microcap_stampede_risk": None,
            }

        base_url = validate_loopback_base_url(
            sector_heatmap_url or os.environ.get("SECTOR_HEATMAP_BASE_URL") or DEFAULT_SECTOR_HEATMAP_URL
        )
        q_loader = quadrant_fetcher or (
            lambda: fetch_loopback_json(
                f"{base_url}/api/rotation/quadrant?universe=industry&limit=400",
                timeout=DEFAULT_SECTOR_HEATMAP_TIMEOUT,
            )
        )
        sb_fn = stock_boards_fetcher or (
            lambda code: fetch_loopback_json(
                f"{base_url}/api/stock-boards?code={urllib.parse.quote(code, safe='')}",
                timeout=DEFAULT_SECTOR_HEATMAP_TIMEOUT,
            )
        )
        try:
            quad_payload = q_loader()
            quadrant_by_code, quadrant_global_err = _index_quadrant_payload(
                quad_payload,
                max_date=trade_date,
            )
            if quadrant_global_err:
                gaps.append(f"sector_quadrant_unverified: {quadrant_global_err}")
        except Exception as exc:
            quadrant_global_err = "quadrant_fetch_failed"
            gaps.append(f"sector_quadrant_fetch_failed: {str(exc)[:100]}")

    # First pass: compute live market values for weight denominator.
    live_values: list[float] = []
    for pos in raw_positions:
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        q = quotes.get(thscode) or {}
        qty = float(pos.get("quantity") or 0)
        cur = q.get("cur")
        live_mv = round(qty * cur, 2) if (cur is not None and qty > 0) else float(pos.get("value") or 0.0)
        live_values.append(max(live_mv, 0.0))

    total_stock_mv = round(sum(live_values), 2)
    positions_out: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    is_pre_market = current.timetz().replace(tzinfo=None) < PRE_MARKET_CUTOFF

    for pos, live_mv in zip(raw_positions, live_values, strict=True):
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        q = quotes.get(thscode)
        qty = pos.get("quantity", 0)
        cost = float(pos.get("cost") or 0.0)

        weight_pct = round(live_mv / total_stock_mv * 100.0, 2) if total_stock_mv > 0 else None
        concentration_alert = bool(weight_pct is not None and weight_pct > CONCENTRATION_THRESHOLD_PCT)

        cur = q.get("cur") if q else None
        prev = q.get("prev") if q else None
        open_px = q.get("open") if q else None
        high = q.get("high") if q else None
        low = q.get("low") if q else None
        pct = q.get("pct") if q else None
        turn = q.get("turn") if q else None

        if q is None:
            gaps.append(f"quote_missing: {thscode}")

        if turn is None or (is_pre_market and turn <= 0.0):
            turnover_track = "unknown"
        elif turn >= ACTIVE_TURNOVER_THRESHOLD_PCT:
            turnover_track = "active"
        else:
            turnover_track = "trend"

        drawdown_from_high_pct: float | None = None
        drawdown_alert = False
        if cur is not None and high is not None and high > 0:
            dd = (high - cur) / high * 100.0
            drawdown_from_high_pct = round(max(dd, 0.0), 4)
            drawdown_alert = drawdown_from_high_pct >= DRAWDOWN_ALERT_THRESHOLD_PCT

        pct_move_alert = bool(pct is not None and abs(pct) >= PCT_MOVE_ALERT_THRESHOLD_PCT)

        t1_est_pnl: float | None = None
        t1_est_pnl_pct: float | None = None
        if cur is not None and cost > 0:
            t1_est_pnl = round((cur - cost) * float(qty), 2)
            t1_est_pnl_pct = round((cur / cost - 1.0) * 100.0, 4)

        ma_info = ma_map.get(thscode) if isinstance(ma_map, dict) else None
        pos_alerts: list[str] = []
        if concentration_alert:
            pos_alerts.append("concentration_gt_50pct")
        if drawdown_alert:
            pos_alerts.append("intraday_drawdown_ge_2.5pct")
        if pct_move_alert:
            pos_alerts.append("day_move_abs_ge_3pct")

        flags_out: dict[str, Any] = {
            "concentration_alert": concentration_alert,
            "drawdown_alert": drawdown_alert,
            "pct_move_alert": pct_move_alert,
        }

        pos_entry: dict[str, Any] = {
            "code": pos.get("code"),
            "thscode": thscode,
            "exchange": pos.get("exchange"),
            "name": pos.get("name"),
            "quantity": qty,
            "t1_cost": cost,
            "live_market_value": live_mv,
            "weight_of_stocks_pct": weight_pct,
            "quote": {
                "cur": cur,
                "prev": prev,
                "open": open_px,
                "high": high,
                "low": low,
                "pct": pct,
                "turn": turn,
            },
            "turnover_track": turnover_track,
            "drawdown_from_high_pct": drawdown_from_high_pct,
            "t1_cost_est_pnl": t1_est_pnl,
            "t1_cost_est_pnl_pct": t1_est_pnl_pct,
            "ma": ma_info,
            "flags": flags_out,
            "alerts": pos_alerts,
        }

        if normalized_mode == "prepost":
            high_beta = is_high_beta_board(thscode)
            style_headwind_status = (
                "verified"
                if (prepost_regime_fresh and personal_style_fit != "unverified")
                else "unverified"
            )
            style_headwind_alert = bool(
                style_headwind_status == "verified"
                and personal_style_fit == "headwind"
                and (high_beta or turnover_track == "active")
            )
            flags_out["style_headwind_alert"] = style_headwind_alert
            pos_entry["style_headwind_alert"] = style_headwind_alert
            pos_entry["style_headwind_status"] = style_headwind_status
            if style_headwind_alert:
                pos_alerts.append("style_headwind_alert")

            sb_payload: Any = None
            if sb_fn is not None and thscode and "." in thscode:
                try:
                    sb_payload = sb_fn(thscode)
                except Exception as exc:
                    gaps.append(f"stock_boards_failed({thscode}): {str(exc)[:80]}")
                    sb_payload = None
            quad_eval = _evaluate_holding_sector_quadrant(
                sb_payload,
                quadrant_by_code,
                quadrant_global_err=quadrant_global_err,
                expected_date=prepost_expected_date,
            )
            if (
                isinstance(sb_payload, dict)
                and isinstance(sb_payload.get("http_status"), int)
                and sb_payload["http_status"] >= 400
            ):
                gaps.append(f"stock_boards_http_error({thscode}): {quad_eval['reason']}")
            deteriorated = bool(quad_eval["sector_quadrant_deterioration_alert"])
            flags_out["sector_quadrant_deterioration_alert"] = deteriorated
            pos_entry["sector_quadrant_deterioration_alert"] = deteriorated
            pos_entry["sector_quadrant_status"] = quad_eval["sector_quadrant_status"]
            pos_entry["sector_quadrant"] = {
                "primary_industry": quad_eval["primary_industry"],
                "sub_industries": quad_eval["sub_industries"],
                "prev_date": quad_eval["prev_date"],
                "prev_quadrant": quad_eval["prev_quadrant"],
                "curr_date": quad_eval["curr_date"],
                "curr_quadrant": quad_eval["curr_quadrant"],
                "reason": quad_eval["reason"],
            }
            if deteriorated:
                pos_alerts.append("sector_quadrant_deterioration_alert")

        for alert_code in pos_alerts:
            alerts.append({"thscode": thscode, "name": pos.get("name", ""), "type": alert_code})

        positions_out.append(pos_entry)

    result: dict[str, Any] = {
        "schema_version": 1,
        "channel_boundary": "local_orca_chat_only",
        "mode": normalized_mode,
        "status": "ok",
        "snapshot_status": "previous_known",
        "cash_unavailable": True,
        "limitations": list(FORCED_LIMITATIONS),
        "trade_date": trade_date,
        "captured_at": current.isoformat(timespec="seconds"),
        "holdings_date": holdings_res.get("date"),
        "holdings_source_time": holdings_res.get("source_time"),
        "total_stock_market_value": total_stock_mv,
        "position_count": len(positions_out),
        "ma_cache_refreshed": ma_cache_info is not None,
        "positions": positions_out,
        "alerts": alerts,
        "gaps": gaps,
        "disclaimer": "仅供理论学习和理论练习使用，不构成投资建议",
    }
    if normalized_mode == "prepost" and prepost_regime_summary is not None:
        result["regime_context_summary"] = prepost_regime_summary
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-only T-1 private holdings intraday/prepost view (Orca Chat only)")
    parser.add_argument("--mode", choices=("intraday", "prepost"), default="intraday", help="intraday (default silent) or prepost (regime + industry quadrant alerts)")
    parser.add_argument("--db", default=None, help="Path to portfolio.sqlite (default PORTFOLIO_DB)")
    parser.add_argument("--account", default=None, help="Optional account filter")
    parser.add_argument("--date", default=None, help="Optional snapshot date YYYY-MM-DD")
    parser.add_argument("--allow-last-complete", action="store_true", help="Allow fallback to prior complete snapshot")
    parser.add_argument("--runtime-dir", default=None, help="Override runtime dir for MA/regime cache")
    parser.add_argument("--refresh-ma-cache", action="store_true", help="Refresh forward-adjusted MA5/MA10/MA20 cache for held stocks")
    parser.add_argument("--regime-context", default=None, help="Optional explicit regime_context_YYYY-MM-DD.json path for --mode prepost")
    parser.add_argument("--sector-heatmap-url", default=None, help="Optional loopback sector-heatmap base URL for --mode prepost")
    args = parser.parse_args(argv)

    result = build_private_holdings_view(
        mode=args.mode,
        db_path=args.db,
        account_id=args.account,
        holdings_date=args.date,
        allow_last_complete=args.allow_last_complete,
        runtime_dir=args.runtime_dir,
        refresh_ma=args.refresh_ma_cache,
        regime_context_path=args.regime_context,
        sector_heatmap_url=args.sector_heatmap_url,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
