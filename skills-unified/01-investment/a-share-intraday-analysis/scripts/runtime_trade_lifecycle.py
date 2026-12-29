#!/usr/bin/env python3
"""Local-only trade lifecycle ledger, cooldown derivation, manual pre-trade gate, and weekly audit.

Stores append-only lifecycle events in ~/.local/share/modebot-intraday/trade_lifecycle.jsonl
(overridable via --lifecycle-path or MODEBOT_INTRADAY_DIR; strictly outside any Git repo)
with 0700 directory, 0600 file permissions, fcntl.flock locking, and atomic os.replace writes.

Design boundaries (KISS, pure stdlib):
  * Only stores structured lifecycle events and optional decision_id / thesis_id references;
    never duplicates long text from decisions/ or theses.jsonl.
  * Never mutates portfolio.sqlite (strictly read-only URI `mode=ro`).
  * Reads observed_snapshots strictly through portfolio-sync quality gate
    (provenance=='observed', date_confirmed is True, completeness=='complete',
    reconciliation not in ('failed', 'unknown')).
  * `pre-trade-check` is an explicit manual gate, NOT an automated order interceptor.
  * All tracks prohibit intraday reverse-T trading by default (static reminder only).
  * Trading day math strictly uses cached calendars from runtime_calendar.py.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import math
import os
import sqlite3
import sys
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Iterator

from runtime_calendar import (
    SHANGHAI,
    _is_inside_git_repo,
    atomic_write_text,
    ensure_private_dir,
    load_cached_calendar,
    normalize_date_str,
    resolve_runtime_dir,
)
from runtime_private_holdings import _normalize_thscode

LIFECYCLE_FILE = "trade_lifecycle.jsonl"
LOCK_FILE = ".trade_lifecycle.lock"

VALID_TRACKS = ("trend", "active")
VALID_CONTRACT_STATUSES = ("open", "closed", "cancelled")
VALID_COOLDOWN_REASONS = ("stop_loss", "loss_sell", "plan_clear", "manual")
COOLDOWN_TRADING_DAYS = 3
T_TRADING_BAN_TEXT = "全轨道默认禁做日内倒 T"

EST_STAMP_DUTY_SELL_RATE = 0.0005  # 0.05% sell-side stamp duty
EST_COMMISSION_RATE = 0.00015      # 0.015% (万 1.5) both sides
EST_MIN_COMMISSION = 5.0           # 5 RMB minimum commission per fill

_BUY_SIDES = frozenset({"buy", "b", "买入", "证券买入"})
_SELL_SIDES = frozenset({"sell", "s", "卖出", "证券卖出"})
_CANONICAL_EXCHANGES = frozenset({"SH", "SZ", "BJ"})


# ------------------------------------------------------------------ Path & locking helpers

def resolve_lifecycle_path(
    lifecycle_path: str | Path | None = None,
    *,
    runtime_dir: str | Path | None = None,
) -> Path:
    """Resolve lifecycle JSONL path and refuse any location inside a Git repo."""
    if lifecycle_path is not None:
        target = Path(lifecycle_path).expanduser().resolve()
    else:
        target = resolve_runtime_dir(runtime_dir) / LIFECYCLE_FILE
    if _is_inside_git_repo(target):
        raise ValueError(f"lifecycle ledger path must be outside any git repository: {target}")
    return target


@contextlib.contextmanager
def _lifecycle_lock(path: Path) -> Iterator[None]:
    ensure_private_dir(path.parent)
    lock_path = path.parent / LOCK_FILE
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


def _read_lines_and_events_unlocked(path: Path) -> tuple[list[str], list[dict[str, Any]], str]:
    """Read raw JSONL lines and parsed events without acquiring lock."""
    if not path.is_file():
        return [], [], "missing"
    try:
        raw_lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        return [], [], "unreadable"

    events: list[dict[str, Any]] = []
    bad_lines = 0
    for line in raw_lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            bad_lines += 1
            continue
        if isinstance(obj, dict) and isinstance(obj.get("event_type"), str):
            events.append(obj)
        else:
            bad_lines += 1
    status = "corrupt_partial" if bad_lines > 0 else "ok"
    return raw_lines, events, status


def _append_events_unlocked(path: Path, existing_lines: list[str], records: list[dict[str, Any]]) -> None:
    if not records:
        return
    combined = list(existing_lines)
    for rec in records:
        combined.append(json.dumps(rec, ensure_ascii=False, separators=(",", ":")))
    atomic_write_text(path, "\n".join(combined) + "\n")


def _ensure_writable_ledger(status: str, path: Path) -> None:
    """Fail-closed on corrupt/unreadable ledgers so writes never bypass deduplication."""
    if status in ("corrupt_partial", "unreadable"):
        raise RuntimeError(f"lifecycle ledger {path} is {status}; refusing write to prevent corruption")


def _append_event(path: Path, record: dict[str, Any]) -> None:
    """Atomically append a single JSON line under flock with fail-closed integrity check."""
    with _lifecycle_lock(path):
        existing, _, status = _read_lines_and_events_unlocked(path)
        _ensure_writable_ledger(status, path)
        _append_events_unlocked(path, existing, [record])


def read_events(path: Path) -> tuple[list[dict[str, Any]], str]:
    """Read lifecycle events safely. Returns (events, status).

    status is one of: 'ok', 'missing', 'corrupt_partial', 'unreadable'.
    """
    _, events, status = _read_lines_and_events_unlocked(path)
    return events, status


def _replay_state(events: list[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Replay append-only events into latest contract map and cooldown list."""
    contracts: dict[str, dict[str, Any]] = {}
    cooldowns: list[dict[str, Any]] = []
    for ev in events:
        etype = ev.get("event_type")
        if etype == "entry_contract":
            cid = str(ev.get("contract_id") or "").strip()
            if cid:
                contracts[cid] = dict(ev)
        elif etype == "cooldown_exit":
            cooldowns.append(dict(ev))
    return contracts, cooldowns


# ------------------------------------------------------------------ Normalization & validation

def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    return num


def _norm_date(value: Any, label: str = "date") -> str:
    norm = normalize_date_str(str(value or ""))
    if norm is None:
        raise ValueError(f"invalid {label}: {value!r} (expected YYYY-MM-DD or YYYYMMDD)")
    return norm[0]


def _norm_code(code: Any, market: Any = None) -> str:
    # Only pass canonical exchange codes ('SH'/'SZ'/'BJ'); ignore upstream numeric market codes
    # (e.g. '17'/'33'/'151') so _normalize_thscode infers exchange cleanly from the 6-digit code.
    exch_candidate = str(market or "").strip().upper()
    exch = exch_candidate if exch_candidate in _CANONICAL_EXCHANGES else None
    text = _normalize_thscode(None, code, exch)
    if not text:
        raise ValueError(f"invalid security code: {code!r}")
    return text


def _parse_entry_zone(raw: str | list[float] | tuple[float, float]) -> list[float]:
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
        if len(parts) != 2:
            raise ValueError(f"entry_zone must be 'low,high', got {raw!r}")
        low = _safe_float(parts[0])
        high = _safe_float(parts[1])
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        low = _safe_float(raw[0])
        high = _safe_float(raw[1])
    else:
        raise ValueError(f"entry_zone must be two numbers, got {raw!r}")
    if low is None or high is None or low <= 0 or high <= 0 or low > high:
        raise ValueError(f"invalid entry_zone bounds: [{low}, {high}]")
    return [round(low, 4), round(high, 4)]


def _norm_side(raw: Any) -> str | None:
    s = str(raw or "").strip().lower()
    if s in _BUY_SIDES:
        return "buy"
    if s in _SELL_SIDES:
        return "sell"
    return None


def _now_iso(now: dt.datetime | None = None) -> str:
    return (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI).isoformat(timespec="seconds")


def _snapshot_passes_quality_gate(payload: dict[str, Any]) -> bool:
    """Mirror portfolio_collector.prior_complete_snapshot quality gate."""
    return (
        payload.get("provenance") == "observed"
        and payload.get("date_confirmed") is True
        and payload.get("completeness") == "complete"
        and payload.get("reconciliation") not in ("failed", "unknown")
    )


# ------------------------------------------------------------------ Trading calendar math

def _time_stop_calendar(
    as_of_iso: str,
    open_contracts: list[dict[str, Any]],
    runtime_dir: str | Path | None,
) -> tuple[list[str], bool]:
    """Load every year from the earliest effective date through as_of.

    A missing year cache is calendar_incomplete. as_of itself need not be a trading day.
    """
    years = {int(as_of_iso[:4])}
    for contract in open_contracts:
        raw = str(contract.get("effective_date") or "")[:4]
        if raw.isdigit():
            years.add(int(raw))
    merged: set[str] = set()
    incomplete = False
    for year in range(min(years), max(years) + 1):
        try:
            dates, _meta = load_cached_calendar(year, runtime_dir=runtime_dir)
        except Exception:
            incomplete = True
            continue
        if not dates:
            incomplete = True
            continue
        merged.update(dates)
    year_prefix = as_of_iso[:4]
    if not any(d.startswith(year_prefix) and d <= as_of_iso for d in merged):
        incomplete = True
    return sorted(merged), incomplete


def load_trading_dates(
    anchor_date: str,
    *,
    runtime_dir: str | Path | None = None,
) -> list[str]:
    """Load merged sorted trading dates; require anchor_date's own year cache to exist."""
    year = int(anchor_date[:4])
    anchor_dates, _ = load_cached_calendar(year, runtime_dir=runtime_dir)
    if not anchor_dates:
        raise ValueError(
            f"trading calendar cache for year {year} unavailable (anchor {anchor_date}); "
            "run runtime_calendar.py --refresh first"
        )
    merged: set[str] = set(anchor_dates)
    for y in (year - 1, year + 1):
        dates, _ = load_cached_calendar(y, runtime_dir=runtime_dir)
        if dates:
            merged.update(dates)
    return sorted(merged)


def add_trading_days(
    start_date: str,
    days: int,
    *,
    runtime_dir: str | Path | None = None,
    trading_dates: list[str] | None = None,
) -> str:
    """Return the trading date strictly `days` trading sessions after `start_date`."""
    start_iso = _norm_date(start_date, "start_date")
    if days < 0:
        raise ValueError(f"days must be >= 0, got {days}")
    ordered = trading_dates if trading_dates is not None else load_trading_dates(start_iso, runtime_dir=runtime_dir)
    if days == 0:
        if start_iso in ordered:
            return start_iso
        raise ValueError(f"start_date {start_iso} is not a trading day in calendar cache")
    future = [d for d in ordered if d > start_iso]
    if len(future) < days:
        raise ValueError(
            f"calendar cache has only {len(future)} trading days after {start_iso} (need {days})"
        )
    return future[days - 1]


def trading_day_gap(start_date: str, end_date: str, ordered_dates: list[str]) -> int | None:
    """Return trading session offset from start_date to end_date (None if either missing)."""
    idx_map = {d: i for i, d in enumerate(ordered_dates)}
    i1 = idx_map.get(start_date)
    i2 = idx_map.get(end_date)
    if i1 is None or i2 is None:
        return None
    return i2 - i1


# ------------------------------------------------------------------ Entry contracts (plan-*)

def plan_add(
    *,
    code: str,
    track: str,
    entry_zone: str | list[float] | tuple[float, float],
    invalidation_price: float,
    max_weight_pct: float,
    target_hold_days: int,
    decision_id: str | None = None,
    thesis_id: str | None = None,
    effective_date: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    norm_code = _norm_code(code)
    norm_track = str(track or "").strip().lower()
    if norm_track not in VALID_TRACKS:
        raise ValueError(f"track must be one of {VALID_TRACKS}, got {track!r}")
    zone = _parse_entry_zone(entry_zone)
    inv_price = _safe_float(invalidation_price)
    if inv_price is None or inv_price <= 0:
        raise ValueError(f"invalidation_price must be > 0, got {invalidation_price!r}")
    max_wt = _safe_float(max_weight_pct)
    if max_wt is None or max_wt <= 0 or max_wt > 100:
        raise ValueError(f"max_weight_pct must be in (0, 100], got {max_weight_pct!r}")
    if not isinstance(target_hold_days, int) or isinstance(target_hold_days, bool) or target_hold_days <= 0:
        raise ValueError(f"target_hold_days must be int > 0, got {target_hold_days!r}")

    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    eff_date = _norm_date(effective_date, "effective_date") if effective_date else current.date().isoformat()
    cid = f"ec-{eff_date.replace('-', '')}-{uuid.uuid4().hex[:8]}"
    record: dict[str, Any] = {
        "event_type": "entry_contract",
        "contract_id": cid,
        "code": norm_code,
        "track": norm_track,
        "entry_zone": zone,
        "invalidation_price": round(inv_price, 4),
        "max_weight_pct": round(max_wt, 2),
        "target_hold_days": target_hold_days,
        "decision_id": decision_id.strip() if isinstance(decision_id, str) and decision_id.strip() else None,
        "thesis_id": thesis_id.strip() if isinstance(thesis_id, str) and thesis_id.strip() else None,
        "created_at": _now_iso(current),
        "effective_date": eff_date,
        "status": "open",
    }
    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    _append_event(path, record)
    return record


def plan_close(
    *,
    contract_id: str | None = None,
    code: str | None = None,
    status: str = "closed",
    reason: str | None = None,
    close_date: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    norm_status = str(status or "").strip().lower()
    if norm_status not in ("closed", "cancelled"):
        raise ValueError(f"status must be 'closed' or 'cancelled', got {status!r}")
    if not contract_id and not code:
        raise ValueError("either contract_id or code is required")

    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    c_date = _norm_date(close_date, "close_date") if close_date else current.date().isoformat()

    with _lifecycle_lock(path):
        existing, events, ledger_status = _read_lines_and_events_unlocked(path)
        _ensure_writable_ledger(ledger_status, path)
        contracts, _ = _replay_state(events)

        target: dict[str, Any] | None = None
        if contract_id:
            target = contracts.get(contract_id.strip())
            if target is None:
                raise ValueError(f"contract_id not found: {contract_id}")
            if target.get("status") != "open":
                raise ValueError(
                    f"contract_id {contract_id} is already {target.get('status')}; refusing overwrite"
                )
        else:
            norm_code = _norm_code(code)
            matches = [c for c in contracts.values() if c.get("code") == norm_code and c.get("status") == "open"]
            if not matches:
                raise ValueError(f"no open entry_contract found for {norm_code}")
            if len(matches) > 1:
                ids = [str(m.get("contract_id")) for m in matches]
                raise ValueError(f"multiple open contracts for {norm_code}, specify --contract-id: {ids}")
            target = matches[0]

        updated = dict(target)
        updated["status"] = norm_status
        updated["closed_at"] = _now_iso(current)
        updated["close_date"] = c_date
        updated["close_reason"] = reason.strip() if isinstance(reason, str) and reason.strip() else None
        _append_events_unlocked(path, existing, [updated])
    return updated


def plan_list(
    *,
    code: str | None = None,
    status: str = "open",
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    events, ledger_status = read_events(path)
    contracts, _ = _replay_state(events)
    norm_code = _norm_code(code) if code else None
    norm_status = str(status or "open").strip().lower()
    if norm_status not in (*VALID_CONTRACT_STATUSES, "all"):
        raise ValueError(f"status must be one of {(*VALID_CONTRACT_STATUSES, 'all')}, got {status!r}")

    items = []
    for c in contracts.values():
        if norm_code and c.get("code") != norm_code:
            continue
        if norm_status != "all" and c.get("status") != norm_status:
            continue
        items.append(c)
    items.sort(key=lambda x: (str(x.get("effective_date") or ""), str(x.get("contract_id") or "")))
    return {"lifecycle_status": ledger_status, "count": len(items), "contracts": items}


# ------------------------------------------------------------------ Cooldowns

def cooldown_add(
    *,
    code: str,
    exit_date: str,
    exit_price: float,
    reason: str,
    derived_from: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    norm_code = _norm_code(code)
    e_date = _norm_date(exit_date, "exit_date")
    e_price = _safe_float(exit_price)
    if e_price is None or e_price <= 0:
        raise ValueError(f"exit_price must be > 0, got {exit_price!r}")
    norm_reason = str(reason or "").strip().lower()
    if norm_reason not in VALID_COOLDOWN_REASONS:
        raise ValueError(f"reason must be one of {VALID_COOLDOWN_REASONS}, got {reason!r}")

    until_date = add_trading_days(e_date, COOLDOWN_TRADING_DAYS, runtime_dir=runtime_dir)
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    record: dict[str, Any] = {
        "event_type": "cooldown_exit",
        "cooldown_id": f"ce-{e_date.replace('-', '')}-{uuid.uuid4().hex[:8]}",
        "code": norm_code,
        "exit_date": e_date,
        "exit_price": round(e_price, 4),
        "reason": norm_reason,
        "cooldown_until_trade_date": until_date,
        "derived_from": derived_from.strip() if isinstance(derived_from, str) and derived_from.strip() else None,
        "recorded_at": _now_iso(current),
    }
    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    _append_event(path, record)
    return record


def cooldown_list(
    *,
    code: str | None = None,
    as_of: str | None = None,
    active_only: bool = False,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    events, ledger_status = read_events(path)
    _, cooldowns = _replay_state(events)
    norm_code = _norm_code(code) if code else None
    as_of_iso = _norm_date(as_of, "as_of") if as_of else dt.datetime.now(SHANGHAI).date().isoformat()

    items = []
    for cd in cooldowns:
        if norm_code and cd.get("code") != norm_code:
            continue
        exit_d = str(cd.get("exit_date") or "")
        until_d = str(cd.get("cooldown_until_trade_date") or "")
        # Inclusive range [exit_date, cooldown_until_trade_date]
        is_active = bool(exit_d and until_d and exit_d <= as_of_iso <= until_d)
        if active_only and not is_active:
            continue
        row = dict(cd)
        row["active"] = is_active
        items.append(row)
    items.sort(key=lambda x: (str(x.get("exit_date") or ""), str(x.get("cooldown_id") or "")))
    return {"lifecycle_status": ledger_status, "as_of": as_of_iso, "count": len(items), "cooldowns": items}


# ------------------------------------------------------------------ Read-only portfolio.sqlite helpers

def _open_portfolio_ro(portfolio_db: str | Path) -> tuple[sqlite3.Connection, set[str]]:
    db_path = Path(portfolio_db).expanduser().resolve()
    if not db_path.is_file():
        raise FileNotFoundError(f"portfolio db not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    return conn, tables


def _load_positions_by_account(
    conn: sqlite3.Connection,
    tables: set[str],
    *,
    date_op: str,
    target_date: str,
    account_filter: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Return {account: {'date': str, 'positions': {code: {'qty': float, 'cost': float | None}}}}.

    Strictly skips snapshots that fail portfolio-sync quality gate.
    Orders per-account candidates by (date DESC, source_time DESC, run_id DESC).
    """
    if "observed_snapshots" not in tables:
        return {}
    if date_op not in ("<", "="):
        raise ValueError(f"unsupported date_op: {date_op!r}")
    params: list[Any] = [target_date]
    acct_clause = ""
    if account_filter:
        acct_clause = " AND account = ?"
        params.append(account_filter)

    rows = conn.execute(
        f"""
        SELECT account, date, source_time, run_id, payload
        FROM observed_snapshots
        WHERE date {date_op} ?{acct_clause}
        ORDER BY account ASC, date DESC, source_time DESC, run_id DESC
        """,
        params,
    ).fetchall()

    selected: dict[str, dict[str, Any]] = {}
    for acct, snap_date, _src_time, _run_id, payload_raw in rows:
        acct_key = str(acct or "")
        if acct_key in selected:
            continue
        try:
            payload = json.loads(payload_raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        if not _snapshot_passes_quality_gate(payload):
            continue

        pos_map: dict[str, dict[str, float | None]] = {}
        for pos in payload.get("positions") or []:
            if not isinstance(pos, dict):
                continue
            raw_code = pos.get("thscode") or pos.get("code")
            if not raw_code:
                continue
            try:
                norm = _norm_code(raw_code, pos.get("market") or pos.get("exchange"))
            except ValueError:
                continue
            qty = _safe_float(pos.get("quantity"))
            if qty is None or qty < 0:
                continue
            cost = _safe_float(pos.get("cost"))
            pos_map[norm] = {
                "qty": qty,
                "cost": cost if (cost is not None and cost > 0) else None,
            }
        selected[acct_key] = {"date": str(snap_date or ""), "positions": pos_map}
    return selected


def _load_trades(
    conn: sqlite3.Connection,
    tables: set[str],
    *,
    start_date: str,
    end_date: str,
    account_filter: str | None = None,
) -> list[dict[str, Any]]:
    if "observed_trades" not in tables:
        return []
    params: list[Any] = [start_date, end_date]
    acct_clause = ""
    if account_filter:
        acct_clause = " AND account = ?"
        params.append(account_filter)

    rows = conn.execute(
        f"""
        SELECT account, history_id, date, payload
        FROM observed_trades
        WHERE date BETWEEN ? AND ?{acct_clause}
        ORDER BY date, account, history_id
        """,
        params,
    ).fetchall()
    fills: list[dict[str, Any]] = []
    for account, history_id, trade_date, payload_raw in rows:
        try:
            payload = json.loads(payload_raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        side = _norm_side(payload.get("side"))
        if side is None:
            continue
        raw_code = payload.get("thscode") or payload.get("code")
        if not raw_code:
            continue
        try:
            norm_code = _norm_code(raw_code, payload.get("market") or payload.get("exchange"))
        except ValueError:
            continue
        qty = _safe_float(payload.get("quantity"))
        price = _safe_float(payload.get("price"))
        amount = _safe_float(payload.get("amount"))
        if qty is None or qty <= 0:
            continue
        if amount is None or amount <= 0:
            if price is None or price <= 0:
                continue
            amount = price * qty
        if price is None or price <= 0:
            price = amount / qty

        # Prefer fee_total > 0; fallback to commission + transfer_fee > 0 before estimating.
        fee_total = _safe_float(payload.get("fee_total"))
        fee_source = "fee_total" if (fee_total is not None and fee_total > 0) else None
        actual_fee: float | None = fee_total if fee_source is not None else None
        if actual_fee is None:
            comm = _safe_float(payload.get("commission")) or 0.0
            xfer = _safe_float(payload.get("transfer_fee")) or 0.0
            if comm + xfer > 0:
                actual_fee = comm + xfer
                fee_source = "commission_plus_transfer"

        cost = _safe_float(payload.get("cost"))
        fills.append({
            "account": str(account or ""),
            "history_id": str(history_id or payload.get("history_id") or ""),
            "date": _norm_date(trade_date or payload.get("date"), "trade_date"),
            "code": norm_code,
            "side": side,
            "qty": qty,
            "price": price,
            "amount": amount,
            "actual_fee": actual_fee,
            "fee_source": fee_source,
            "cost": cost if (cost is not None and cost > 0) else None,
        })
    return fills


# ------------------------------------------------------------------ derive-cooldowns

def derive_cooldowns(
    *,
    trade_date: str,
    portfolio_db: str | Path,
    account: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    dry_run: bool = False,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Auto-derive 3-trading-day cooldowns strictly for position clearance or loss sells.

    Evaluates per account so unsynced accounts can never trigger false clearance.
    User-approved policy:
      * Net position cleared (qty == 0) -> cooldown reason='plan_clear' (+3 trading days)
      * Partial sell with sell_price < T-1 cost -> cooldown reason='loss_sell' (+3 trading days)
      * Partial sell with missing cost -> status='cost_unknown' (NO cooldown added)
      * Active trim / partial profit-taking (sell_price >= T-1 cost) -> status='skipped_non_loss_partial'
    """
    t_date = _norm_date(trade_date, "trade_date")
    ordered_dates = load_trading_dates(t_date, runtime_dir=runtime_dir)
    until_date = add_trading_days(t_date, COOLDOWN_TRADING_DAYS, runtime_dir=runtime_dir, trading_dates=ordered_dates)
    prior_dates = [d for d in ordered_dates if d < t_date]
    prev_trade_date = prior_dates[-1] if prior_dates else None

    conn, tables = _open_portfolio_ro(portfolio_db)
    try:
        fills = _load_trades(conn, tables, start_date=t_date, end_date=t_date, account_filter=account)
        t1_by_acct = _load_positions_by_account(conn, tables, date_op="<", target_date=t_date, account_filter=account)
        today_by_acct = _load_positions_by_account(conn, tables, date_op="=", target_date=t_date, account_filter=account)
    finally:
        conn.close()

    by_acct_code: dict[tuple[str, str], dict[str, Any]] = {}
    for f in fills:
        b = by_acct_code.setdefault((f["account"], f["code"]), {
            "sell_qty": 0.0, "sell_amount": 0.0, "buy_qty": 0.0,
            "cost_num": 0.0, "cost_den": 0.0,
        })
        if f["side"] == "sell":
            b["sell_qty"] += f["qty"]
            b["sell_amount"] += f["amount"]
            if f["cost"] is not None:
                b["cost_num"] += f["cost"] * f["qty"]
                b["cost_den"] += f["qty"]
        else:
            b["buy_qty"] += f["qty"]

    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    derived: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    to_append: list[dict[str, Any]] = []

    with _lifecycle_lock(path):
        existing_lines, events, ledger_status = _read_lines_and_events_unlocked(path)
        if not dry_run:
            _ensure_writable_ledger(ledger_status, path)
        _, existing_cooldowns = _replay_state(events)
        existing_derived_keys = {
            (str(cd.get("code") or ""), str(cd.get("exit_date") or ""))
            for cd in existing_cooldowns
            if cd.get("derived_from")
        }
        existing_manual_keys = {
            (str(cd.get("code") or ""), str(cd.get("exit_date") or ""))
            for cd in existing_cooldowns
            if not cd.get("derived_from")
        }
        pending_keys: set[tuple[str, str]] = set()

        for (acct, code) in sorted(by_acct_code):
            b = by_acct_code[(acct, code)]
            if b["sell_qty"] <= 0:
                continue
            sell_price = b["sell_amount"] / b["sell_qty"]

            t1_acct = t1_by_acct.get(acct)
            t1_fresh = bool(
                t1_acct is not None
                and (prev_trade_date is None or t1_acct["date"] == prev_trade_date)
            )
            t1_info = t1_acct["positions"].get(code) if (t1_acct is not None and t1_fresh) else None
            t1_qty = t1_info["qty"] if t1_info is not None else None
            cost = t1_info["cost"] if (t1_info is not None and t1_info.get("cost") is not None) else None
            cost_source = "t1_snapshot" if cost is not None else None
            if cost is None and b["cost_den"] > 0:
                cost = b["cost_num"] / b["cost_den"]
                cost_source = "trade_payload"

            today_acct = today_by_acct.get(acct)
            is_cleared = False
            clearance_basis = "unknown"
            position_mismatch = False
            if today_acct is not None:
                today_qty = (today_acct["positions"].get(code) or {}).get("qty", 0.0) or 0.0
                is_cleared = today_qty <= 1e-6
                clearance_basis = "today_snapshot"
            elif t1_qty is not None:
                est_remaining = t1_qty + b["buy_qty"] - b["sell_qty"]
                if est_remaining < -1e-6:
                    position_mismatch = True
                    clearance_basis = "position_mismatch"
                else:
                    is_cleared = est_remaining <= 1e-6
                    clearance_basis = "t1_plus_net_flow"

            is_loss = (sell_price < cost) if (cost is not None and cost > 0) else None
            derived_from = f"trade_derive:{t_date}:{acct}" if acct else f"trade_derive:{t_date}"

            if position_mismatch:
                skipped.append({
                    "account": acct,
                    "code": code,
                    "exit_date": t_date,
                    "sell_price": round(sell_price, 4),
                    "status": "position_mismatch",
                    "clearance_basis": clearance_basis,
                })
                continue

            if is_cleared:
                reason = "plan_clear"
            elif cost is None:
                skipped.append({
                    "account": acct,
                    "code": code,
                    "exit_date": t_date,
                    "sell_price": round(sell_price, 4),
                    "status": "cost_unknown",
                    "clearance_basis": clearance_basis,
                })
                continue
            elif is_loss is True:
                reason = "loss_sell"
            else:
                skipped.append({
                    "account": acct,
                    "code": code,
                    "exit_date": t_date,
                    "sell_price": round(sell_price, 4),
                    "ref_cost": round(cost, 4),
                    "cost_source": cost_source,
                    "status": "skipped_non_loss_partial",
                    "clearance_basis": clearance_basis,
                })
                continue

            dedupe_key = (code, t_date)
            if dedupe_key in existing_derived_keys or dedupe_key in pending_keys:
                skipped.append({
                    "account": acct,
                    "code": code,
                    "exit_date": t_date,
                    "sell_price": round(sell_price, 4),
                    "reason": reason,
                    "status": "already_exists",
                })
                continue
            if dedupe_key in existing_manual_keys:
                skipped.append({
                    "account": acct,
                    "code": code,
                    "exit_date": t_date,
                    "sell_price": round(sell_price, 4),
                    "reason": reason,
                    "status": "manual_cooldown_exists",
                })
                continue

            entry: dict[str, Any] = {
                "event_type": "cooldown_exit",
                "cooldown_id": f"ce-{t_date.replace('-', '')}-{uuid.uuid4().hex[:8]}",
                "code": code,
                "exit_date": t_date,
                "exit_price": round(sell_price, 4),
                "reason": reason,
                "cooldown_until_trade_date": until_date,
                "derived_from": derived_from,
                "recorded_at": _now_iso(now),
            }
            pending_keys.add(dedupe_key)
            to_append.append(entry)
            derived.append({
                **entry,
                "account": acct,
                "is_loss": is_loss,
                "ref_cost": round(cost, 4) if cost is not None else None,
                "cost_source": cost_source,
                "clearance_basis": clearance_basis,
            })

        if not dry_run and to_append:
            _append_events_unlocked(path, existing_lines, to_append)

    return {
        "trade_date": t_date,
        "account_filter": account,
        "cooldown_until_trade_date": until_date,
        "dry_run": dry_run,
        "derived_count": len(derived),
        "skipped_count": len(skipped),
        "derived": derived,
        "skipped": skipped,
    }


# ------------------------------------------------------------------ pre-trade-check & sentinel overlay

def _evaluate_code_lifecycle(
    events: list[dict[str, Any]],
    *,
    code: str,
    price: float | None,
    as_of: str,
) -> dict[str, Any]:
    safe_price = price if (price is not None and math.isfinite(price) and price > 0) else None
    contracts, cooldowns = _replay_state(events)
    open_contracts = [
        c for c in contracts.values()
        if c.get("code") == code and c.get("status") == "open"
    ]
    open_contracts.sort(key=lambda x: str(x.get("effective_date") or ""), reverse=True)
    primary = open_contracts[0] if open_contracts else None

    below_invalidation = False
    if primary is not None and safe_price is not None:
        inv = _safe_float(primary.get("invalidation_price"))
        if inv is not None and safe_price <= inv:
            below_invalidation = True

    active_cooldowns = [
        cd for cd in cooldowns
        if cd.get("code") == code
        and str(cd.get("exit_date") or "") <= as_of <= str(cd.get("cooldown_until_trade_date") or "")
    ]
    # Pick the strictest (lowest valid exit_price) active cooldown so an earlier lower exit is never masked.
    def _cd_sort_key(cd: dict[str, Any]) -> tuple[float, str, str]:
        ep = _safe_float(cd.get("exit_price"))
        return (ep if (ep is not None and ep > 0) else float("inf"), str(cd.get("exit_date") or ""), str(cd.get("recorded_at") or ""))

    active_cooldowns.sort(key=_cd_sort_key)
    latest_cd = active_cooldowns[0] if active_cooldowns else None

    return {
        "open_contracts": open_contracts,
        "primary_contract": primary,
        "below_invalidation": below_invalidation,
        "active_cooldown": latest_cd,
    }


def load_lifecycle_overlay(
    *,
    code: str,
    cur_price: float | None,
    as_of: str,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Read-only compact lifecycle overlay for sentinel position_defense cards."""
    try:
        path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
        norm_code = _norm_code(code)
    except ValueError as exc:
        return {
            "lifecycle_status": "unavailable",
            "contract_status": "unavailable",
            "t_trading_ban": T_TRADING_BAN_TEXT,
            "cooldown_hit": False,
            "error_kind": type(exc).__name__,
        }

    events, ledger_status = read_events(path)
    if ledger_status in ("missing", "unreadable"):
        return {
            "lifecycle_status": ledger_status,
            "contract_status": "none" if ledger_status == "missing" else "unavailable",
            "t_trading_ban": T_TRADING_BAN_TEXT,
            "cooldown_hit": False,
        }

    safe_cur = cur_price if (cur_price is not None and isinstance(cur_price, (int, float)) and not isinstance(cur_price, bool) and math.isfinite(cur_price) and cur_price > 0) else None
    state = _evaluate_code_lifecycle(events, code=norm_code, price=safe_cur, as_of=as_of)
    primary = state["primary_contract"]
    if primary is None:
        contract_status = "none"
    elif state["below_invalidation"]:
        contract_status = "open_below_invalidation"
    else:
        contract_status = "open"

    latest_cd = state["active_cooldown"]
    cd_hit = False
    cd_exit_price: float | None = None
    cd_until: str | None = None
    if latest_cd is not None and safe_cur is not None:
        ep = _safe_float(latest_cd.get("exit_price"))
        if ep is not None and ep > 0 and safe_cur > ep:
            cd_hit = True
            cd_exit_price = ep
            cd_until = str(latest_cd.get("cooldown_until_trade_date") or "")

    overlay: dict[str, Any] = {
        "lifecycle_status": ledger_status,
        "contract_status": contract_status,
        "contract_id": primary.get("contract_id") if primary else None,
        "invalidation_price": primary.get("invalidation_price") if primary else None,
        "effective_date": primary.get("effective_date") if primary else None,
        "entry_zone": primary.get("entry_zone") if primary else None,
        "track": primary.get("track") if primary else None,
        "decision_id": primary.get("decision_id") if primary else None,
        "target_hold_days": primary.get("target_hold_days") if primary else None,
        "t_trading_ban": T_TRADING_BAN_TEXT,
        "cooldown_hit": cd_hit,
    }
    if cd_hit:
        overlay["cooldown_exit_price"] = cd_exit_price
        overlay["cooldown_until_trade_date"] = cd_until
    return overlay


def pre_trade_check(
    *,
    code: str,
    price: float,
    side: str = "buy",
    as_of: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Explicit manual pre-trade check (NOT an automated order execution interceptor)."""
    norm_code = _norm_code(code)
    chk_price = _safe_float(price)
    if chk_price is None or chk_price <= 0:
        raise ValueError(f"price must be > 0, got {price!r}")
    norm_side = str(side or "buy").strip().lower()
    if norm_side not in ("buy", "sell"):
        raise ValueError(f"side must be 'buy' or 'sell', got {side!r}")
    as_of_iso = _norm_date(as_of, "as_of") if as_of else dt.datetime.now(SHANGHAI).date().isoformat()

    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    events, ledger_status = read_events(path)
    state = _evaluate_code_lifecycle(events, code=norm_code, price=chk_price, as_of=as_of_iso)
    open_contracts = state["open_contracts"]
    primary = state["primary_contract"]
    latest_cd = state["active_cooldown"]

    warnings: list[str] = []
    blocked = False
    watch_below_exit = False
    cooldown_status = "none"

    if ledger_status in ("corrupt_partial", "unreadable"):
        warnings.append(f"lifecycle_{ledger_status}")

    if norm_side == "buy":
        if not open_contracts:
            warnings.append("missing_entry_contract")
        elif state["below_invalidation"]:
            warnings.append("price_at_or_below_invalidation")

        if latest_cd is not None:
            ep = _safe_float(latest_cd.get("exit_price"))
            if ep is not None and chk_price > ep:
                blocked = True
                cooldown_status = "blocked_above_exit"
                warnings.append("cooldown_higher_than_exit_price")
            elif ep is not None:
                watch_below_exit = True
                cooldown_status = "watch_below_exit"
    else:
        cooldown_status = "not_applicable_for_sell"
        if primary is not None and state["below_invalidation"]:
            warnings.append("price_at_or_below_invalidation")

    return {
        "gate_mode": "manual_explicit_check",
        "code": norm_code,
        "side": norm_side,
        "price": round(chk_price, 4),
        "as_of": as_of_iso,
        "lifecycle_status": ledger_status,
        "has_open_contract": bool(open_contracts),
        "open_contract_ids": [c.get("contract_id") for c in open_contracts],
        "below_invalidation_price": state["below_invalidation"],
        "cooldown_status": cooldown_status,
        "blocked": blocked,
        "watch_below_exit": watch_below_exit,
        "active_cooldown": latest_cd,
        "t_trading_ban": T_TRADING_BAN_TEXT,
        "warnings": warnings,
    }


# ------------------------------------------------------------------ audit-week (4 EGM fixes)

def _estimate_fill_fee(side: str, amount: float) -> float:
    commission = max(EST_MIN_COMMISSION, amount * EST_COMMISSION_RATE)
    stamp_duty = (amount * EST_STAMP_DUTY_SELL_RATE) if side == "sell" else 0.0
    return commission + stamp_duty


def _has_active_contract_on_date(contracts: list[dict[str, Any]], code: str, trade_date: str) -> bool:
    for c in contracts:
        if c.get("code") != code:
            continue
        eff = str(c.get("effective_date") or "")
        if not eff or eff > trade_date:
            continue
        status = c.get("status")
        if status == "cancelled":
            close_d = str(c.get("close_date") or "")
            if not close_d or close_d <= trade_date:
                continue
        if status == "closed":
            close_d = str(c.get("close_date") or "")
            # Closed without close_date is not treated as active; closed on close_date remains active for that day.
            if not close_d or close_d < trade_date:
                continue
        return True
    return False


def audit_week(
    *,
    week_end: str,
    portfolio_db: str | Path,
    effective_from: str | None = None,
    account: str | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Weekly Friday audit with 3 core metrics and all 4 EGM calibration fixes.

    Fixes enforced:
      (a) Fee tiering: prefer actual fee_total > 0 (or commission+transfer_fee > 0) per fill;
          estimate only missing/0 fills (sell 0.05% stamp duty + both-side 0.015% commission min 5 RMB).
      (b) Split-fill aggregation: aggregate by (account, date, code, side) before pairing same-day
          roundtrips (never cross-account pairing) and explicitly mark direction_order_unknown=True.
      (c) Post-sell 3-trading-day higher-price rebuy uses runtime_calendar.py trading dates,
          consumes sell lots during lookback too (preventing double-count), and deducts same-day paired qty.
      (d) effective_from isolation: trades strictly before effective_from are tagged
          pre_contract_baseline and excluded from post-contract unplanned/pair/rebuy main metrics.
    """
    end_iso = _norm_date(week_end, "week_end")
    eff_from_iso = _norm_date(effective_from, "effective_from") if effective_from else None
    ordered_dates = load_trading_dates(end_iso, runtime_dir=runtime_dir)

    dates_up_to_end = [d for d in ordered_dates if d <= end_iso]
    if not dates_up_to_end:
        raise ValueError(f"calendar cache has no trading dates on or before {end_iso}")

    # Scope week_dates strictly to end_iso's ISO calendar week (never merge prior week on holiday weeks).
    target_iso_week = dt.date.fromisoformat(end_iso).isocalendar()[:2]
    week_dates = [
        d for d in dates_up_to_end
        if dt.date.fromisoformat(d).isocalendar()[:2] == target_iso_week
    ]
    if not week_dates:
        raise ValueError(f"calendar cache has no trading dates in ISO week of {end_iso}")
    first_week_idx = dates_up_to_end.index(week_dates[0])
    lookback_start_idx = max(0, first_week_idx - COOLDOWN_TRADING_DAYS)
    lookback_incomplete = (first_week_idx - lookback_start_idx) < COOLDOWN_TRADING_DAYS
    lookback_dates = dates_up_to_end[lookback_start_idx:]
    week_set = set(week_dates)

    conn, tables = _open_portfolio_ro(portfolio_db)
    try:
        fills = _load_trades(
            conn, tables,
            start_date=lookback_dates[0],
            end_date=week_dates[-1],
            account_filter=account,
        )
    finally:
        conn.close()

    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    events, ledger_status = read_events(path)
    contracts_map, _ = _replay_state(events)
    all_contracts = list(contracts_map.values())

    # (a) Per-fill fee tiering & (b) Aggregate split fills by (account, date, code, side)
    buckets: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    actual_fee_trades = 0
    estimated_fee_trades = 0
    actual_fee_trades_week = 0
    estimated_fee_trades_week = 0

    for f in fills:
        if f["actual_fee"] is not None:
            fee = f["actual_fee"]
            is_estimated = False
            actual_fee_trades += 1
            if f["date"] in week_set:
                actual_fee_trades_week += 1
        else:
            fee = _estimate_fill_fee(f["side"], f["amount"])
            is_estimated = True
            estimated_fee_trades += 1
            if f["date"] in week_set:
                estimated_fee_trades_week += 1

        key = (f["account"], f["date"], f["code"], f["side"])
        b = buckets.setdefault(key, {
            "account": f["account"],
            "date": f["date"],
            "code": f["code"],
            "side": f["side"],
            "qty": 0.0,
            "amount": 0.0,
            "fee": 0.0,
            "fill_count": 0,
            "estimated_fill_count": 0,
        })
        b["qty"] += f["qty"]
        b["amount"] += f["amount"]
        b["fee"] += fee
        b["fill_count"] += 1
        if is_estimated:
            b["estimated_fill_count"] += 1

    for b in buckets.values():
        b["vwap"] = b["amount"] / b["qty"]

    # Same-day pairing strictly within the same (account, date, code)
    all_acct_day_codes = sorted({(a, d, c) for (a, d, c, _) in buckets}, key=lambda x: (x[1], x[0], x[2]))
    paired_qty_by_key: dict[tuple[str, str, str], float] = {}
    same_day_pairs: list[dict[str, Any]] = []

    for a, d, c in all_acct_day_codes:
        buy_b = buckets.get((a, d, c, "buy"))
        sell_b = buckets.get((a, d, c, "sell"))
        if buy_b is None or sell_b is None:
            paired_qty_by_key[(a, d, c)] = 0.0
            continue
        paired_qty = min(buy_b["qty"], sell_b["qty"])
        paired_qty_by_key[(a, d, c)] = paired_qty
        if d in week_set and paired_qty > 0:
            alloc_buy_fee = buy_b["fee"] * (paired_qty / buy_b["qty"])
            alloc_sell_fee = sell_b["fee"] * (paired_qty / sell_b["qty"])
            gross_pnl = (sell_b["vwap"] - buy_b["vwap"]) * paired_qty
            net_pnl = gross_pnl - alloc_buy_fee - alloc_sell_fee
            same_day_pairs.append({
                "account": a,
                "date": d,
                "code": c,
                "paired_qty": round(paired_qty, 4),
                "buy_vwap": round(buy_b["vwap"], 4),
                "sell_vwap": round(sell_b["vwap"], 4),
                "buy_fills": buy_b["fill_count"],
                "sell_fills": sell_b["fill_count"],
                "estimated_fill_count": buy_b["estimated_fill_count"] + sell_b["estimated_fill_count"],
                "alloc_fees": round(alloc_buy_fee + alloc_sell_fee, 4),
                "net_contribution": round(net_pnl, 4),
                "direction_order_unknown": True,
                "pre_contract_baseline": bool(eff_from_iso and d < eff_from_iso),
            })

    # (c) Post-sell 1..3 trading-day higher-price rebuy (consume during lookback too; emit only for week_set)
    unpaired_sells_by_acct_code: dict[tuple[str, str], deque[dict[str, Any]]] = {}
    rebuy_events: list[dict[str, Any]] = []

    for a, d, c in all_acct_day_codes:
        paired = paired_qty_by_key.get((a, d, c), 0.0)
        buy_b = buckets.get((a, d, c, "buy"))
        sell_b = buckets.get((a, d, c, "sell"))

        if buy_b is not None:
            rem_buy = buy_b["qty"] - paired
            if rem_buy > 1e-6:
                sell_q = unpaired_sells_by_acct_code.get((a, c))
                if sell_q:
                    while sell_q:
                        gap = trading_day_gap(sell_q[0]["date"], d, ordered_dates)
                        if gap is None or gap > COOLDOWN_TRADING_DAYS:
                            sell_q.popleft()
                        else:
                            break
                    for lot in list(sell_q):
                        if rem_buy <= 1e-6:
                            break
                        gap = trading_day_gap(lot["date"], d, ordered_dates)
                        if gap is None or gap < 1 or gap > COOLDOWN_TRADING_DAYS:
                            continue
                        if lot["remaining_qty"] <= 1e-6:
                            continue
                        if buy_b["vwap"] > lot["vwap"]:
                            matched = min(rem_buy, lot["remaining_qty"])
                            lot["remaining_qty"] -= matched
                            rem_buy -= matched
                            if d in week_set:
                                rebuy_events.append({
                                    "account": a,
                                    "code": c,
                                    "sell_date": lot["date"],
                                    "buy_date": d,
                                    "trading_day_gap": gap,
                                    "sell_vwap": round(lot["vwap"], 4),
                                    "buy_vwap": round(buy_b["vwap"], 4),
                                    "matched_qty": round(matched, 4),
                                    "price_diff": round(buy_b["vwap"] - lot["vwap"], 4),
                                    "pre_contract_baseline": bool(eff_from_iso and d < eff_from_iso),
                                })
                    while sell_q and sell_q[0]["remaining_qty"] <= 1e-6:
                        sell_q.popleft()

        if sell_b is not None:
            rem_sell = sell_b["qty"] - paired
            if rem_sell > 1e-6:
                unpaired_sells_by_acct_code.setdefault((a, c), deque()).append({
                    "date": d,
                    "vwap": sell_b["vwap"],
                    "remaining_qty": rem_sell,
                })

    # (d) Unplanned ratio & same-day metrics with strict effective_from baseline isolation
    pre_contract_baseline_trades: list[dict[str, Any]] = []
    post_contract_trades = 0
    unplanned_trades = 0
    post_contract_buys = 0
    unplanned_buys = 0

    week_buckets = [b for (_, d, _, _), b in sorted(buckets.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2], kv[0][3])) if d in week_set]
    for b in week_buckets:
        is_baseline = bool(eff_from_iso and b["date"] < eff_from_iso)
        planned = _has_active_contract_on_date(all_contracts, b["code"], b["date"])
        if is_baseline:
            pre_contract_baseline_trades.append({
                "account": b["account"],
                "date": b["date"],
                "code": b["code"],
                "side": b["side"],
                "qty": round(b["qty"], 4),
                "vwap": round(b["vwap"], 4),
                "pre_contract_baseline": True,
            })
            continue
        post_contract_trades += 1
        if not planned:
            unplanned_trades += 1
        if b["side"] == "buy":
            post_contract_buys += 1
            if not planned:
                unplanned_buys += 1

    unplanned_ratio = (unplanned_trades / post_contract_trades) if post_contract_trades > 0 else None
    unplanned_buy_ratio = (unplanned_buys / post_contract_buys) if post_contract_buys > 0 else None
    same_day_post = [p for p in same_day_pairs if not p["pre_contract_baseline"]]
    rebuy_post = [r for r in rebuy_events if not r["pre_contract_baseline"]]

    return {
        "requested_week_end": end_iso,
        "week_end": week_dates[-1],
        "week_dates": week_dates,
        "lookback_dates": lookback_dates,
        "lookback_incomplete": lookback_incomplete,
        "effective_from": eff_from_iso,
        "account_filter": account,
        "lifecycle_status": ledger_status,
        "direction_order_unknown": True,
        "planned_definition": "active_contract_on_code_only",
        "fee_model": {
            "unit": "raw_fill",
            "actual_fee_trades": actual_fee_trades_week,
            "estimated_fee_trades": estimated_fee_trades_week,
            "actual_fee_trades_with_lookback": actual_fee_trades,
            "estimated_fee_trades_with_lookback": estimated_fee_trades,
            "estimation_assumption": "sell_stamp_duty_0.0005 + both_side_commission_0.00015_min_5_rmb (after fee_total / commission+transfer_fee fallback)",
        },
        "metrics": {
            "trade_unit": "aggregated_account_date_code_side_bucket",
            "unplanned_trade_ratio": round(unplanned_ratio, 4) if unplanned_ratio is not None else None,
            "unplanned_trade_count": unplanned_trades,
            "post_contract_trade_count": post_contract_trades,
            "unplanned_buy_ratio": round(unplanned_buy_ratio, 4) if unplanned_buy_ratio is not None else None,
            "unplanned_buy_count": unplanned_buys,
            "post_contract_buy_count": post_contract_buys,
            "pre_contract_baseline_count": len(pre_contract_baseline_trades),
            "same_day_pair_count": len(same_day_post),
            "same_day_pair_count_total_including_baseline": len(same_day_pairs),
            "same_day_net_contribution": round(sum(p["net_contribution"] for p in same_day_post), 4),
            "same_day_net_contribution_total_including_baseline": round(sum(p["net_contribution"] for p in same_day_pairs), 4),
            "direction_order_unknown": True,
            "rebuy_higher_within_3td_count": len(rebuy_post),
            "rebuy_higher_within_3td_total_including_baseline": len(rebuy_events),
        },
        "same_day_pairs": same_day_pairs,
        "rebuy_events": rebuy_events,
        "pre_contract_baseline": pre_contract_baseline_trades,
    }


# ------------------------------------------------------------------ CLI

# ------------------------------------------------------------------ check-time-stops (read-only)

TIME_STOP_DETACHED_PROFIT_PCT = 2.0
TIME_STOP_DEFAULT_DAYS_BY_TRACK = {"active": 3, "trend": 5}


def _load_price_snapshot(prices: dict[str, Any] | None, prices_path: str | Path | None) -> dict[str, dict[str, float | None]]:
    """Normalize optional price snapshot JSON into {canonical_code: {price, cost}}."""
    raw: Any = prices
    if raw is None and prices_path is not None:
        path = Path(prices_path).expanduser()
        raw = json.loads(path.read_text(encoding="utf-8"))
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("price snapshot must be a JSON object")
    positions = raw.get("positions")
    if isinstance(positions, list):
        out: dict[str, dict[str, float | None]] = {}
        for entry in positions:
            if not isinstance(entry, dict):
                continue
            raw_code = entry.get("thscode") or entry.get("code")
            try:
                code = _norm_code(raw_code)
            except ValueError:
                continue
            quote = entry.get("quote") if isinstance(entry.get("quote"), dict) else {}
            price: float | None = None
            for key in ("cur", "price", "current_price", "last"):
                val = _safe_float(quote.get(key) if key in quote else entry.get(key))
                if val is not None and val > 0:
                    price = val
                    break
            cost: float | None = None
            for key in ("t1_cost", "cost", "cost_price", "avg_cost"):
                val = _safe_float(entry.get(key))
                if val is not None and val > 0:
                    cost = val
                    break
            out[code] = {"price": price, "cost": cost}
        return out
    for container_key in ("quotes", "prices", "positions"):
        if isinstance(raw.get(container_key), dict):
            raw = raw[container_key]
            break

    out = {}
    for raw_code, entry in raw.items():
        if raw_code in ("schema_version", "as_of", "trade_date", "source"):
            continue
        try:
            code = _norm_code(raw_code)
        except ValueError:
            continue
        price: float | None = None
        cost: float | None = None
        if isinstance(entry, dict):
            for key in ("price", "cur", "current_price", "last"):
                val = _safe_float(entry.get(key))
                if val is not None and val > 0:
                    price = val
                    break
            for key in ("cost", "cost_price", "avg_cost", "t1_cost"):
                val = _safe_float(entry.get(key))
                if val is not None and val > 0:
                    cost = val
                    break
        else:
            val = _safe_float(entry)
            if val is not None and val > 0:
                price = val
        out[code] = {"price": price, "cost": cost}
    return out


def check_time_stops(
    *,
    as_of: str | None = None,
    prices: dict[str, Any] | None = None,
    prices_path: str | Path | None = None,
    lifecycle_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Read-only 3/5 trading-day time-stop inspector over open entry contracts.

    Uses cached real trading dates from runtime_calendar (never natural-day math) and never
    mutates the lifecycle ledger or any position.
    """
    current = (now or dt.datetime.now(SHANGHAI)).astimezone(SHANGHAI)
    as_of_iso = _norm_date(as_of, "date") if as_of else current.date().isoformat()
    path = resolve_lifecycle_path(lifecycle_path, runtime_dir=runtime_dir)
    events, ledger_status = read_events(path)
    if ledger_status == "unreadable":
        return {
            "status": "error",
            "mode": "read_only_diagnostic",
            "auto_modify_contracts": False,
            "auto_order": False,
            "as_of": as_of_iso,
            "lifecycle_status": "unreadable",
            "count_basis": "inclusive_of_effective_date",
            "calendar_incomplete": False,
            "trading_days_source": "runtime_calendar_cached_trading_dates",
            "open_contract_count": 0,
            "time_stop_due_count": 0,
            "time_stop_due": [],
            "detached_from_cost_count": 0,
            "detached_from_cost": [],
            "not_due_count": 0,
            "invalid_contracts": [],
            "error": "lifecycle ledger unreadable",
        }
    contracts, _ = _replay_state(events)
    open_contracts = [c for c in contracts.values() if c.get("status") == "open"]
    open_contracts.sort(key=lambda c: (str(c.get("effective_date") or ""), str(c.get("contract_id") or "")))

    ordered_dates, calendar_incomplete = _time_stop_calendar(as_of_iso, open_contracts, runtime_dir)
    snapshot = _load_price_snapshot(prices, prices_path)

    due_items: list[dict[str, Any]] = []
    detached_items: list[dict[str, Any]] = []
    not_due_count = 0
    invalid_contracts: list[dict[str, Any]] = []

    for contract in open_contracts:
        cid = str(contract.get("contract_id") or "")
        code_raw = contract.get("code")
        try:
            code = _norm_code(code_raw)
        except ValueError:
            invalid_contracts.append({"contract_id": cid, "reason": "invalid_code"})
            continue
        try:
            eff_iso = _norm_date(contract.get("effective_date"), "effective_date")
        except ValueError:
            invalid_contracts.append({"contract_id": cid, "code": code, "reason": "invalid_effective_date"})
            continue

        if calendar_incomplete:
            due_items.append({
                "contract_id": cid,
                "code": code,
                "track": str(contract.get("track") or "").strip().lower() or None,
                "effective_date": eff_iso,
                "trading_days_held": None,
                "target_hold_days": contract.get("target_hold_days"),
                "price": None,
                "cost": None,
                "unrealized_pnl_pct": None,
                "price_status": "calendar_incomplete",
                "reason": "calendar_incomplete",
            })
            continue

        held_dates = [d for d in ordered_dates if eff_iso <= d <= as_of_iso]
        trading_days_held = len(held_dates)

        raw_target = contract.get("target_hold_days")
        track = str(contract.get("track") or "").strip().lower()
        if isinstance(raw_target, int) and not isinstance(raw_target, bool) and raw_target > 0:
            target_days = raw_target
            target_basis = "contract"
        else:
            target_days = TIME_STOP_DEFAULT_DAYS_BY_TRACK.get(track, 5)
            target_basis = "track_default"

        if trading_days_held < target_days:
            not_due_count += 1
            continue

        quote = snapshot.get(code) or {}
        price = quote.get("price")
        cost = quote.get("cost")
        unrealized_pct: float | None = None
        if price is None or price <= 0:
            price_status = "price_unavailable"
            reason = "target_hold_days_reached_price_unavailable"
        elif cost is None or cost <= 0:
            price_status = "cost_unavailable"
            reason = "target_hold_days_reached_cost_unavailable"
        else:
            unrealized_pct = round((price / cost - 1.0) * 100.0, 4)
            if unrealized_pct >= TIME_STOP_DETACHED_PROFIT_PCT:
                detached_items.append({
                    "contract_id": cid,
                    "code": code,
                    "track": track or None,
                    "effective_date": eff_iso,
                    "trading_days_held": trading_days_held,
                    "target_hold_days": target_days,
                    "price": round(price, 4),
                    "cost": round(cost, 4),
                    "unrealized_pnl_pct": unrealized_pct,
                    "price_status": "available",
                    "reason": "detached_from_cost_profit_ge_2pct",
                })
                continue
            price_status = "available"
            reason = "target_hold_days_reached"

        due_items.append({
            "contract_id": cid,
            "code": code,
            "track": track or None,
            "effective_date": eff_iso,
            "trading_days_held": trading_days_held,
            "target_hold_days": target_days,
            "target_hold_days_basis": target_basis,
            "price": round(price, 4) if isinstance(price, (int, float)) and not isinstance(price, bool) else None,
            "cost": round(cost, 4) if isinstance(cost, (int, float)) and not isinstance(cost, bool) else None,
            "unrealized_pnl_pct": unrealized_pct,
            "price_status": price_status,
            "reason": reason,
        })

    if ledger_status == "corrupt_partial":
        report_status = "degraded"
    elif calendar_incomplete:
        report_status = "degraded"
    else:
        report_status = "ok"
    return {
        "status": report_status,
        "mode": "read_only_diagnostic",
        "auto_modify_contracts": False,
        "auto_order": False,
        "as_of": as_of_iso,
        "lifecycle_status": ledger_status,
        "count_basis": "inclusive_of_effective_date",
        "calendar_incomplete": calendar_incomplete,
        "trading_days_source": "runtime_calendar_cached_trading_dates",
        "open_contract_count": len(open_contracts),
        "time_stop_due_count": len(due_items),
        "time_stop_due": due_items,
        "detached_from_cost_count": len(detached_items),
        "detached_from_cost": detached_items,
        "not_due_count": not_due_count,
        "invalid_contracts": invalid_contracts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Local trade lifecycle ledger, cooldowns, pre-trade gate & weekly audit")
    sub = parser.add_subparsers(dest="command", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--lifecycle-path", default=None, help="Override trade_lifecycle.jsonl path (must be outside git)")
        p.add_argument("--runtime-dir", default=None, help="Override runtime dir (default MODEBOT_INTRADAY_DIR)")

    p_pa = sub.add_parser("plan-add", help="Add a new open entry_contract")
    p_pa.add_argument("--code", required=True)
    p_pa.add_argument("--track", choices=VALID_TRACKS, required=True)
    p_pa.add_argument("--entry-zone", required=True, help="Format: low,high")
    p_pa.add_argument("--invalidation-price", type=float, required=True)
    p_pa.add_argument("--max-weight-pct", type=float, required=True)
    p_pa.add_argument("--target-hold-days", type=int, required=True)
    p_pa.add_argument("--decision-id", default=None)
    p_pa.add_argument("--thesis-id", default=None)
    p_pa.add_argument("--effective-date", default=None)
    _add_common(p_pa)

    p_pc = sub.add_parser("plan-close", help="Close or cancel an entry_contract")
    p_pc.add_argument("--contract-id", default=None)
    p_pc.add_argument("--code", default=None)
    p_pc.add_argument("--status", choices=("closed", "cancelled"), default="closed")
    p_pc.add_argument("--reason", default=None)
    p_pc.add_argument("--close-date", default=None)
    _add_common(p_pc)

    p_pl = sub.add_parser("plan-list", help="List entry contracts")
    p_pl.add_argument("--code", default=None)
    p_pl.add_argument("--status", choices=(*VALID_CONTRACT_STATUSES, "all"), default="open")
    _add_common(p_pl)

    p_ca = sub.add_parser("cooldown-add", help="Record a cooldown_exit (+3 trading days)")
    p_ca.add_argument("--code", required=True)
    p_ca.add_argument("--exit-date", required=True)
    p_ca.add_argument("--exit-price", type=float, required=True)
    p_ca.add_argument("--reason", choices=VALID_COOLDOWN_REASONS, required=True)
    p_ca.add_argument("--derived-from", default=None)
    _add_common(p_ca)

    p_cl = sub.add_parser("cooldown-list", help="List cooldown_exit events")
    p_cl.add_argument("--code", default=None)
    p_cl.add_argument("--as-of", default=None)
    p_cl.add_argument("--active-only", action="store_true")
    _add_common(p_cl)

    p_dc = sub.add_parser("derive-cooldowns", help="Derive cooldowns from read-only portfolio.sqlite")
    p_dc.add_argument("--trade-date", required=True)
    p_dc.add_argument("--portfolio-db", required=True)
    p_dc.add_argument("--account", default=None)
    p_dc.add_argument("--dry-run", action="store_true")
    _add_common(p_dc)

    p_pt = sub.add_parser("pre-trade-check", help="Explicit manual pre-trade check")
    p_pt.add_argument("--code", required=True)
    p_pt.add_argument("--price", type=float, required=True)
    p_pt.add_argument("--side", choices=("buy", "sell"), default="buy")
    p_pt.add_argument("--as-of", default=None)
    _add_common(p_pt)

    p_aw = sub.add_parser("audit-week", help="Run Friday 3-metric weekly audit")
    p_aw.add_argument("--week-end", required=True)
    p_aw.add_argument("--portfolio-db", required=True)
    p_aw.add_argument("--effective-from", default=None)
    p_aw.add_argument("--account", default=None)
    _add_common(p_aw)

    p_ts = sub.add_parser("check-time-stops", help="Read-only 3/5 trading-day time-stop inspector")
    p_ts.add_argument("--date", default=None, help="As-of trade date YYYY-MM-DD (default today)")
    p_ts.add_argument("--prices", "--price-snapshot", dest="prices_path", default=None, help="Optional price snapshot JSON path")
    _add_common(p_ts)

    args = parser.parse_args(argv)
    try:
        if args.command == "plan-add":
            res = plan_add(
                code=args.code,
                track=args.track,
                entry_zone=args.entry_zone,
                invalidation_price=args.invalidation_price,
                max_weight_pct=args.max_weight_pct,
                target_hold_days=args.target_hold_days,
                decision_id=args.decision_id,
                thesis_id=args.thesis_id,
                effective_date=args.effective_date,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "plan-close":
            res = plan_close(
                contract_id=args.contract_id,
                code=args.code,
                status=args.status,
                reason=args.reason,
                close_date=args.close_date,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "plan-list":
            res = plan_list(
                code=args.code,
                status=args.status,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "cooldown-add":
            res = cooldown_add(
                code=args.code,
                exit_date=args.exit_date,
                exit_price=args.exit_price,
                reason=args.reason,
                derived_from=args.derived_from,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "cooldown-list":
            res = cooldown_list(
                code=args.code,
                as_of=args.as_of,
                active_only=args.active_only,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "derive-cooldowns":
            res = derive_cooldowns(
                trade_date=args.trade_date,
                portfolio_db=args.portfolio_db,
                account=args.account,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
                dry_run=args.dry_run,
            )
        elif args.command == "pre-trade-check":
            res = pre_trade_check(
                code=args.code,
                price=args.price,
                side=args.side,
                as_of=args.as_of,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        elif args.command == "check-time-stops":
            res = check_time_stops(
                as_of=args.date,
                prices_path=args.prices_path,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        else:
            res = audit_week(
                week_end=args.week_end,
                portfolio_db=args.portfolio_db,
                effective_from=args.effective_from,
                account=args.account,
                lifecycle_path=args.lifecycle_path,
                runtime_dir=args.runtime_dir,
            )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if args.command == "check-time-stops" and isinstance(res, dict) and res.get("status") == "error":
            return 1
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
