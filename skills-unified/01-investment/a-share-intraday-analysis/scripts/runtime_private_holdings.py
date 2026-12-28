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
import contextlib
import datetime as dt
import fcntl
import importlib.util
import json
import math
import os
import statistics
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo

from runtime_calendar import (
    DEFAULT_HITHINK_TIMEOUT,
    _is_inside_git_repo,
    atomic_write_text,
    check_trading_day,
    ensure_private_dir,
    normalize_date_str,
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
DEFAULT_OVERRIDES_FILENAME = "intraday_position_overrides.json"
EX_DIVIDEND_NAME_PREFIXES: tuple[str, ...] = ("XD", "XR", "DR")
EX_DIVIDEND_GAP_RATIO_THRESHOLD = 0.01
HS300_TENCENT_SYMBOL = "sh000300"
HS300_THSCODE = "000300.SH"
OPPORTUNITY_COST_TIMEOUT = 3.0
OPPORTUNITY_COST_DISCLAIMER = "仅供机会成本对照，红灯/未脱红前禁追高"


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


def _parse_positive_float(value: Any) -> float | None:
    parsed = _parse_float(value)
    if parsed is None or parsed <= 0.0:
        return None
    return parsed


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
    """Parse qt.gtimg.cn response into {thscode: {cur, prev, open, high, low, pct, turn, limit_up_price, limit_down_price, ...}}.

    Strictly parses only real snapshot fields (f[3], f[4], f[5], f[32], f[33], f[34], f[38],
    f[44] float market cap in 1e8 CNY, f[47] real limit-up price, f[48] real limit-down price)
    and never invents VWAP, intraday average prices, or guessed limit prices (<=0 falls back to None).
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
        float_mkt_cap_yi = _parse_positive_float(fields[44]) if len(fields) > 44 else None
        limit_up_price = _parse_positive_float(fields[47]) if len(fields) > 47 else None
        limit_down_price = _parse_positive_float(fields[48]) if len(fields) > 48 else None
        cur_val = _parse_positive_float(fields[3])
        prev_val = _parse_positive_float(fields[4])
        pct_val = _parse_float(fields[32])
        if pct_val is None and cur_val is not None and prev_val is not None:
            pct_val = round((cur_val / prev_val - 1.0) * 100.0, 4)
        out[thscode] = {
            "name": fields[1],
            "cur": cur_val,
            "prev": prev_val,
            "open": _parse_positive_float(fields[5]),
            "pct": pct_val,
            "high": _parse_positive_float(fields[33]),
            "low": _parse_positive_float(fields[34]),
            "turn": _parse_float(fields[38]),
            "float_mkt_cap_yi": float_mkt_cap_yi,
            "limit_up_price": limit_up_price,
            "limit_down_price": limit_down_price,
            "limit_price_source": (
                "tencent_qt_f47_f48"
                if (limit_up_price is not None or limit_down_price is not None)
                else "unavailable"
            ),
            "quote_time_raw": fields[30] if len(fields) > 30 else None,
        }
    return out


def detect_ex_dividend_gap(
    pos: dict[str, Any],
    quote: dict[str, Any] | None,
    ma_info: dict[str, Any] | None = None,
    *,
    snapshot_is_prev_session: bool = True,
) -> tuple[bool, str | None]:
    """Detect ex-dividend / ex-rights gap so unadjusted cost lines never fire false alerts.

    If the user explicitly overrode today's cost (`cost_overridden=True`), cost is already
    post-adjustment so `cost_unadjusted_ex_dividend` is False.
    Signals (any triggers `cost_unadjusted_ex_dividend=True`):
      1. Exchange name prefix XD / XR / DR on live quote or position name.
      2. Explicit `ex_dividend=True` marker on quote.
      3. Live exchange `prev` (ex-dividend reference close) drops >= 1% below prior raw close
         (`ma_info.prev_close_for_ex_div`, or T-1 position snapshot `price` when snapshot is T-1).
    """
    if isinstance(pos, dict) and pos.get("cost_overridden") is True:
        return False, None

    if isinstance(quote, dict) and quote.get("ex_dividend") is True:
        return True, "explicit_ex_dividend_flag"

    for candidate_name in (
        (quote or {}).get("name") if isinstance(quote, dict) else None,
        pos.get("name") if isinstance(pos, dict) else None,
    ):
        if isinstance(candidate_name, str):
            upper_name = candidate_name.strip().upper()
            if upper_name.startswith(EX_DIVIDEND_NAME_PREFIXES):
                return True, f"name_prefix:{upper_name[:2]}"

    quote_prev = _parse_positive_float((quote or {}).get("prev")) if isinstance(quote, dict) else None
    ref_prev_close: float | None = None
    if isinstance(ma_info, dict):
        ref_prev_close = _parse_positive_float(ma_info.get("prev_close_for_ex_div"))
    if ref_prev_close is None and snapshot_is_prev_session and isinstance(pos, dict):
        ref_prev_close = _parse_positive_float(pos.get("price"))

    if quote_prev is not None and ref_prev_close is not None:
        gap_ratio = (ref_prev_close - quote_prev) / ref_prev_close
        if gap_ratio >= EX_DIVIDEND_GAP_RATIO_THRESHOLD:
            return True, f"prev_close_drop_pct={round(gap_ratio * 100.0, 2)}"

    return False, None


def resolve_overrides_path(
    overrides_path: str | Path | None = None,
    *,
    runtime_dir: str | Path | None = None,
) -> Path:
    """Resolve intraday position overrides JSON path (strictly outside any Git repo)."""
    if overrides_path is not None:
        target = Path(overrides_path).expanduser().resolve()
        if _is_inside_git_repo(target):
            raise ValueError(f"overrides path must be outside any git repository: {target}")
        return target
    return resolve_runtime_dir(runtime_dir) / DEFAULT_OVERRIDES_FILENAME


@contextlib.contextmanager
def _overrides_lock(path: Path) -> Iterator[None]:
    ensure_private_dir(path.parent)
    lock_path = path.parent / ".overrides.lock"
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


def _read_overrides_file_unlocked(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def load_active_overrides(
    trade_date: str,
    *,
    overrides_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> tuple[dict[str, dict[str, Any]], bool]:
    """Load same-day active position overrides; prior-day entries automatically expire."""
    path = resolve_overrides_path(overrides_path, runtime_dir=runtime_dir)
    if not path.parent.exists():
        return {}, False
    with _overrides_lock(path):
        data = _read_overrides_file_unlocked(path)
    if not isinstance(data, dict):
        return {}, False
    file_date = str(data.get("trade_date") or "").strip()
    if file_date != trade_date:
        return {}, bool(file_date)
    raw_map = data.get("overrides")
    if not isinstance(raw_map, dict):
        return {}, False
    active: dict[str, dict[str, Any]] = {}
    for key, entry in raw_map.items():
        if not isinstance(entry, dict):
            continue
        thscode = _normalize_thscode(entry.get("thscode") or key, entry.get("code"), entry.get("exchange"))
        if thscode:
            active[thscode] = dict(entry)
    return active, False


def apply_position_overrides(
    raw_positions: list[dict[str, Any]],
    overrides: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge same-day active overrides (clear/add/update) over T-1 positions in memory."""
    if not overrides:
        return [{**dict(pos), "override_applied": bool(pos.get("override_applied", False))} for pos in raw_positions]

    merged: list[dict[str, Any]] = []
    seen_codes: set[str] = set()
    for pos in raw_positions:
        entry = dict(pos)
        thscode = _normalize_thscode(entry.get("thscode"), entry.get("code"), entry.get("exchange"))
        ov = overrides.get(thscode)
        if ov is None:
            entry["override_applied"] = bool(entry.get("override_applied", False))
            merged.append(entry)
            if thscode:
                seen_codes.add(thscode)
            continue

        action = str(ov.get("action") or "").strip().lower()
        if action == "clear":
            seen_codes.add(thscode)
            continue

        if action in ("update", "add"):
            if ov.get("quantity") is not None:
                entry["quantity"] = ov["quantity"]
                ref_px = _parse_positive_float(entry.get("price")) or _parse_positive_float(ov.get("cost")) or _parse_positive_float(entry.get("cost"))
                if ref_px is not None:
                    entry["value"] = round(float(ov["quantity"]) * ref_px, 2)
            if ov.get("cost") is not None:
                entry["cost"] = ov["cost"]
                entry["cost_overridden"] = True
            if action == "add":
                entry["intraday_added"] = True
            entry["thscode"] = thscode
            if "." in thscode and not entry.get("code"):
                entry["code"] = thscode.split(".", 1)[0]
            if "." in thscode and not entry.get("exchange"):
                entry["exchange"] = thscode.split(".", 1)[1]
            entry["override_applied"] = True
            merged.append(entry)
            seen_codes.add(thscode)
        else:
            entry["override_applied"] = bool(entry.get("override_applied", False))
            merged.append(entry)
            if thscode:
                seen_codes.add(thscode)

    for thscode, ov in overrides.items():
        if thscode in seen_codes:
            continue
        action = str(ov.get("action") or "").strip().lower()
        if action != "add":
            continue
        code6, exch = thscode.split(".", 1) if "." in thscode else (thscode, "")
        qty = ov.get("quantity")
        cost = ov.get("cost")
        merged.append({
            "code": str(ov.get("code") or code6),
            "thscode": thscode,
            "exchange": str(ov.get("exchange") or exch),
            "name": str(ov.get("name") or ""),
            "quantity": qty if qty is not None else 0,
            "cost": cost if cost is not None else 0.0,
            "price": None,
            "value": round(float(qty or 0) * float(cost or 0.0), 2) if (qty and cost) else 0.0,
            "override_applied": True,
            "intraday_added": True,
            "cost_overridden": cost is not None,
        })
    return merged


def _refresh_single_code_ma_cache(
    thscode: str,
    *,
    trade_date: str,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    overrides_path: Path | None = None,
    explicit_overrides_path: bool = False,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Best-effort single-stock ma_cache refresh via runtime_intraday_sentinel (bar_date < trade_date)."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import runtime_intraday_sentinel as ris  # noqa: PLC0415

        # Priority: explicit state_dir > MODEBOT_SENTINEL_DIR > runtime_dir/sentinel > explicit overrides_path.parent/sentinel
        if state_dir is not None:
            resolved_state_dir: str | Path | None = state_dir
        elif os.environ.get("MODEBOT_SENTINEL_DIR"):
            resolved_state_dir = os.environ["MODEBOT_SENTINEL_DIR"]
        elif runtime_dir is not None:
            resolved_state_dir = Path(runtime_dir).expanduser().resolve() / "sentinel"
        elif explicit_overrides_path and overrides_path is not None:
            resolved_state_dir = overrides_path.parent / "sentinel"
        else:
            resolved_state_dir = None

        res = ris.refresh_ma_cache(
            trade_date=trade_date,
            codes=[thscode],
            state_dir=resolved_state_dir,
            runtime_dir=runtime_dir,
            merge_existing=True,
            now=now,
        )
        gaps = res.get("gaps") or []
        has_entry = isinstance(res.get("positions"), dict) and thscode in res["positions"]
        return {
            "status": "ok" if has_entry and not gaps else "partial",
            "cache_path": res.get("cache_path"),
            "gaps": list(gaps),
        }
    except Exception as exc:
        return {"status": "failed", "gap": f"ma_cache_single_refresh_failed({thscode}): {str(exc)[:120]}"}


def _clear_single_code_sentinel_state(
    thscode: str,
    *,
    trade_date: str,
    state_dir: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    overrides_path: Path | None = None,
    explicit_overrides_path: bool = False,
    only_peak: bool = False,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Best-effort purge of sentinel cooldowns/peak/pending alerts when a position is cleared or re-costed."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import runtime_intraday_sentinel as ris  # noqa: PLC0415

        if state_dir is not None:
            resolved_state_dir: str | Path | None = state_dir
        elif os.environ.get("MODEBOT_SENTINEL_DIR"):
            resolved_state_dir = os.environ["MODEBOT_SENTINEL_DIR"]
        elif runtime_dir is not None:
            resolved_state_dir = Path(runtime_dir).expanduser().resolve() / "sentinel"
        elif explicit_overrides_path and overrides_path is not None:
            resolved_state_dir = overrides_path.parent / "sentinel"
        else:
            resolved_state_dir = None

        return ris.clear_position_state(
            thscode,
            trade_date=trade_date,
            state_dir=resolved_state_dir,
            runtime_dir=runtime_dir,
            only_peak=only_peak,
            now=now,
        )
    except Exception as exc:
        return {"status": "failed", "gap": f"sentinel_state_clear_failed({thscode}): {str(exc)[:120]}"}


def manage_position_override(
    *,
    action: str,
    code: str | None = None,
    qty: int | None = None,
    cost: float | None = None,
    trade_date: str | None = None,
    overrides_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    state_dir: str | Path | None = None,
    now: dt.datetime | None = None,
    ma_refresher: Callable[[str, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Atomic same-day position override CLI handler (never modifies portfolio.sqlite)."""
    norm_action = str(action or "").strip().lower()
    if norm_action not in ("clear", "add", "update", "list"):
        raise ValueError(f"unsupported override action: {action!r}")

    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    if trade_date is not None:
        norm_dt = normalize_date_str(trade_date)
        if not norm_dt:
            raise ValueError(f"invalid trade_date: {trade_date!r}")
        day_iso = norm_dt[0]
    else:
        day_iso = current.date().isoformat()

    path = resolve_overrides_path(overrides_path, runtime_dir=runtime_dir)

    if norm_action == "list":
        active, expired_ignored = load_active_overrides(day_iso, overrides_path=path)
        return {
            "schema_version": 1,
            "action": "list",
            "trade_date": day_iso,
            "overrides_path": str(path),
            "expired_ignored": expired_ignored,
            "count": len(active),
            "overrides": active,
            "gaps": [],
        }

    thscode = _normalize_thscode(code, code, None)
    if not thscode or "." not in thscode:
        raise ValueError(f"valid 6-digit security --code is required for action={norm_action!r}: got {code!r}")
    code6, exch = thscode.split(".", 1)
    if len(code6) != 6 or not code6.isdigit() or exch not in ("SH", "SZ", "BJ"):
        raise ValueError(f"invalid A-share security code: {code!r}")

    if qty is not None and (isinstance(qty, bool) or int(qty) <= 0):
        raise ValueError(f"--qty must be a positive integer: got {qty!r}")
    if cost is not None:
        parsed_cost = _parse_positive_float(cost)
        if parsed_cost is None:
            raise ValueError(f"--cost must be a positive finite number: got {cost!r}")
    else:
        parsed_cost = None

    if norm_action == "clear" and (qty is not None or parsed_cost is not None):
        raise ValueError("action='clear' does not accept --qty or --cost")
    if norm_action == "update" and qty is None and parsed_cost is None:
        raise ValueError("action='update' requires at least one of --qty or --cost")

    ts_iso = current.isoformat(timespec="seconds")
    with _overrides_lock(path):
        existing_data = _read_overrides_file_unlocked(path)
        if isinstance(existing_data, dict) and str(existing_data.get("trade_date") or "").strip() == day_iso:
            raw_ov = existing_data.get("overrides")
            overrides_map = dict(raw_ov) if isinstance(raw_ov, dict) else {}
        else:
            overrides_map = {}

        entry: dict[str, Any] = {
            "action": norm_action,
            "code": code6,
            "thscode": thscode,
            "exchange": exch,
            "updated_at": ts_iso,
        }
        if norm_action == "update":
            prev_entry = overrides_map.get(thscode) if isinstance(overrides_map.get(thscode), dict) else {}
            if prev_entry.get("action") == "add":
                entry["action"] = "add"
            entry["quantity"] = int(qty) if qty is not None else prev_entry.get("quantity")
            entry["cost"] = parsed_cost if parsed_cost is not None else prev_entry.get("cost")
        elif norm_action == "add":
            if qty is not None:
                entry["quantity"] = int(qty)
            if parsed_cost is not None:
                entry["cost"] = parsed_cost

        overrides_map[thscode] = entry
        payload = {
            "schema_version": 1,
            "trade_date": day_iso,
            "updated_at": ts_iso,
            "overrides": overrides_map,
        }
        atomic_write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")

    gaps: list[str] = []
    ma_refresh_info: dict[str, Any] | None = None
    sentinel_clear_info: dict[str, Any] | None = None
    if norm_action == "clear":
        sentinel_clear_info = _clear_single_code_sentinel_state(
            thscode,
            trade_date=day_iso,
            state_dir=state_dir,
            runtime_dir=runtime_dir,
            overrides_path=path,
            explicit_overrides_path=overrides_path is not None,
            now=current,
        )
        if isinstance(sentinel_clear_info, dict) and sentinel_clear_info.get("gap"):
            gaps.append(str(sentinel_clear_info["gap"]))
    elif norm_action == "update" and parsed_cost is not None:
        sentinel_clear_info = _clear_single_code_sentinel_state(
            thscode,
            trade_date=day_iso,
            state_dir=state_dir,
            runtime_dir=runtime_dir,
            overrides_path=path,
            explicit_overrides_path=overrides_path is not None,
            only_peak=True,
            now=current,
        )
        if isinstance(sentinel_clear_info, dict) and sentinel_clear_info.get("gap"):
            gaps.append(str(sentinel_clear_info["gap"]))
    elif norm_action == "add":
        if ma_refresher is not None:
            try:
                ma_refresh_info = ma_refresher(thscode, day_iso)
            except Exception as exc:
                ma_refresh_info = {"status": "failed", "gap": f"ma_cache_single_refresh_failed({thscode}): {str(exc)[:120]}"}
        else:
            ma_refresh_info = _refresh_single_code_ma_cache(
                thscode,
                trade_date=day_iso,
                state_dir=state_dir,
                runtime_dir=runtime_dir,
                overrides_path=path,
                explicit_overrides_path=overrides_path is not None,
                now=current,
            )
        if isinstance(ma_refresh_info, dict):
            if ma_refresh_info.get("gap"):
                gaps.append(str(ma_refresh_info["gap"]))
            for g in ma_refresh_info.get("gaps") or []:
                gaps.append(str(g))

    result: dict[str, Any] = {
        "schema_version": 1,
        "action": norm_action,
        "trade_date": day_iso,
        "thscode": thscode,
        "overrides_path": str(path),
        "entry": entry,
        "count": len(overrides_map),
        "overrides": overrides_map,
        "gaps": gaps,
    }
    if ma_refresh_info is not None:
        result["ma_cache_refresh"] = ma_refresh_info
    if sentinel_clear_info is not None:
        result["sentinel_state_clear"] = sentinel_clear_info
    return result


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


def extract_hs300_pct(quotes: dict[str, dict[str, Any]] | None) -> float | None:
    """Extract live HS300 intraday pct from Tencent quote map (fail-safe None if missing or cur<=0)."""
    if not isinstance(quotes, dict):
        return None
    hq = quotes.get(HS300_THSCODE) or quotes.get(HS300_TENCENT_SYMBOL)
    if not isinstance(hq, dict):
        return None
    cur = _parse_positive_float(hq.get("cur"))
    if cur is None:
        return None
    pct = _parse_float(hq.get("pct"))
    if pct is None:
        prev = _parse_positive_float(hq.get("prev"))
        if prev is not None:
            pct = (cur / prev - 1.0) * 100.0
    return round(pct, 4) if pct is not None else None


def compute_portfolio_day_performance(
    positions: list[dict[str, Any]],
    quotes: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    """Compute holdings-MV-only total market value and prev-close-MV weighted intraday return.

    Strictly excludes suspended/unopened positions (`cur <= 0`) from intraday return/PnL aggregation
    while keeping fallback prior value in `total_holdings_mv` so active weights are not inflated.
    """
    qmap = quotes if isinstance(quotes, dict) else {}
    total_holdings_mv = 0.0
    prev_mv_weighted_pct_sum = 0.0
    prev_mv_sum = 0.0
    day_pnl_sum = 0.0
    valid_position_count = 0

    for pos in positions:
        if not isinstance(pos, dict):
            continue
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        q = qmap.get(thscode) if thscode else None
        if not isinstance(q, dict):
            q = pos.get("quote") if isinstance(pos.get("quote"), dict) else {}
        qty = _parse_positive_float(pos.get("quantity"))
        cur = _parse_positive_float(q.get("cur"))
        prev = _parse_positive_float(q.get("prev"))
        pct = _parse_float(q.get("pct"))
        if pct is None and cur is not None and prev is not None:
            pct = (cur / prev - 1.0) * 100.0

        if cur is not None and qty is not None:
            total_holdings_mv += cur * qty
        else:
            fallback_mv = _parse_positive_float(pos.get("live_market_value")) or _parse_positive_float(pos.get("value"))
            if fallback_mv is None and qty is not None:
                ref_px = _parse_positive_float(pos.get("price"))
                if ref_px is not None:
                    fallback_mv = ref_px * qty
            if fallback_mv is not None:
                total_holdings_mv += fallback_mv

        if cur is not None and prev is not None and pct is not None and qty is not None:
            prev_mv = prev * qty
            prev_mv_sum += prev_mv
            prev_mv_weighted_pct_sum += prev_mv * pct
            day_pnl_sum += (cur - prev) * qty
            valid_position_count += 1

    portfolio_day_pct = (
        round(prev_mv_weighted_pct_sum / prev_mv_sum, 4)
        if (valid_position_count > 0 and prev_mv_sum > 0.0)
        else None
    )
    portfolio_day_pnl = round(day_pnl_sum, 2) if valid_position_count > 0 else None
    return {
        "weight_basis": "holdings_mv_only",
        "total_holdings_mv": round(total_holdings_mv, 2),
        "valid_position_count": valid_position_count,
        "portfolio_day_pct": portfolio_day_pct,
        "portfolio_day_pnl": portfolio_day_pnl,
    }


def _is_sealed_board_row(row: dict[str, Any]) -> bool:
    """Detect explicitly sealed/untradable limit-up industry boards from :18975 metadata."""
    for flag in ("sealed_limit_up", "all_limit_up", "is_sealed", "limit_up_sealed"):
        if row.get(flag) is True:
            return True
    if row.get("tradable") is False:
        return True
    ratio = _parse_float(row.get("limit_up_ratio"))
    if ratio is not None and ratio >= 0.99:
        return True
    up_limit = _parse_float(row.get("up_limit_count"))
    member_cnt = _parse_float(row.get("member_count"))
    if up_limit is not None and member_cnt is not None and member_cnt > 0 and up_limit >= member_cnt:
        return True
    return False


def _extract_shanghai_date_str(raw_ts: Any) -> str | None:
    if not isinstance(raw_ts, str) or not raw_ts.strip():
        return None
    text = raw_ts.strip()
    if len(text) == 10 and text[4:5] == "-" and text[7:8] == "-":
        return text
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.date().isoformat()
    return parsed.astimezone(SHANGHAI).date().isoformat()


def build_opportunity_cost_summary(
    positions: list[dict[str, Any]],
    *,
    quotes: dict[str, dict[str, Any]] | None = None,
    hs300_pct: float | None = None,
    boards_payload: Any = None,
    boards_error: str | None = None,
    trade_date: str | None = None,
    top_n: int = 3,
) -> dict[str, Any]:
    """Compare holdings-MV-weighted intraday return vs HS300 and :18975 top non-sealed industries.

    Gracefully degrades to `unavailable` with explicit `gaps` whenever :18975 or HS300 is unavailable
    or when :18975 snapshot date lags behind `trade_date`.
    """
    perf = compute_portfolio_day_performance(positions, quotes)
    port_pct = perf["portfolio_day_pct"]
    resolved_hs300_pct = hs300_pct if hs300_pct is not None else extract_hs300_pct(quotes)
    alpha_vs_hs300 = (
        round(port_pct - resolved_hs300_pct, 4)
        if (port_pct is not None and resolved_hs300_pct is not None)
        else None
    )

    gaps: list[str] = []
    if port_pct is None:
        gaps.append("opportunity_cost_portfolio_return_unavailable")
    if resolved_hs300_pct is None:
        gaps.append("opportunity_cost_hs300_unavailable")

    boards_status = "unavailable"
    boards_source: str | None = None
    top_industries: list[dict[str, Any]] = []
    excluded_sealed_count = 0

    boards_obs_date: str | None = None
    if isinstance(boards_payload, dict):
        for ts_key in ("observed_at", "as_of", "snapshot_time"):
            d_str = _extract_shanghai_date_str(boards_payload.get(ts_key))
            if d_str is not None:
                boards_obs_date = d_str
                break

    if boards_error:
        gaps.append(f"opportunity_cost_boards_unavailable: {str(boards_error)[:120]}")
    elif not isinstance(boards_payload, dict):
        gaps.append("opportunity_cost_boards_unavailable: payload_missing_or_invalid")
    elif isinstance(boards_payload.get("http_status"), int) and boards_payload["http_status"] >= 400:
        gaps.append(f"opportunity_cost_boards_unavailable: http_{boards_payload['http_status']}")
    elif str(boards_payload.get("error_category") or "").strip():
        gaps.append(f"opportunity_cost_boards_unavailable: {str(boards_payload['error_category']).strip()[:80]}")
    elif (
        boards_payload.get("stale") is True
        or (isinstance(boards_payload.get("stale"), str) and boards_payload["stale"].strip().lower() in ("true", "1", "yes"))
    ):
        gaps.append("opportunity_cost_boards_unavailable: stale_snapshot")
    elif str(boards_payload.get("collection_state") or "").strip().lower() in ("warming", "stale", "error", "failed"):
        gaps.append(
            f"opportunity_cost_boards_unavailable: {str(boards_payload['collection_state']).strip().lower()}"
        )
    elif trade_date is not None and boards_obs_date is not None and boards_obs_date < trade_date:
        gaps.append(f"opportunity_cost_boards_unavailable: stale_date({boards_obs_date}<{trade_date})")
    else:
        raw_rows: list[Any] = []
        if isinstance(boards_payload.get("rows"), list):
            raw_rows = boards_payload["rows"]
            boards_source = "sector_heatmap_boards"

        parsed_rows: list[dict[str, Any]] = []
        for row in raw_rows:
            if not isinstance(row, dict):
                continue
            if _is_sealed_board_row(row):
                excluded_sealed_count += 1
                continue
            pct_val = _parse_float(row.get("change_pct"))
            if pct_val is None:
                continue
            parsed_rows.append({
                "code": row.get("code") or row.get("symbol"),
                "name": row.get("name") or row.get("code") or "",
                "change_pct": round(pct_val, 4),
                "metric_kind": "change_pct",
                "gap_vs_portfolio_pp": (
                    round(pct_val - port_pct, 4)
                    if port_pct is not None
                    else None
                ),
            })

        parsed_rows.sort(key=lambda r: r["change_pct"], reverse=True)
        top_industries = parsed_rows[: max(1, int(top_n))]
        if top_industries:
            boards_status = "ok"
        else:
            gaps.append("opportunity_cost_boards_unavailable: no_valid_non_sealed_industry_rows")

    if port_pct is not None and resolved_hs300_pct is not None and boards_status == "ok":
        status = "ok"
    elif port_pct is not None or resolved_hs300_pct is not None or boards_status == "ok":
        status = "partial"
    else:
        status = "unavailable"

    return {
        "status": status,
        "weight_basis": "holdings_mv_only",
        "portfolio_day_pct": port_pct,
        "portfolio_day_pnl": perf["portfolio_day_pnl"],
        "valid_position_count": perf["valid_position_count"],
        "hs300_pct": resolved_hs300_pct,
        "alpha_vs_hs300_pp": alpha_vs_hs300,
        "boards_status": boards_status,
        "boards_source": boards_source,
        "excluded_sealed_count": excluded_sealed_count,
        "top_leading_industries": top_industries,
        "disclaimer": OPPORTUNITY_COST_DISCLAIMER,
        "gaps": gaps,
    }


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
    # Merge legacy runtime_dir ma_cache with sentinel ma_cache (sentinel takes precedence).
    merged: dict[str, dict[str, Any]] = {}
    candidates = [
        ma_cache_path(trade_date, runtime_dir=runtime_dir),
        resolve_runtime_dir(runtime_dir) / "sentinel" / f"ma_cache_{trade_date}.json",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        stocks = data.get("positions") if isinstance(data.get("positions"), dict) else data.get("stocks")
        if isinstance(stocks, dict):
            merged.update(stocks)
    return merged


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
    overrides_path: str | Path | None = None,
    refresh_ma: bool = False,
    regime_context_path: str | Path | None = None,
    sector_heatmap_url: str | None = None,
    with_opportunity_cost: bool = False,
    quote_fetcher: Callable[[list[str]], dict[str, dict[str, Any]]] | None = None,
    history_fetcher: Callable[[str, int, int], list[dict[str, Any]]] | None = None,
    stock_boards_fetcher: Callable[[str], dict[str, Any]] | None = None,
    quadrant_fetcher: Callable[[], dict[str, Any]] | None = None,
    boards_fetcher: Callable[[], dict[str, Any]] | None = None,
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

    active_overrides, _ = load_active_overrides(
        trade_date,
        overrides_path=overrides_path,
        runtime_dir=runtime_dir,
    )
    raw_positions = apply_position_overrides(holdings_res.get("positions") or [], active_overrides)
    tx_symbols: list[str] = []
    thscodes: list[str] = []
    for pos in raw_positions:
        thscode = _normalize_thscode(pos.get("thscode"), pos.get("code"), pos.get("exchange"))
        if thscode:
            thscodes.append(thscode)
        sym = code_to_tencent_symbol(pos.get("code", "") or thscode, pos.get("exchange"))
        if sym:
            tx_symbols.append(sym)
    if with_opportunity_cost and HS300_TENCENT_SYMBOL not in tx_symbols:
        tx_symbols.append(HS300_TENCENT_SYMBOL)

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
        cur = _parse_positive_float(q.get("cur"))
        live_mv = round(qty * cur, 2) if (cur is not None and qty > 0) else float(pos.get("value") or 0.0)
        live_values.append(max(live_mv, 0.0))

    # Determine whether T-1 holdings snapshot aligns with prev_trade_date (prevents T-N false ex-div gap).
    holdings_snap_date = str(holdings_res.get("date") or "")[:10]
    snapshot_is_prev_session = True
    try:
        cal_rc, cal_info = check_trading_day(trade_date, runtime_dir=runtime_dir, allow_refresh=False, now=current)
        prev_td = cal_info.get("prev_trade_date") if cal_rc in (0, 1) else None
        if isinstance(prev_td, str) and prev_td and holdings_snap_date and holdings_snap_date < prev_td:
            snapshot_is_prev_session = False
    except Exception:
        pass

    # Warn if any `update` override targeted a symbol not present in T-1 holdings.
    present_codes = {
        _normalize_thscode(p.get("thscode"), p.get("code"), p.get("exchange"))
        for p in raw_positions
    }
    for ov_code, ov_entry in active_overrides.items():
        if str(ov_entry.get("action") or "").lower() == "update" and ov_code not in present_codes:
            gaps.append(f"override_update_target_not_in_holdings: {ov_code}")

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

        cur = _parse_positive_float(q.get("cur")) if q else None
        prev = _parse_positive_float(q.get("prev")) if q else None
        open_px = _parse_positive_float(q.get("open")) if q else None
        high = _parse_positive_float(q.get("high")) if q else None
        low = _parse_positive_float(q.get("low")) if q else None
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
        is_ex_div, ex_div_reason = detect_ex_dividend_gap(
            pos,
            q,
            ma_info,
            snapshot_is_prev_session=snapshot_is_prev_session,
        )
        below_cost_alert = bool(not is_ex_div and cur is not None and cur > 0 and cost > 0 and cur < cost)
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
            "cost_unadjusted_ex_dividend": is_ex_div,
            "below_cost_alert": below_cost_alert,
        }

        display_name = pos.get("name") or (q.get("name") if isinstance(q, dict) else "") or ""
        pos_entry: dict[str, Any] = {
            "code": pos.get("code"),
            "thscode": thscode,
            "exchange": pos.get("exchange"),
            "name": display_name,
            "quantity": qty,
            "t1_cost": cost,
            "override_applied": bool(pos.get("override_applied", False)),
            "cost_unadjusted_ex_dividend": is_ex_div,
            "ex_dividend_reason": ex_div_reason,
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
                "limit_up_price": q.get("limit_up_price") if isinstance(q, dict) else None,
                "limit_down_price": q.get("limit_down_price") if isinstance(q, dict) else None,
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
            alerts.append({"thscode": thscode, "name": display_name, "type": alert_code})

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

    if with_opportunity_cost:
        boards_payload: Any = None
        boards_error: str | None = None
        if boards_fetcher is not None:
            try:
                boards_payload = boards_fetcher()
            except Exception as exc:
                boards_error = str(exc)[:120]
        else:
            try:
                opp_base_url = validate_loopback_base_url(
                    sector_heatmap_url
                    or os.environ.get("SECTOR_HEATMAP_BASE_URL")
                    or DEFAULT_SECTOR_HEATMAP_URL
                )
                boards_payload = fetch_loopback_json(
                    f"{opp_base_url}/api/boards?kind=industry",
                    timeout=min(DEFAULT_SECTOR_HEATMAP_TIMEOUT, OPPORTUNITY_COST_TIMEOUT),
                )
            except Exception as exc:
                boards_error = str(exc)[:120]

        opp_summary = build_opportunity_cost_summary(
            raw_positions,
            quotes=quotes,
            boards_payload=boards_payload,
            boards_error=boards_error,
            trade_date=trade_date,
        )
        result["opportunity_cost_summary"] = opp_summary
        for og in opp_summary.get("gaps") or []:
            if og not in gaps:
                gaps.append(og)

    return result


def _run_override_cli(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="runtime_private_holdings.py override",
        description="Manage same-day intraday position overrides (auto-expires next day; never touches portfolio.sqlite)",
    )
    parser.add_argument("--action", choices=("clear", "add", "update", "list"), required=True)
    parser.add_argument("--code", default=None, help="6-digit A-share code or thscode (e.g. 000001 or 000001.SZ)")
    parser.add_argument("--qty", type=int, default=None, help="Position quantity (positive integer)")
    parser.add_argument("--cost", type=float, default=None, help="Position cost price (positive float)")
    parser.add_argument("--trade-date", default=None, help="Override trade date YYYY-MM-DD (default today CST)")
    parser.add_argument("--overrides-path", default=None, help="Path to intraday_position_overrides.json")
    parser.add_argument("--runtime-dir", default=None, help="Override runtime dir")
    parser.add_argument("--state-dir", default=None, help="Optional sentinel state dir for single-code ma_cache refresh")
    args = parser.parse_args(argv)
    try:
        res = manage_position_override(
            action=args.action,
            code=args.code,
            qty=args.qty,
            cost=args.cost,
            trade_date=args.trade_date,
            overrides_path=args.overrides_path,
            runtime_dir=args.runtime_dir,
            state_dir=args.state_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "override":
        return _run_override_cli(raw_argv[1:])

    parser = argparse.ArgumentParser(description="Local-only T-1 private holdings intraday/prepost view (Orca Chat only)")
    parser.add_argument("--mode", choices=("intraday", "prepost"), default="intraday", help="intraday (default silent) or prepost (regime + industry quadrant alerts)")
    parser.add_argument("--db", default=None, help="Path to portfolio.sqlite (default PORTFOLIO_DB)")
    parser.add_argument("--account", default=None, help="Optional account filter")
    parser.add_argument("--date", default=None, help="Optional snapshot date YYYY-MM-DD")
    parser.add_argument("--allow-last-complete", action="store_true", help="Allow fallback to prior complete snapshot")
    parser.add_argument("--runtime-dir", default=None, help="Override runtime dir for MA/regime cache")
    parser.add_argument("--overrides-path", default=None, help="Optional explicit intraday_position_overrides.json path")
    parser.add_argument("--refresh-ma-cache", action="store_true", help="Refresh forward-adjusted MA5/MA10/MA20 cache for held stocks")
    parser.add_argument("--regime-context", default=None, help="Optional explicit regime_context_YYYY-MM-DD.json path for --mode prepost")
    parser.add_argument("--sector-heatmap-url", default=None, help="Optional loopback sector-heatmap base URL for --mode prepost or --with-opportunity-cost")
    parser.add_argument("--with-opportunity-cost", action="store_true", help="Include holdings vs HS300 vs :18975 top-3 leading industries opportunity cost summary (reference only)")
    args = parser.parse_args(raw_argv)

    result = build_private_holdings_view(
        mode=args.mode,
        db_path=args.db,
        account_id=args.account,
        holdings_date=args.date,
        allow_last_complete=args.allow_last_complete,
        runtime_dir=args.runtime_dir,
        overrides_path=args.overrides_path,
        refresh_ma=args.refresh_ma_cache,
        regime_context_path=args.regime_context,
        sector_heatmap_url=args.sector_heatmap_url,
        with_opportunity_cost=args.with_opportunity_cost,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
