#!/usr/bin/env python3
"""Unified holdings retrieval helper for portfolio-sync.

Retrieves verified broker holdings from the authoritative portfolio-sync private
SQLite ledger (default: ~/.local/share/investrag-portfolio/portfolio.sqlite).
Eliminates reliance on duplicated daily markdown/json holdings files in the workspace.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path.home() / ".local/share/investrag-portfolio/portfolio.sqlite"
FALLBACK_LEGACY_JSON = Path("01_sources/research/daily/latest_holdings.json")


def get_latest_holdings(
    account_id: str | None = None,
    db_path: Path | str | None = None,
    date: str | None = None,
) -> dict[str, Any]:
    """Retrieve the latest observed holdings snapshot from portfolio-sync SQLite.

    Returns a normalized dictionary:
    {
        "status": "observed" | "fallback" | "unavailable",
        "date": "YYYY-MM-DD",
        "source_time": "ISO8601",
        "positions": list of position dicts,
        "source": "portfolio_sync_sqlite" | "legacy_file" | "none"
    }
    """
    resolved_db = Path(db_path or os.environ.get("PORTFOLIO_DB") or DEFAULT_DB_PATH).expanduser()

    # 1. Authoritative: Query private SQLite database
    if resolved_db.is_file():
        try:
            with sqlite3.connect(f"file:{resolved_db}?mode=ro", uri=True) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                if date:
                    if account_id:
                        row = cursor.execute(
                            "SELECT date, source_time, payload FROM observed_snapshots "
                            "WHERE date = ? AND account = ? ORDER BY run_id DESC LIMIT 1",
                            (date, str(account_id)),
                        ).fetchone()
                    else:
                        row = cursor.execute(
                            "SELECT date, source_time, payload FROM observed_snapshots "
                            "WHERE date = ? ORDER BY run_id DESC LIMIT 1",
                            (date,),
                        ).fetchone()
                else:
                    if account_id:
                        row = cursor.execute(
                            "SELECT date, source_time, payload FROM observed_snapshots "
                            "WHERE account = ? ORDER BY date DESC, run_id DESC LIMIT 1",
                            (str(account_id),),
                        ).fetchone()
                    else:
                        row = cursor.execute(
                            "SELECT date, source_time, payload FROM observed_snapshots "
                            "ORDER BY date DESC, run_id DESC LIMIT 1"
                        ).fetchone()

                if row and row["payload"]:
                    payload = json.loads(row["payload"])
                    raw_positions = payload.get("positions", [])
                    norm_positions = []
                    for p in raw_positions:
                        norm_p = {
                            "code": p.get("code", ""),
                            "name": p.get("name", ""),
                            "quantity": int(p.get("quantity", 0)),
                            "price": float(p.get("price", 0.0)),
                            "cost": float(p.get("cost", 0.0)),
                            "value": float(p.get("value", 0.0)),
                            "market": str(p.get("market", "1")),
                        }
                        norm_positions.append(norm_p)

                    return {
                        "status": "observed",
                        "date": row["date"],
                        "source_time": row["source_time"],
                        "account_id": payload.get("account_id") or account_id,
                        "positions": norm_positions,
                        "position_count": len(norm_positions),
                        "total_market_value": sum(p["value"] for p in norm_positions),
                        "source": "portfolio_sync_sqlite",
                    }
        except (sqlite3.Error, json.JSONDecodeError, OSError) as err:
            sys.stderr.write(f"warning: sqlite query failed ({err}), trying fallback\n")

    # 2. Legacy fallback: check workspace legacy file if present (for backward compatibility)
    legacy_file = FALLBACK_LEGACY_JSON
    if legacy_file.is_file():
        try:
            with open(legacy_file, encoding="utf-8") as f:
                data = json.load(f)
                file_date = data.get("date")
                if date and file_date != date:
                    pass
                else:
                    positions = data.get("positions", [])
                    return {
                        "status": "fallback",
                        "date": file_date,
                        "source_time": data.get("query_time"),
                        "account_id": account_id,
                        "positions": positions,
                        "position_count": len(positions),
                        "total_market_value": sum(float(p.get("value", 0)) for p in positions),
                        "source": "legacy_file",
                    }
        except (OSError, json.JSONDecodeError) as err:
            sys.stderr.write(f"warning: legacy fallback read failed: {err}\n")

    return {
        "status": "unavailable",
        "date": None,
        "source_time": None,
        "account_id": account_id,
        "positions": [],
        "position_count": 0,
        "total_market_value": 0.0,
        "source": "none",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account", help="filter by account id")
    parser.add_argument("--db", help="path to portfolio.sqlite")
    parser.add_argument("--date", help="historical date YYYY-MM-DD")
    parser.add_argument("--format", choices=["json", "plain"], default="json")
    args = parser.parse_args()

    result = get_latest_holdings(account_id=args.account, db_path=args.db, date=args.date)

    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(f"Status: {result['status']} | Date: {result['date']} | Source: {result['source']}")
        print(f"Total Market Value: {result['total_market_value']:,.2f} ({result['position_count']} positions)")
        for p in result["positions"]:
            print(f"  {p['code']} {p['name']}: {p['quantity']}股 @ 现价{p['price']} (市值: {p['value']:,.2f})")
    return 0 if result["status"] != "unavailable" else 1


if __name__ == "__main__":
    sys.exit(main())
