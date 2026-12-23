#!/usr/bin/env python3
"""Contamination-proof intraday state chain & 3-day rolling green-light reader.

Persists public-only observation records per trading day as JSONL under
~/.local/share/modebot-intraday/YYYY-MM-DD.jsonl (overridable via
MODEBOT_INTRADAY_DIR, strictly outside any Git repository).

Guarantees:
  * fcntl.flock exclusive lock + atomic mkstemp/os.replace write (0700/0600)
  * Strict public allowlist: refuses/strips any private account or holdings fields
  * Delta hard gates: allows cross-lunch comparison (10:30 -> 11:30 -> 14:40) only
    when mode matches, source_chain.breadth matches, and sample drift <= 5%
  * Baseline backtracking: degraded records (usable_as_baseline=False) never poison
    the next healthy slot, which automatically backtracks to the latest usable baseline
  * Cross-day green-light evaluation reads the last 3 YYYY-MM-DD.jsonl files directly
    (never writes a duplicate rolling_close_3d.json)
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterator

from runtime_calendar import (
    ENV_RUNTIME_DIR,
    atomic_write_text,
    ensure_private_dir,
    resolve_runtime_dir,
)

DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
MAX_SAMPLE_DRIFT = 0.05

PRIVATE_FORBIDDEN_KEYS = frozenset({
    "account", "account_id", "positions", "holdings", "quantity", "cost",
    "market_value", "pnl", "profit", "liability", "broker", "cash",
    "position_id", "hold_rate", "hold_profit", "rzrqFundKey", "fund_key",
})

BREADTH_ALLOWLIST = (
    "raw_count", "valid_count", "null_count", "up", "down", "flat",
    "median_pct", "ge_plus_5", "le_minus_5", "down_ratio", "up_ratio",
    "turnover_yuan", "total", "returned", "truncated",
)
INDEX_ALLOWLIST = (
    "code", "name", "last", "prev", "open", "high", "low", "change_pct", "turnover_yuan",
)
POOL_ALLOWLIST = (
    "limit_up_count", "limit_down_count", "limit_break_count", "break_rate",
    "boards", "max_board",
)
FLAG_ALLOWLIST = (
    "red_breadth_hit", "red_break_hit", "any_red_light_hit",
    "promotion_2plus_status", "promotion_2plus_rate",
)
DELTA_BREADTH_FIELDS = (
    "up", "down", "flat", "median_pct", "ge_plus_5", "le_minus_5",
    "down_ratio", "up_ratio", "turnover_yuan", "valid_count",
)
DELTA_POOL_FIELDS = (
    "limit_up_count", "limit_down_count", "limit_break_count", "break_rate",
)


def _is_finite_num(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _find_forbidden_key(obj: Any, path: str = "") -> str | None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            key_str = str(key)
            if key_str in PRIVATE_FORBIDDEN_KEYS or key_str.lower() in PRIVATE_FORBIDDEN_KEYS:
                return f"{path}.{key_str}" if path else key_str
            nested = _find_forbidden_key(value, f"{path}.{key_str}" if path else key_str)
            if nested:
                return nested
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            nested = _find_forbidden_key(item, f"{path}[{idx}]")
            if nested:
                return nested
    return None


def _clean_sector_bucket(bucket: Any) -> dict[str, Any]:
    if not isinstance(bucket, dict):
        return {"top": [], "bottom": [], "count": 0}

    def _clean_rows(rows: Any) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not isinstance(rows, list):
            return out
        for row in rows[:10]:
            if not isinstance(row, dict):
                continue
            item: dict[str, Any] = {}
            if isinstance(row.get("code"), str):
                item["code"] = row["code"]
            if isinstance(row.get("name"), str):
                item["name"] = row["name"]
            if _is_finite_num(row.get("change_pct")):
                item["change_pct"] = float(row["change_pct"])
            if _is_finite_num(row.get("turnover_yuan")):
                item["turnover_yuan"] = float(row["turnover_yuan"])
            if item:
                out.append(item)
        return out

    count = bucket.get("count")
    return {
        "top": _clean_rows(bucket.get("top")),
        "bottom": _clean_rows(bucket.get("bottom")),
        "count": count if isinstance(count, int) and not isinstance(count, bool) else 0,
    }


def _clean_sectors(sectors: Any) -> dict[str, Any] | None:
    if not isinstance(sectors, dict):
        return None
    out: dict[str, Any] = {
        "industry": _clean_sector_bucket(sectors.get("industry")),
        "concept": _clean_sector_bucket(sectors.get("concept")),
    }
    if _is_finite_num(sectors.get("mainline_breadth_ratio")):
        out["mainline_breadth_ratio"] = float(sectors["mainline_breadth_ratio"])
    if isinstance(sectors.get("mainline_name"), str) and sectors["mainline_name"]:
        out["mainline_name"] = sectors["mainline_name"]
    rot = sectors.get("rotation")
    if isinstance(rot, dict):
        out["rotation"] = {
            k: rot.get(k)
            for k in ("snapshot_id", "collection_state", "strengthening", "weakening")
            if k in rot
        }
    return out


def sanitize_observation(raw: dict[str, Any], *, reject_private: bool = True) -> dict[str, Any]:
    """Filter raw public market observation through a strict allowlist."""
    if not isinstance(raw, dict):
        raise ValueError("observation must be a JSON object")

    if reject_private:
        bad_key = _find_forbidden_key(raw)
        if bad_key is not None:
            raise ValueError(f"private field forbidden in public state chain: {bad_key}")

    trade_date = raw.get("trade_date")
    if not isinstance(trade_date, str):
        raise ValueError("trade_date (YYYY-MM-DD) is required")
    dt.date.fromisoformat(trade_date)

    mode = raw.get("mode")
    if not isinstance(mode, str) or not mode.strip():
        raise ValueError("mode is required")
    slot = raw.get("slot")
    if not isinstance(slot, str) or not slot.strip():
        raise ValueError("slot is required")

    source_chain_raw = raw.get("source_chain")
    if not isinstance(source_chain_raw, dict):
        raise ValueError("source_chain must be an object")
    source_chain = {
        k: str(source_chain_raw[k])
        for k in ("breadth", "indices", "pools", "sectors")
        if k in source_chain_raw and isinstance(source_chain_raw[k], str)
    }

    breadth_raw = raw.get("breadth")
    breadth: dict[str, Any] | None = None
    if isinstance(breadth_raw, dict):
        breadth = {}
        for key in BREADTH_ALLOWLIST:
            if key not in breadth_raw:
                continue
            val = breadth_raw[key]
            if val is None or isinstance(val, bool) or _is_finite_num(val):
                breadth[key] = val

    indices: list[dict[str, Any]] = []
    if isinstance(raw.get("indices"), list):
        for row in raw["indices"]:
            if not isinstance(row, dict) or not isinstance(row.get("code"), str):
                continue
            cleaned_idx: dict[str, Any] = {"code": row["code"]}
            if isinstance(row.get("name"), str):
                cleaned_idx["name"] = row["name"]
            for key in INDEX_ALLOWLIST[2:]:
                val = row.get(key)
                if val is None or _is_finite_num(val):
                    cleaned_idx[key] = val
            indices.append(cleaned_idx)

    pools_raw = raw.get("pools")
    pools: dict[str, Any] | None = None
    if isinstance(pools_raw, dict):
        pools = {}
        for key in POOL_ALLOWLIST:
            if key not in pools_raw:
                continue
            val = pools_raw[key]
            if key == "boards" and isinstance(val, dict):
                pools["boards"] = {
                    str(bk): int(bv)
                    for bk, bv in val.items()
                    if isinstance(bv, int) and not isinstance(bv, bool)
                }
            elif val is None or _is_finite_num(val):
                pools[key] = val

    flags_raw = raw.get("flags")
    flags: dict[str, Any] = {}
    if isinstance(flags_raw, dict):
        for key in FLAG_ALLOWLIST:
            if key in flags_raw:
                flags[key] = flags_raw[key]

    gaps = [str(g) for g in raw.get("gaps", [])] if isinstance(raw.get("gaps"), list) else []
    usable = bool(raw.get("usable_as_baseline", False))
    degraded = bool(raw.get("degraded", not usable))

    return {
        "schema_version": 1,
        "trade_date": trade_date,
        "captured_at": str(raw.get("captured_at") or ""),
        "mode": mode.strip(),
        "slot": slot.strip(),
        "source_chain": source_chain,
        "scope": str(raw.get("scope") or ""),
        "degraded": degraded,
        "usable_as_baseline": usable,
        "breadth": breadth,
        "indices": indices,
        "pools": pools,
        "sectors": _clean_sectors(raw.get("sectors")),
        "flags": flags,
        "gaps": gaps,
    }


@contextlib.contextmanager
def _state_lock(runtime_dir: Path) -> Iterator[None]:
    ensure_private_dir(runtime_dir)
    lock_path = runtime_dir / ".state.lock"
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


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        item = json.loads(stripped)
        if isinstance(item, dict):
            records.append(item)
    return records


def compute_delta(
    previous_records: list[dict[str, Any]],
    current: dict[str, Any],
) -> dict[str, Any]:
    """Compute cross-slot delta with strict mode, source, and <=5% sample drift gates."""
    if not current.get("usable_as_baseline"):
        return {
            "delta": None,
            "reason": "current_not_usable_as_baseline",
            "baseline_slot": None,
            "baseline_captured_at": None,
        }

    usable_history = [r for r in previous_records if r.get("usable_as_baseline") is True]
    if not usable_history:
        return {
            "delta": None,
            "reason": "no_usable_baseline",
            "baseline_slot": None,
            "baseline_captured_at": None,
        }

    baseline = usable_history[-1]
    base_info = {
        "baseline_slot": baseline.get("slot"),
        "baseline_captured_at": baseline.get("captured_at"),
    }

    if baseline.get("mode") != current.get("mode"):
        return {"delta": None, "reason": "mode_changed", **base_info}

    prev_src = (baseline.get("source_chain") or {}).get("breadth")
    curr_src = (current.get("source_chain") or {}).get("breadth")
    if not prev_src or not curr_src or prev_src != curr_src:
        return {"delta": None, "reason": "breadth_source_changed", **base_info}

    prev_breadth = baseline.get("breadth") or {}
    curr_breadth = current.get("breadth") or {}
    valid_prev = prev_breadth.get("valid_count")
    valid_curr = curr_breadth.get("valid_count")
    if not _is_finite_num(valid_prev) or not _is_finite_num(valid_curr):
        return {"delta": None, "reason": "sample_drift_exceeded", **base_info}

    drift = abs(float(valid_curr) - float(valid_prev)) / max(float(valid_prev), 1.0)
    if drift > MAX_SAMPLE_DRIFT:
        return {
            "delta": None,
            "reason": "sample_drift_exceeded",
            "sample_drift_ratio": round(drift, 6),
            **base_info,
        }

    breadth_delta: dict[str, float | int] = {}
    for field in DELTA_BREADTH_FIELDS:
        pv = prev_breadth.get(field)
        cv = curr_breadth.get(field)
        if _is_finite_num(pv) and _is_finite_num(cv):
            diff = cv - pv
            breadth_delta[field] = int(diff) if isinstance(pv, int) and isinstance(cv, int) else round(diff, 6)

    pools_delta: dict[str, float | int] = {}
    prev_pools = baseline.get("pools") or {}
    curr_pools = current.get("pools") or {}
    for field in DELTA_POOL_FIELDS:
        pv = prev_pools.get(field)
        cv = curr_pools.get(field)
        if _is_finite_num(pv) and _is_finite_num(cv):
            diff = cv - pv
            pools_delta[field] = int(diff) if isinstance(pv, int) and isinstance(cv, int) else round(diff, 6)

    prev_idx = {r["code"]: r for r in baseline.get("indices", []) if isinstance(r, dict) and r.get("code")}
    idx_delta: dict[str, float] = {}
    for row in current.get("indices", []):
        code = row.get("code")
        if code in prev_idx:
            pv = prev_idx[code].get("change_pct")
            cv = row.get("change_pct")
            if _is_finite_num(pv) and _is_finite_num(cv):
                idx_delta[code] = round(float(cv) - float(pv), 4)

    return {
        "delta": {
            "breadth": breadth_delta,
            "pools": pools_delta,
            "indices_change_pct_pp": idx_delta,
            "sample_drift_ratio": round(drift, 6),
        },
        "reason": None,
        **base_info,
    }


def _select_day_close_record(records: list[dict[str, Any]]) -> dict[str, Any] | None:
    usable = [r for r in records if r.get("usable_as_baseline") is True]
    if not usable:
        return None
    close_records = [r for r in usable if r.get("mode") == "close" or str(r.get("slot", "")) >= "14:40"]
    return close_records[-1] if close_records else usable[-1]


def evaluate_rolling_green_light(
    runtime_dir: Path,
    *,
    as_of_date: str | None = None,
    window_days: int = 3,
) -> dict[str, Any]:
    """Evaluate cross-day green-light condition directly from recent YYYY-MM-DD.jsonl files.

    Never creates or reads a duplicate rolling_close_3d.json file.
    """
    candidates: list[tuple[str, Path]] = []
    if runtime_dir.is_dir():
        for entry in sorted(runtime_dir.iterdir()):
            if not entry.is_file():
                continue
            match = DATE_FILE_RE.match(entry.name)
            if not match:
                continue
            day = match.group(1)
            if as_of_date is not None and day > as_of_date:
                continue
            candidates.append((day, entry))

    valid_days: list[dict[str, Any]] = []
    for day, path in reversed(candidates):
        try:
            records = _read_jsonl(path)
        except (OSError, json.JSONDecodeError):
            continue
        selected = _select_day_close_record(records)
        if selected is None:
            continue
        valid_days.append({"trade_date": day, "record": selected})
        if len(valid_days) >= window_days:
            break

    valid_days.reverse()
    dates = [d["trade_date"] for d in valid_days]

    if len(valid_days) < window_days:
        return {
            "green_light_status": "unverified",
            "reason": f"insufficient_trading_days: found {len(valid_days)}/{window_days}",
            "days_found": len(valid_days),
            "required_days": window_days,
            "window_dates": dates,
        }

    # Check mainline 3-day breadth & objective no-red-light condition.
    evidence: list[dict[str, Any]] = []
    missing_mainline: list[str] = []
    all_no_red = True
    all_mainline_strong = True

    for item in valid_days:
        day = item["trade_date"]
        rec = item["record"]
        flags = rec.get("flags") or {}
        breadth = rec.get("breadth") or {}
        sectors = rec.get("sectors") or {}
        mainline_ratio = sectors.get("mainline_breadth_ratio")
        any_red = bool(flags.get("red_breadth_hit") or flags.get("red_break_hit"))
        if any_red:
            all_no_red = False
        if not _is_finite_num(mainline_ratio):
            missing_mainline.append(day)
        elif float(mainline_ratio) < 0.55:
            all_mainline_strong = False
        evidence.append({
            "trade_date": day,
            "slot": rec.get("slot"),
            "mode": rec.get("mode"),
            "median_pct": breadth.get("median_pct"),
            "down_ratio": breadth.get("down_ratio"),
            "any_red_light_hit": any_red,
            "mainline_name": sectors.get("mainline_name"),
            "mainline_breadth_ratio": mainline_ratio,
        })

    if missing_mainline:
        return {
            "green_light_status": "unverified",
            "reason": f"missing_mainline_3d_breadth: {','.join(missing_mainline)}",
            "days_found": len(valid_days),
            "required_days": window_days,
            "window_dates": dates,
            "evidence": evidence,
        }

    status = "hit" if (all_no_red and all_mainline_strong) else "not_hit"
    return {
        "green_light_status": status,
        "reason": None if status == "hit" else "conditions_not_met",
        "days_found": len(valid_days),
        "required_days": window_days,
        "window_dates": dates,
        "evidence": evidence,
    }


def append_observation(
    raw: dict[str, Any],
    *,
    runtime_dir: str | Path | None = None,
    reject_private: bool = True,
) -> dict[str, Any]:
    """Sanitize, lock, compute delta, atomically append to YYYY-MM-DD.jsonl, and evaluate 3d green light."""
    directory = resolve_runtime_dir(runtime_dir)
    clean = sanitize_observation(raw, reject_private=reject_private)
    day_path = directory / f"{clean['trade_date']}.jsonl"

    with _state_lock(directory):
        existing = _read_jsonl(day_path)
        delta_result = compute_delta(existing, clean)
        updated_records = [*existing, clean]
        content = "\n".join(
            json.dumps(rec, ensure_ascii=False, separators=(",", ":")) for rec in updated_records
        ) + "\n"
        atomic_write_text(day_path, content)
        rolling = evaluate_rolling_green_light(directory, as_of_date=clean["trade_date"])

    return {
        "trade_date": clean["trade_date"],
        "slot": clean["slot"],
        "mode": clean["mode"],
        "usable_as_baseline": clean["usable_as_baseline"],
        "records_today": len(updated_records),
        "state_file": str(day_path),
        "delta": delta_result["delta"],
        "delta_reason": delta_result["reason"],
        "baseline_slot": delta_result["baseline_slot"],
        "baseline_captured_at": delta_result["baseline_captured_at"],
        "rolling_3d": rolling,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Contamination-proof intraday state chain")
    sub = parser.add_subparsers(dest="command", required=True)

    p_append = sub.add_parser("append", help="Append public market JSON from stdin or --input")
    p_append.add_argument("--input", default=None, help="Path to public snapshot JSON (default stdin)")
    p_append.add_argument("--runtime-dir", default=None)

    p_green = sub.add_parser("green-light", help="Evaluate 3-day rolling green light from recent jsonl files")
    p_green.add_argument("--as-of", default=None, help="Upper bound YYYY-MM-DD")
    p_green.add_argument("--runtime-dir", default=None)

    args = parser.parse_args(argv)
    try:
        if args.command == "append":
            raw = (
                json.loads(Path(args.input).read_text(encoding="utf-8"))
                if args.input
                else json.load(sys.stdin)
            )
            result = append_observation(raw, runtime_dir=args.runtime_dir)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        directory = resolve_runtime_dir(args.runtime_dir)
        result = evaluate_rolling_green_light(directory, as_of_date=args.as_of)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
