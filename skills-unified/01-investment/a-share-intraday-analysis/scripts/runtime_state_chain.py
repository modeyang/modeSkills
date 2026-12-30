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
from runtime_feishu_deliver import scan_privacy

DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
_SLOT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})")
MAX_SAMPLE_DRIFT = 0.05

PRIVATE_FORBIDDEN_KEYS = frozenset({
    "account", "account_id", "positions", "holdings", "quantity", "cost",
    "market_value", "pnl", "profit", "liability", "broker", "cash",
    "position_id", "hold_rate", "hold_profit", "rzrqFundKey", "fund_key",
    "t1_cost", "t1_cost_est_pnl", "t1_cost_est_pnl_pct",
    "available_cash", "total_asset", "total_assets",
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
    "caliber",
    "limit_up_count", "limit_down_count", "limit_break_count", "break_rate",
    "boards", "max_board",
    "promotion_1to2_rate", "promotion_1to2_status",
    "promotion_2plus_rate", "promotion_2plus_status",
    "yesterday_limit_up_median_pct", "yesterday_limit_up_matched_count", "yesterday_limit_up_prev_total",
)
FLAG_ALLOWLIST = (
    "red_breadth_hit", "red_relay_hit", "red_break_hit", "break_rate_gt_35",
    "any_red_light_hit", "market_light",
    "promotion_2plus_provisional",
    "promotion_2plus_status", "promotion_2plus_rate",
    "promotion_1to2_status", "promotion_1to2_rate",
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
    if isinstance(sectors.get("mainline_breadth_status"), str) and sectors["mainline_breadth_status"]:
        out["mainline_breadth_status"] = sectors["mainline_breadth_status"]
    if isinstance(sectors.get("mainline_name"), str) and sectors["mainline_name"]:
        out["mainline_name"] = sectors["mainline_name"]
    if isinstance(sectors.get("mainline_code"), str) and sectors["mainline_code"]:
        out["mainline_code"] = sectors["mainline_code"]
    rot = sectors.get("rotation")
    if isinstance(rot, dict):
        out["rotation"] = {
            k: rot.get(k)
            for k in ("snapshot_id", "collection_state", "date_alignment", "strengthening", "weakening")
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
        privacy_hits = scan_privacy(raw)
        if privacy_hits:
            raise ValueError(f"private content forbidden in public state chain: {','.join(privacy_hits[:4])}")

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
            elif key in ("caliber", "promotion_1to2_status", "promotion_2plus_status") and isinstance(val, str):
                pools[key] = val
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

    out_rec: dict[str, Any] = {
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
    raw_tags = raw.get("market_tags")
    if isinstance(raw_tags, dict):
        clean_tags: dict[str, Any] = {}
        for k in ("extreme_panic_tag", "microcap_stampede_risk"):
            if k in raw_tags and (raw_tags[k] is None or isinstance(raw_tags[k], bool)):
                clean_tags[k] = raw_tags[k]
        if isinstance(raw_tags.get("personal_style_fit"), str):
            clean_tags["personal_style_fit"] = raw_tags["personal_style_fit"]
        if clean_tags:
            out_rec["market_tags"] = clean_tags
    raw_rcs = raw.get("regime_context_summary")
    if isinstance(raw_rcs, dict):
        clean_rcs: dict[str, Any] = {}
        for k in (
            "regime_context_status",
            "style_as_of",
            "volume_baseline_session",
            "extreme_panic_threshold_basis",
            "personal_style_fit",
            "size_axis",
            "growth_dividend_axis",
            "microcap_risk",
        ):
            if k in raw_rcs and (raw_rcs[k] is None or isinstance(raw_rcs[k], str)):
                clean_rcs[k] = raw_rcs[k]
        raw_spreads = raw_rcs.get("intraday_index_spreads_pct")
        if isinstance(raw_spreads, dict):
            clean_rcs["intraday_index_spreads_pct"] = {
                k: (float(raw_spreads[k]) if _is_finite_num(raw_spreads.get(k)) else None)
                for k in ("gem_minus_hs300", "star50_minus_hs300", "bj50_minus_hs300")
            }
        if clean_rcs:
            out_rec["regime_context_summary"] = clean_rcs
    return out_rec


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


def _slot_to_minutes(slot: Any) -> int | None:
    if not isinstance(slot, str):
        return None
    s = slot.strip().lower()
    if s == "close":
        return 15 * 60
    m = _SLOT_TIME_RE.match(s)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return hour * 60 + minute
    return None


def _is_close_or_late_record(rec: dict[str, Any]) -> bool:
    if str(rec.get("mode") or "").strip().lower() == "close":
        return True
    mins = _slot_to_minutes(rec.get("slot"))
    return mins is not None and mins >= 14 * 60 + 40


def _is_effective_red_light(flags: dict[str, Any] | None) -> bool:
    if not isinstance(flags, dict):
        return False
    return bool(
        flags.get("red_breadth_hit")
        or flags.get("red_relay_hit")
        or (
            flags.get("any_red_light_hit")
            and not (
                flags.get("red_break_hit")
                and not flags.get("red_breadth_hit")
                and not flags.get("red_relay_hit")
            )
        )
    )


def _select_day_close_record(records: list[dict[str, Any]]) -> dict[str, Any] | None:
    usable = [r for r in records if r.get("usable_as_baseline") is True]
    if not usable:
        return None
    close_records = [r for r in usable if _is_close_or_late_record(r)]
    return close_records[-1] if close_records else None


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

    # Unified SOUL.md green-light rule:
    #   1) No red lights across the 3-day window
    #   2) Consecutive 2 trading days median_pct > +0.5%
    #   3) Volume expansion (latest day turnover_yuan > both prior 2 days)
    #   4) Mainline industry single-day breadth > 60% for all 3 consecutive days
    # Any missing or `unverified` input -> return `unverified` (never fabricate green light).
    evidence: list[dict[str, Any]] = []
    missing_mainline: list[str] = []
    missing_breadth_or_volume: list[str] = []
    all_no_red = True
    all_mainline_strong = True

    for item in valid_days:
        day = item["trade_date"]
        rec = item["record"]
        flags = rec.get("flags") or {}
        breadth = rec.get("breadth") or {}
        sectors = rec.get("sectors") or {}
        mainline_ratio = sectors.get("mainline_breadth_ratio")
        mainline_status = sectors.get("mainline_breadth_status")
        median_pct = breadth.get("median_pct")
        turnover_yuan = breadth.get("turnover_yuan")

        any_red = _is_effective_red_light(flags)
        if any_red:
            all_no_red = False
        if mainline_status == "unverified" or not _is_finite_num(mainline_ratio):
            missing_mainline.append(day)
        elif float(mainline_ratio) <= 0.60:
            all_mainline_strong = False
        if not _is_finite_num(median_pct) or not _is_finite_num(turnover_yuan):
            missing_breadth_or_volume.append(day)

        evidence.append({
            "trade_date": day,
            "slot": rec.get("slot"),
            "mode": rec.get("mode"),
            "median_pct": median_pct,
            "down_ratio": breadth.get("down_ratio"),
            "turnover_yuan": turnover_yuan,
            "any_red_light_hit": any_red,
            "mainline_name": sectors.get("mainline_name"),
            "mainline_breadth_status": mainline_status or ("verified" if _is_finite_num(mainline_ratio) else "unverified"),
            "mainline_breadth_ratio": mainline_ratio,
        })

    if missing_mainline:
        return {
            "green_light_status": "unverified",
            "reason": f"missing_or_unverified_mainline_3d_breadth: {','.join(missing_mainline)}",
            "days_found": len(valid_days),
            "required_days": window_days,
            "window_dates": dates,
            "evidence": evidence,
        }

    if missing_breadth_or_volume:
        return {
            "green_light_status": "unverified",
            "reason": f"missing_median_or_turnover: {','.join(missing_breadth_or_volume)}",
            "days_found": len(valid_days),
            "required_days": window_days,
            "window_dates": dates,
            "evidence": evidence,
        }

    recent2_medians_ok = all(float(ev["median_pct"]) > 0.5 for ev in evidence[-2:])
    turnovers = [float(ev["turnover_yuan"]) for ev in evidence]
    if len(turnovers) >= 3:
        volume_expanded = (turnovers[-1] > turnovers[-2]) and (turnovers[-1] > turnovers[-3])
    elif len(turnovers) == 2:
        volume_expanded = turnovers[-1] > turnovers[-2]
    else:
        volume_expanded = False
    mainline_names = [ev.get("mainline_name") for ev in evidence]
    non_empty_mainlines = [n for n in mainline_names if isinstance(n, str) and n]
    same_mainline_continuity = len(set(non_empty_mainlines)) == 1 if len(non_empty_mainlines) == len(evidence) else False

    status = "hit" if (all_no_red and recent2_medians_ok and volume_expanded and all_mainline_strong) else "not_hit"
    failed_conditions: list[str] = []
    if not all_no_red:
        failed_conditions.append("red_light_present_in_window")
    if not recent2_medians_ok:
        failed_conditions.append("consecutive_2d_median_not_gt_0.5pct")
    if not volume_expanded:
        failed_conditions.append("volume_not_expanded")
    if not all_mainline_strong:
        failed_conditions.append("mainline_3d_breadth_not_gt_60pct")

    return {
        "green_light_status": status,
        "reason": None if status == "hit" else ",".join(failed_conditions),
        "days_found": len(valid_days),
        "required_days": window_days,
        "window_dates": dates,
        "checks": {
            "all_no_red": all_no_red,
            "consecutive_2d_median_gt_0_5pct": recent2_medians_ok,
            "volume_expanded": volume_expanded,
            "mainline_3d_breadth_gt_60pct": all_mainline_strong,
            "mainline_names": mainline_names,
            "same_mainline_continuity": same_mainline_continuity,
        },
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

    any_red_today = _is_effective_red_light(clean.get("flags"))
    market_light = (
        "red"
        if any_red_today
        else ("green" if rolling.get("green_light_status") == "hit" else "yellow")
    )
    try:
        try:
            from runtime_timeline_feed import mirror_state_chain_observation
        except ImportError:
            script_dir = str(Path(__file__).resolve().parent)
            if script_dir not in sys.path:
                sys.path.insert(0, script_dir)
            from runtime_timeline_feed import mirror_state_chain_observation

        timeline_light = (
            "yellow_intraday_repair"
            if (
                not any_red_today
                and rolling.get("green_light_status") != "hit"
                and (clean.get("flags") or {}).get("market_light") == "yellow_intraday_repair"
            )
            else market_light
        )
        mirror_state_chain_observation(
            clean,
            market_light=timeline_light,
            artifact_url=raw.get("artifact_url") if isinstance(raw, dict) else None,
            runtime_dir=directory,
        )
    except Exception:
        pass
    return {
        "trade_date": clean["trade_date"],
        "slot": clean["slot"],
        "mode": clean["mode"],
        "usable_as_baseline": clean["usable_as_baseline"],
        "market_light": market_light,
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
