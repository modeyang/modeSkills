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
import statistics
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

from runtime_calendar import (
    DEFAULT_HITHINK_TIMEOUT,
    atomic_write_text,
    resolve_runtime_dir,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLI = "hithink-finance"
UA_HEADERS = {"User-Agent": "Mozilla/5.0"}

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


def build_private_holdings_view(
    *,
    db_path: str | Path | None = None,
    account_id: str | None = None,
    holdings_date: str | None = None,
    allow_last_complete: bool = False,
    runtime_dir: str | Path | None = None,
    refresh_ma: bool = False,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
    history_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Assemble local-only T-1 private holdings view with live quote alerts."""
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
        return {
            "schema_version": 1,
            "channel_boundary": "local_orca_chat_only",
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

    # First pass: compute live market values for weight denominator.
    live_values: list[float] = []
    for pos in raw_positions:
        thscode = pos.get("thscode") or pos.get("code") or ""
        q = quotes.get(thscode) or {}
        qty = float(pos.get("quantity") or 0)
        cur = q.get("cur")
        live_mv = round(qty * cur, 2) if (cur is not None and qty > 0) else float(pos.get("value") or 0.0)
        live_values.append(max(live_mv, 0.0))

    total_stock_mv = round(sum(live_values), 2)
    positions_out: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []

    for pos, live_mv in zip(raw_positions, live_values, strict=True):
        thscode = pos.get("thscode") or pos.get("code") or ""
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

        turnover_track = (
            "active"
            if (turn is not None and turn >= ACTIVE_TURNOVER_THRESHOLD_PCT)
            else ("trend" if turn is not None else "unknown")
        )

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
        for alert_code in pos_alerts:
            alerts.append({"thscode": thscode, "name": pos.get("name", ""), "type": alert_code})

        positions_out.append({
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
            "flags": {
                "concentration_alert": concentration_alert,
                "drawdown_alert": drawdown_alert,
                "pct_move_alert": pct_move_alert,
            },
            "alerts": pos_alerts,
        })

    return {
        "schema_version": 1,
        "channel_boundary": "local_orca_chat_only",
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local-only T-1 private holdings intraday view (Orca Chat only)")
    parser.add_argument("--db", default=None, help="Path to portfolio.sqlite (default PORTFOLIO_DB)")
    parser.add_argument("--account", default=None, help="Optional account filter")
    parser.add_argument("--date", default=None, help="Optional snapshot date YYYY-MM-DD")
    parser.add_argument("--allow-last-complete", action="store_true", help="Allow fallback to prior complete snapshot")
    parser.add_argument("--runtime-dir", default=None, help="Override runtime dir for MA cache")
    parser.add_argument("--refresh-ma-cache", action="store_true", help="Refresh forward-adjusted MA5/MA10/MA20 cache for held stocks")
    args = parser.parse_args(argv)

    result = build_private_holdings_view(
        db_path=args.db,
        account_id=args.account,
        holdings_date=args.date,
        allow_last_complete=args.allow_last_complete,
        runtime_dir=args.runtime_dir,
        refresh_ma=args.refresh_ma_cache,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
