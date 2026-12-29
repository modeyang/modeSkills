#!/usr/bin/env python3
"""Build a current-day SectorPanel using cached Hithink index membership and daily bars."""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import json
import math
import os
import sys
import tempfile
from pathlib import Path
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _duckdb_lock import (
    DUCKDB_LOCK_BASE_BACKOFF,
    DUCKDB_LOCK_MAX_RETRIES,
    DUCKDB_LOCK_PATH,
    DUCKDB_SUBCOMMANDS,
    ENV_DUCKDB_LOCK_PATH,
    QFQ_CHECK_CMD,
    QFQ_SYNC_CMD,
    REMOTE_CMD_TIMEOUT,
    duckdb_file_lock as _duckdb_file_lock,
    is_transient_lock_error as _is_transient_lock_error,
    needs_duckdb_lock as _needs_duckdb_lock,
    resolve_duckdb_lock_path as _resolve_duckdb_lock_path,
    run_hithink_cmd,
)

SH = ZoneInfo("Asia/Shanghai")
BENCHMARK = "883957.TI"  # 同花顺全A(沪深京)
CATALOG_TTL_DAYS = 30
MEMBERS_TTL_DAYS = 7
INDUSTRY_PREFIX = "881"
MA20_SCOPE = "ths_industry_l2_90"
MARKET_CLOSE = dt.time(15, 0)
DUCKDB_CMD_TIMEOUT = 60.0


def _now() -> dt.datetime:
    return dt.datetime.now(SH)


def _run_hithink(*args: str) -> dict[str, Any]:
    return run_hithink_cmd(
        *args,
        require_env_file=True,
        duckdb_timeout=DUCKDB_CMD_TIMEOUT,
        remote_timeout=REMOTE_CMD_TIMEOUT,
    )


def _write_cache(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(value, ensure_ascii=False))
            handle.flush()
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def _read_cache(path: Path, ttl_days: int, as_of: dt.date, refresh: bool) -> dict[str, Any] | None:
    if refresh or not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        fetched = dt.datetime.fromisoformat(value["fetched_at"]).date()
        age = (as_of - fetched).days
        if value.get("schema_version") == 1 and 0 <= age <= ttl_days and isinstance(value.get("items"), list):
            value["cache_age_days"] = age
            value["cache_hit"] = True
            return value
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        pass
    return None


def _catalog(tag: str, cache_dir: Path, as_of: dt.date, refresh: bool) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    path = cache_dir / f"catalog_{tag}.json"
    cached = _read_cache(path, CATALOG_TTL_DAYS, as_of, refresh)
    if cached is None:
        result = _run_hithink("index", "catalog", "--tag", tag)
        items = result.get("data", {}).get("item")
        if not isinstance(items, list) or not items:
            raise RuntimeError(f"index catalog {tag} returned no items")
        cached = {
            "schema_version": 1,
            "kind": "catalog",
            "category": tag,
            "source": "hithink-finance index.catalog",
            "fetched_at": _now().isoformat(timespec="seconds"),
            "items": items,
        }
        _write_cache(path, cached)
        cached.update(cache_age_days=0, cache_hit=False)
    return cached["items"], {
        "fetched_at": cached["fetched_at"],
        "cache_age_days": cached["cache_age_days"],
        "cache_hit": cached["cache_hit"],
        "ttl_days": CATALOG_TTL_DAYS,
        "item_count": len(cached["items"]),
    }


def _members(code: str, cache_dir: Path, as_of: dt.date, refresh: bool) -> tuple[list[dict[str, str]], str, bool]:
    path = cache_dir / f"constituents_{code.replace('.', '_')}.json"
    cached = _read_cache(path, MEMBERS_TTL_DAYS, as_of, refresh)
    if cached is None:
        result = _run_hithink("index", "constituents", "--thscode", code)
        items = result.get("data", {}).get("item")
        if not isinstance(items, list):
            raise RuntimeError(f"index constituents {code} returned invalid items")
        normalized = [
            {"code": row["thscode"], "name": row["name"]}
            for row in items
            if isinstance(row, dict)
            and isinstance(row.get("thscode"), str)
            and isinstance(row.get("name"), str)
            and row["thscode"].strip()
            and row["name"].strip()
        ]
        cached = {
            "schema_version": 1,
            "kind": "constituents",
            "index_code": code,
            "source": "hithink-finance index.constituents",
            "fetched_at": _now().isoformat(timespec="seconds"),
            "items": normalized,
        }
        _write_cache(path, cached)
        cached.update(cache_age_days=0, cache_hit=False)
    fetched_date = dt.datetime.fromisoformat(cached["fetched_at"]).date()
    return cached["items"], fetched_date.isoformat(), cached["cache_hit"]


def _ms(day: dt.date, end_of_day: bool = False) -> int:
    stamp = dt.datetime.combine(day, dt.time.min, tzinfo=SH)
    if end_of_day:
        stamp += dt.timedelta(days=1, milliseconds=-1)
    return round(stamp.timestamp() * 1000)


def _index_bars(code: str, start: dt.date, as_of: dt.date) -> list[dict[str, Any]]:
    result = _run_hithink(
        "index", "history", "--thscode", code,
        "--start-ms", str(_ms(start)), "--end-ms", str(_ms(as_of, end_of_day=True)),
    )
    items = result.get("data", {}).get("item")
    if not isinstance(items, list):
        raise RuntimeError(f"index history {code} returned invalid items")
    bars = []
    for row in items:
        if not isinstance(row, dict):
            continue
        raw_ms, raw_close = row.get("date_ms"), row.get("close_price")
        if (
            isinstance(raw_ms, bool) or not isinstance(raw_ms, int) or not 0 < raw_ms < 4.1e12
            or isinstance(raw_close, bool) or not isinstance(raw_close, (int, float))
            or not 0 < raw_close < 1e12
        ):
            continue
        day = dt.datetime.fromtimestamp(raw_ms / 1000, SH).date()
        close = raw_close
        if day <= as_of:
            bars.append({"date": day.isoformat(), "close": close})
    return sorted({bar["date"]: bar for bar in bars}.values(), key=lambda bar: bar["date"])


def _format_qfq_date_mismatch(latest_day: str, as_of: dt.date) -> str:
    target = as_of.isoformat()
    if latest_day and latest_day > target:
        return (
            f"local qfq bars end at {latest_day}; expected {target} before scanning "
            f"(local DuckDB is ahead of --as-of; pass `--as-of {latest_day}` for the latest completed session)"
        )
    return (
        f"local qfq bars end at {latest_day or 'unknown'}; expected {target} before scanning. "
        f"Sync local DuckDB with `{QFQ_SYNC_CMD}` (note: `data sync`, not `db sync`; "
        "source ~/.config/openclaw/env first if API key is not in keyring), "
        f"then verify with `{QFQ_CHECK_CMD}` "
        "(scheduled sync: launchd `com.mode.market-sync` / ~/Library/Logs/market-sync/market-sync.log)"
    )


def _latest_completed_session(now: dt.datetime) -> dt.date:
    result = _run_hithink("market", "calendar")
    items = result.get("data", {}).get("item")
    if not isinstance(items, list) or not items:
        raise RuntimeError("market calendar returned no items")
    today = now.date()
    include_today = now.timetz().replace(tzinfo=None) >= MARKET_CLOSE
    sessions: list[dt.date] = []
    for row in items:
        raw = row.get("date") if isinstance(row, dict) else None
        if not isinstance(raw, str):
            continue
        digits = raw.strip().replace("-", "")
        if len(digits) != 8 or not digits.isdigit():
            continue
        try:
            day = dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8]))
        except ValueError:
            continue
        if day < today or (day == today and include_today):
            sessions.append(day)
    if not sessions:
        raise RuntimeError("market calendar contained no completed session on or before today")
    return max(sessions)


def _validate_as_of(as_of: dt.date, now: dt.datetime) -> None:
    today = now.date()
    if as_of == today:
        return
    if as_of > today:
        raise RuntimeError(
            f"this adapter uses current index membership; --as-of {as_of} cannot be in the future (today is {today})"
        )
    latest_session = _latest_completed_session(now)
    if as_of != latest_session:
        raise RuntimeError(
            "this adapter uses current index membership; "
            f"--as-of must be today ({today}) or the latest completed session ({latest_session}), got {as_of}"
        )


def _lag_error(latest_day: str, as_of: dt.date, *, sync_attempted: bool) -> RuntimeError:
    detail = _format_qfq_date_mismatch(latest_day, as_of)
    payload = {
        "local_latest_date": latest_day or None,
        "expected_as_of": as_of.isoformat(),
        "recommended_cmd": QFQ_SYNC_CMD,
        "sync_attempted": sync_attempted,
    }
    return RuntimeError(detail + "\n" + json.dumps(payload, ensure_ascii=False))


def _query_latest_qfq_date() -> str:
    query = _run_hithink("db", "query", "--sql", "SELECT MAX(date) AS latest_date FROM v_daily_qfq")
    rows = query.get("data")
    raw_latest = rows[0].get("latest_date") if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
    return str(raw_latest).strip()[:10] if raw_latest not in (None, "") else ""


def _run_qfq_sync(sync_runner: Callable[[], int] | None = None) -> None:
    """Sync local qfq bars through the shared DuckDB lock. No arbitrary shell command."""
    if sync_runner is not None:
        code = int(sync_runner())
        if code != 0:
            raise RuntimeError(f"hithink-finance data sync failed (exit {code})")
        return
    run_hithink_cmd(
        "data",
        "sync",
        require_env_file=True,
        duckdb_timeout=180.0,
    )


def _ensure_qfq_date(
    as_of: dt.date,
    *,
    auto_sync: bool = False,
    sync_runner: Callable[[], int] | None = None,
) -> None:
    target = as_of.isoformat()
    latest_day = _query_latest_qfq_date()
    sync_attempted = False
    sync_error = ""
    if auto_sync and (not latest_day or latest_day < target):
        sync_attempted = True
        try:
            _run_qfq_sync(sync_runner)
        except RuntimeError as exc:
            sync_error = str(exc)
        latest_day = _query_latest_qfq_date()
    if latest_day == target:
        return
    if not latest_day or latest_day < target:
        message = str(_lag_error(latest_day, as_of, sync_attempted=sync_attempted))
        if sync_error:
            message += f"\nsync_error: {sync_error}"
        raise RuntimeError(message)
    raise RuntimeError(_format_qfq_date_mismatch(latest_day, as_of))


def _stock_history(
    as_of: dt.date,
    temp_dir: Path,
    *,
    auto_sync: bool = False,
    sync_runner: Callable[[], int] | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], int]:
    _ensure_qfq_date(as_of, auto_sync=auto_sync, sync_runner=sync_runner)

    path = temp_dir / "stock_bars.csv"
    sql = (
        "SELECT thscode, date, close FROM v_daily_qfq "
        "WHERE date >= (SELECT MAX(date) - INTERVAL 150 DAY FROM v_daily_qfq) "
        "AND date <= (SELECT MAX(date) FROM v_daily_qfq) ORDER BY thscode, date"
    )
    _run_hithink("db", "export", "--sql", sql, "--output", str(path), "--file-format", "csv")
    history: dict[str, list[dict[str, Any]]] = {}
    count = 0
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            code = row.get("thscode", "")
            day = row.get("date", "")[:10]
            try:
                close = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if code and day and day <= as_of.isoformat() and math.isfinite(close) and close > 0:
                history.setdefault(code, []).append({"date": day, "close": close})
                count += 1
    return history, count


def build(
    as_of: dt.date,
    output: Path,
    cache_dir: Path,
    refresh: bool,
    workers: int,
    *,
    auto_sync: bool = False,
    sync_runner: Callable[[], int] | None = None,
) -> dict[str, Any]:
    now = _now()
    _validate_as_of(as_of, now)
    # Fail before the industry catalog fan-out. A stale local table must not spend ~200 remote calls.
    _ensure_qfq_date(as_of, auto_sync=auto_sync, sync_runner=sync_runner)
    cache_ref_day = max(as_of, now.date())

    industry_items, industry_cache = _catalog("industry", cache_dir, cache_ref_day, refresh)
    try:
        _, concept_cache = _catalog("cn_concept", cache_dir, cache_ref_day, refresh)
        concept_error = None
    except RuntimeError as exc:
        concept_cache, concept_error = None, str(exc)

    sectors = [
        {"code": row["thscode"], "name": row["name"]}
        for row in industry_items
        if isinstance(row, dict)
        and isinstance(row.get("thscode"), str)
        and row["thscode"].startswith(INDUSTRY_PREFIX)
        and row["thscode"].endswith(".TI")
        and isinstance(row.get("name"), str)
    ]
    if not sectors:
        raise RuntimeError("industry catalog contained no 881*.TI sectors")

    cache_dir.mkdir(parents=True, exist_ok=True)
    membership: dict[str, tuple[list[dict[str, str]], str, bool]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_members, sector["code"], cache_dir, cache_ref_day, refresh): sector["code"]
            for sector in sectors
        }
        for future in concurrent.futures.as_completed(futures):
            code = futures[future]
            try:
                membership[code] = future.result()
            except Exception:
                membership[code] = ([], "unavailable", False)

    start = as_of - dt.timedelta(days=150)
    index_codes = [BENCHMARK, *(sector["code"] for sector in sectors)]
    index_bars: dict[str, list[dict[str, Any]]] = {}
    index_errors: dict[str, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(_index_bars, code, start, as_of): code
            for code in index_codes
        }
        for future in concurrent.futures.as_completed(futures):
            code = futures[future]
            try:
                index_bars[code] = future.result()
            except Exception as exc:
                index_bars[code] = []
                index_errors[code] = type(exc).__name__
    if not index_bars.get(BENCHMARK):
        raise RuntimeError(f"benchmark {BENCHMARK} history unavailable")

    with tempfile.TemporaryDirectory(prefix="sector-panel-") as temp:
        stock_bars, stock_rows = _stock_history(
            as_of,
            Path(temp),
            auto_sync=auto_sync,
            sync_runner=sync_runner,
        )

    panel_sectors = []
    snapshot_dates = set()
    cached_memberships = 0
    for sector in sectors:
        code = sector["code"]
        members, snapshot_date, cache_hit = membership[code]
        if snapshot_date != "unavailable":
            snapshot_dates.add(snapshot_date)
        if cache_hit:
            cached_memberships += 1
        panel_sectors.append({
            **sector,
            "bars": index_bars.get(code, []),
            "members": [
                {**member, "bars": stock_bars.get(member["code"], [])}
                for member in members
            ],
        })

    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "as_of": as_of.isoformat(),
        "ma20_scope": MA20_SCOPE,
        "benchmark": {"code": BENCHMARK, "bars": index_bars[BENCHMARK]},
        "sectors": panel_sectors,
        "provenance": {
            "source": "hithink-finance CLI",
            "ma20_scope": MA20_SCOPE,
            "stock_bars": {"table": "v_daily_qfq", "adjust": "forward", "latest_date": as_of.isoformat(), "rows": stock_rows},
            "sector_index_history": {"source": "remote index.history", "index_count": len(index_codes) - 1, "failures": index_errors},
            "industry_catalog": {**industry_cache, "included_code_prefix": INDUSTRY_PREFIX, "ma20_scope": MA20_SCOPE},
            "concept_catalog": concept_cache,
            "concept_catalog_error": concept_error,
            "membership": {
                "source": "remote index.constituents with local TTL cache",
                "snapshot_dates": sorted(snapshot_dates),
                "ttl_days": MEMBERS_TTL_DAYS,
                "cache_hits": cached_memberships,
                "index_count": len(sectors),
                "failures": [code for code, value in membership.items() if value[1] == "unavailable"],
            },
            "benchmark": {"code": BENCHMARK, "name": "同花顺全A(沪深京)"},
        },
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return payload["provenance"]


def self_test() -> None:
    day = dt.date(2026, 10, 8)
    assert dt.datetime.fromtimestamp(_ms(day, True) / 1000, SH).date() == day
    assert _ms(day, True) > _ms(day)
    stale_msg = _format_qfq_date_mismatch("2026-11-13", dt.date(2026, 12, 25))
    assert "local qfq bars end at 2026-11-13; expected 2026-12-25 before scanning" in stale_msg
    assert QFQ_SYNC_CMD in stale_msg and "not `db sync`" in stale_msg
    unknown_msg = _format_qfq_date_mismatch("", dt.date(2026, 12, 25))
    assert "local qfq bars end at unknown;" in unknown_msg
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "cache.json"
        _write_cache(path, {"schema_version": 1, "fetched_at": "2026-10-08T09:00:00+08:00", "items": []})
        cached = _read_cache(path, 7, day, False)
        assert cached is not None and cached["cache_hit"]
        assert _read_cache(path, 7, day + dt.timedelta(days=8), False) is None
        assert _read_cache(path, 7, day, True) is None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--as-of",
        help="completed session date (today or latest completed trading session in Asia/Shanghai)",
    )
    parser.add_argument("--output", type=Path, help="output SectorPanel JSON")
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / "Library/Caches/INVESTRAG/quant-stock-selection/sector-universe")
    parser.add_argument("--refresh-universe", action="store_true", help="refresh catalog and constituent caches")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument(
        "--auto-sync",
        action="store_true",
        help="if local v_daily_qfq lags --as-of, run hithink-finance data sync once under the DuckDB lock and recheck",
    )
    args = parser.parse_args()
    if args.self_test:
        self_test()
        print("sector panel builder self-test passed")
        return 0
    if not args.as_of or not args.output or args.workers < 1 or args.workers > 8:
        parser.error("--as-of and --output are required; --workers must be 1..8")
    try:
        provenance = build(
            dt.date.fromisoformat(args.as_of),
            args.output,
            args.cache_dir,
            args.refresh_universe,
            args.workers,
            auto_sync=args.auto_sync,
        )
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"sector panel build failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"output": str(args.output), "as_of": args.as_of, "provenance": provenance}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
