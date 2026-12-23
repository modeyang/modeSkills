#!/usr/bin/env python3
"""Unified holdings retrieval helper for portfolio-sync.

Retrieves verified broker holdings from the authoritative portfolio-sync private
SQLite ledger (default: ~/.local/share/investrag-portfolio/portfolio.sqlite).

Enforces the same quality gate as portfolio_collector.py::latest:
  * provenance == 'observed'
  * date_confirmed is True
  * completeness == 'complete'

If the latest snapshot fails the quality gate, returns status='unverified' with an
explicit reason rather than silently returning a dirty snapshot or masking it with
an older snapshot (unless --allow-last-complete is explicitly requested, in which
case stale_newer_unverified=True is attached).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path.home() / ".local/share/investrag-portfolio/portfolio.sqlite"
SHANGHAI = dt.timezone(dt.timedelta(hours=8))
_CODE_6_RE = re.compile(r"^([0-9]{6})(?:\.(SH|SZ|BJ))?$", re.IGNORECASE)


def infer_exchange(code: str) -> tuple[str, str, str]:
    """Infer A-share exchange from 6-digit security code.

    Mapping:
      * 92xxxx / 4xxxxx / 8xxxxx -> BJ (check 92 before 9!)
      * 6xxxxx / 9xxxxx          -> SH
      * 0xxxxx / 2xxxxx / 3xxxxx -> SZ
      * otherwise                -> UNKNOWN

    Returns (clean_code_6, exchange, thscode).
    """
    raw = str(code or "").strip().upper()
    match = _CODE_6_RE.fullmatch(raw)
    if not match:
        digits = re.sub(r"[^0-9]", "", raw)
        if len(digits) == 6:
            clean = digits
            explicit_suffix = None
        else:
            return raw, "UNKNOWN", raw
    else:
        clean = match.group(1)
        explicit_suffix = match.group(2).upper() if match.group(2) else None

    if explicit_suffix in ("SH", "SZ", "BJ"):
        exchange = explicit_suffix
    elif clean.startswith(("92", "4", "8")):
        exchange = "BJ"
    elif clean.startswith(("6", "9")):
        exchange = "SH"
    elif clean.startswith(("0", "2", "3")):
        exchange = "SZ"
    else:
        exchange = "UNKNOWN"

    thscode = f"{clean}.{exchange}" if exchange in ("SH", "SZ", "BJ") else clean
    return clean, exchange, thscode


def _parse_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    text = str(value).strip().replace(",", "")
    if not text or text in ("-", "--", "N/A", "null", "None"):
        return None
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def _parse_quantity(value: Any) -> int | float:
    dec = _parse_decimal(value)
    if dec is None:
        return 0
    if dec == dec.to_integral_value():
        return int(dec)
    return float(dec)


def _parse_money(value: Any) -> float:
    dec = _parse_decimal(value)
    return float(dec) if dec is not None else 0.0


def _parse_time(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _quality_gate_failures(payload: dict[str, Any]) -> list[str]:
    failures: list[str] = []
    if payload.get("provenance") != "observed":
        failures.append(f"provenance={payload.get('provenance')!r}")
    if payload.get("date_confirmed") is not True:
        failures.append(f"date_confirmed={payload.get('date_confirmed')!r}")
    if payload.get("completeness") != "complete":
        failures.append(f"completeness={payload.get('completeness')!r}")
    return failures


def _normalize_positions(raw_positions: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_positions, list):
        return []
    out: list[dict[str, Any]] = []
    for pos in raw_positions:
        if not isinstance(pos, dict):
            continue
        clean_code, exchange, thscode = infer_exchange(str(pos.get("code", "")))
        out.append({
            "code": clean_code,
            "thscode": thscode,
            "exchange": exchange,
            "name": str(pos.get("name", "") or ""),
            "quantity": _parse_quantity(pos.get("quantity")),
            "price": _parse_money(pos.get("price")),
            "cost": _parse_money(pos.get("cost")),
            "value": _parse_money(pos.get("value")),
        })
    return out


def _candidate_sort_key(item: dict[str, Any], row_date: str, row_source_time: str, run_id: int) -> tuple[Any, ...]:
    src_dt = _parse_time(item.get("source_time") or item.get("observation_time") or row_source_time)
    fetched_dt = _parse_time(item.get("fetched_at")) or dt.datetime.min.replace(tzinfo=dt.UTC)
    if src_dt is not None:
        return (1, src_dt.astimezone(dt.UTC), fetched_dt.astimezone(dt.UTC), run_id)
    return (0, str(row_date or ""), str(row_source_time or ""), run_id)


def _format_snapshot_response(
    *,
    status: str,
    date_val: str | None,
    source_time: str | None,
    positions: list[dict[str, Any]],
    source: str,
    account_id: str | None,
    include_account_id: bool,
    reason: str | None = None,
    stale_newer_unverified: bool = False,
    newer_unverified_reason: str | None = None,
) -> dict[str, Any]:
    total_mv = round(sum(Decimal(str(p["value"])) for p in positions), 2) if positions else Decimal("0.0")
    result: dict[str, Any] = {
        "status": status,
        "date": date_val,
        "source_time": source_time,
        "positions": positions,
        "position_count": len(positions),
        "total_market_value": float(total_mv),
        "source": source,
    }
    if reason is not None:
        result["reason"] = reason
    if stale_newer_unverified:
        result["stale_newer_unverified"] = True
        if newer_unverified_reason:
            result["newer_unverified_reason"] = newer_unverified_reason
    if include_account_id:
        result["account_id"] = account_id
    return result


def get_latest_holdings(
    account_id: str | None = None,
    db_path: Path | str | None = None,
    date: str | None = None,
    *,
    include_account_id: bool = False,
    allow_last_complete: bool = False,
    legacy_json_path: Path | str | None = None,
) -> dict[str, Any]:
    """Retrieve the latest quality-gated observed holdings snapshot from portfolio-sync SQLite.

    Never silently falls back to a CWD-relative legacy file unless legacy_json_path
    is explicitly passed by the caller. Strips account_id by default.
    """
    resolved_db = Path(db_path or os.environ.get("PORTFOLIO_DB") or DEFAULT_DB_PATH).expanduser()

    if resolved_db.is_file():
        try:
            with sqlite3.connect(f"file:{resolved_db}?mode=ro", uri=True) as conn:
                conn.row_factory = sqlite3.Row
                tables = {
                    row[0]
                    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                candidates: list[tuple[tuple[Any, ...], dict[str, Any], str, str | None, str | None]] = []

                if "observed_snapshots" in tables:
                    query = "SELECT run_id, account, date, source_time, payload FROM observed_snapshots WHERE 1=1"
                    params: list[Any] = []
                    if date:
                        query += " AND date = ?"
                        params.append(date)
                    if account_id:
                        query += " AND account = ?"
                        params.append(str(account_id))
                    for row in conn.execute(query, params).fetchall():
                        try:
                            payload = json.loads(row["payload"])
                        except (TypeError, json.JSONDecodeError):
                            continue
                        if not isinstance(payload, dict):
                            continue
                        sort_key = _candidate_sort_key(payload, row["date"], row["source_time"], int(row["run_id"]))
                        candidates.append((sort_key, payload, row["date"], row["source_time"], row["account"]))

                if "imported" in tables:
                    query = "SELECT rowid, account, date, payload FROM imported WHERE 1=1"
                    params = []
                    if date:
                        query += " AND date = ?"
                        params.append(date)
                    if account_id:
                        query += " AND account = ?"
                        params.append(str(account_id))
                    for row in conn.execute(query, params).fetchall():
                        try:
                            payload = json.loads(row["payload"])
                        except (TypeError, json.JSONDecodeError):
                            continue
                        if not isinstance(payload, dict):
                            continue
                        src_time = payload.get("source_time") or f"{row['date']}T00:00:00+08:00"
                        sort_key = _candidate_sort_key(payload, row["date"], src_time, int(row["rowid"]))
                        candidates.append((sort_key, payload, row["date"], src_time, row["account"]))

                if candidates:
                    candidates.sort(key=lambda item: item[0], reverse=True)
                    _, latest_payload, latest_date, latest_src_time, latest_acct = candidates[0]
                    failures = _quality_gate_failures(latest_payload)

                    if not failures:
                        norm_positions = _normalize_positions(latest_payload.get("positions"))
                        return _format_snapshot_response(
                            status="observed",
                            date_val=latest_date,
                            source_time=latest_src_time,
                            positions=norm_positions,
                            source="portfolio_sync_sqlite",
                            account_id=latest_payload.get("account_id") or latest_acct or account_id,
                            include_account_id=include_account_id,
                        )

                    latest_reason = "latest_snapshot_failed_quality_gate: " + ", ".join(failures)
                    if allow_last_complete:
                        for _, payload, cand_date, cand_src_time, cand_acct in candidates[1:]:
                            if not _quality_gate_failures(payload):
                                norm_positions = _normalize_positions(payload.get("positions"))
                                return _format_snapshot_response(
                                    status="observed",
                                    date_val=cand_date,
                                    source_time=cand_src_time,
                                    positions=norm_positions,
                                    source="portfolio_sync_sqlite",
                                    account_id=payload.get("account_id") or cand_acct or account_id,
                                    include_account_id=include_account_id,
                                    stale_newer_unverified=True,
                                    newer_unverified_reason=latest_reason,
                                )

                    return _format_snapshot_response(
                        status="unverified",
                        date_val=latest_date,
                        source_time=latest_src_time,
                        positions=[],
                        source="portfolio_sync_sqlite",
                        account_id=latest_payload.get("account_id") or latest_acct or account_id,
                        include_account_id=include_account_id,
                        reason=latest_reason,
                    )
        except (sqlite3.Error, json.JSONDecodeError, OSError) as err:
            sys.stderr.write(f"warning: sqlite query failed ({err})\n")

    # Explicit legacy JSON path only (never silently resolve CWD-relative paths).
    if legacy_json_path is not None:
        legacy_file = Path(legacy_json_path).expanduser()
        if legacy_file.is_file():
            try:
                data = json.loads(legacy_file.read_text(encoding="utf-8"))
                file_date = data.get("date")
                if not date or file_date == date:
                    positions = _normalize_positions(data.get("positions", []))
                    return _format_snapshot_response(
                        status="fallback",
                        date_val=file_date,
                        source_time=data.get("query_time"),
                        positions=positions,
                        source="legacy_file",
                        account_id=account_id,
                        include_account_id=include_account_id,
                    )
            except (OSError, json.JSONDecodeError) as err:
                sys.stderr.write(f"warning: legacy file read failed ({err})\n")

    return _format_snapshot_response(
        status="unavailable",
        date_val=None,
        source_time=None,
        positions=[],
        source="none",
        account_id=account_id,
        include_account_id=include_account_id,
        reason="no_matching_snapshot",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", help="filter by account id")
    parser.add_argument("--db", help="path to portfolio.sqlite")
    parser.add_argument("--date", help="historical date YYYY-MM-DD")
    parser.add_argument("--include-account-id", action="store_true", help="explicitly include account_id in output")
    parser.add_argument(
        "--allow-last-complete",
        action="store_true",
        help="if latest snapshot is unverified, return latest prior complete snapshot with stale_newer_unverified=true",
    )
    parser.add_argument("--legacy-json", default=None, help="explicit legacy holdings JSON path (disabled by default)")
    parser.add_argument("--format", choices=["json", "plain"], default="json")
    args = parser.parse_args(argv)

    result = get_latest_holdings(
        account_id=args.account,
        db_path=args.db,
        date=args.date,
        include_account_id=args.include_account_id,
        allow_last_complete=args.allow_last_complete,
        legacy_json_path=args.legacy_json,
    )

    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Status: {result['status']} | Date: {result['date']} | Source: {result['source']}")
        if result.get("reason"):
            print(f"Reason: {result['reason']}")
        print(f"Total Market Value: {result['total_market_value']:,.2f} ({result['position_count']} positions)")
        for p in result["positions"]:
            print(f"  {p['thscode']} {p['name']}: {p['quantity']}股 @ 现价{p['price']} (市值: {p['value']:,.2f})")
    return 0 if result["status"] in ("observed", "fallback") else 1


if __name__ == "__main__":
    sys.exit(main())
