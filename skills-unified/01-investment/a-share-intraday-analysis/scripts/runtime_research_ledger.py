#!/usr/bin/env python3
"""Deterministic closed-loop ledger for external investment research verification.

Pure stdlib + read-only local DuckDB (`v_daily_hfq` via serial file lock).
Strictly physically isolated from private portfolio/account/cost/holdings data and
NEVER invokes external ingestion/feedback pipelines.

Subcommands:
  * write-card        Emit structured research card Markdown with YAML frontmatter
                      under `<output-root>/01_sources/research/{companies,themes}/`.
                      Hard gate: refuses promoting/writing `03_memory/signals/` when
                      `review_tier == "T2"` and `egm_blind_review_passed != true`.
  * record-source     Append validated source verification row to `source_ledger.jsonl`.
  * author-scorecard  Aggregate author history & error red flags (`N < 10` suppresses win rate).
  * record-thesis     Append external thesis to isolated `theses.jsonl` (`accepted` vs `rejected`)
                      with strict anti-lookahead entry_basis enforcement (no static qfq prices).
  * evaluate-theses   Evaluate T+1/T+5/T+20 returns in a single `v_daily_hfq` back-adjusted query
                      (with suspension shifting, `T+0_intraday` for `next_open`, All-A median excess,
                      honest index benchmark missing reasons, and survivorship bias note).
"""
from __future__ import annotations

import argparse
import bisect
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path
from typing import Any, Callable, Iterator
from zoneinfo import ZoneInfo

from runtime_calendar import (
    atomic_write_text,
    ensure_private_dir,
    load_cached_calendar,
    resolve_runtime_dir,
)
from runtime_duckdb_lock import query_hithink_duckdb_json
from runtime_feishu_deliver import scan_privacy

SHANGHAI = ZoneInfo("Asia/Shanghai")
SOURCE_LEDGER_FILE = "source_ledger.jsonl"
THESES_LEDGER_FILE = "theses.jsonl"

ERROR_TAGS: tuple[str, ...] = (
    "WRONG_TICKER",
    "TECH_FACT_ERROR",
    "OLD_NEWS_REPACK",
    "LOSS_UNREPORTED",
    "UNVERIFIED_RUMOR",
)
ERROR_TAG_SET = frozenset(ERROR_TAGS)

VERDICTS: tuple[str, ...] = ("accepted", "partial", "falsified", "noise")
VERDICT_SET = frozenset(VERDICTS)

REVIEW_TIERS: tuple[str, ...] = ("T1", "T2")
REVIEW_TIER_SET = frozenset(REVIEW_TIERS)

THESIS_BUCKETS: tuple[str, ...] = ("accepted", "rejected")
THESIS_BUCKET_SET = frozenset(THESIS_BUCKETS)

ENTRY_BASES: tuple[str, ...] = ("same_day_open", "same_day_close", "next_open")
ENTRY_BASIS_SET = frozenset(ENTRY_BASES)

HORIZONS: tuple[int, ...] = (1, 5, 20)
MIN_SCORECARD_SAMPLE = 10
SURVIVORSHIP_NOTE = (
    "本地全历史 v_daily_hfq 仅包含现存可同步标的、不含历史退市股，"
    "回测统计存在幸存者偏差，仅供内部研究核验，不构成投资建议。"
)
OPEN_TIME = dt.time(9, 30)
CLOSE_TIME = dt.time(15, 0)
_SLUG_SAFE_RE = re.compile(r"[^a-zA-Z0-9\u4e00-\u9fff._-]+")
_THSCODE_RE = re.compile(r"^\d{6}\.(SH|SZ|BJ)$")
PROMOTABLE_VERDICTS = frozenset({"accepted", "partial"})


class GateRejectionError(PermissionError):
    """Raised when a deterministic governance gate (e.g., T2 EGM blind-review gate) blocks an action."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def _normalize_handle(handle: str) -> str:
    cleaned = str(handle or "").strip()
    if cleaned.startswith("@"):
        cleaned = cleaned[1:]
    return cleaned.lower()


def _parse_shanghai_dt(raw: Any) -> dt.datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("published_at must be a non-empty ISO-8601 datetime string")
    text = raw.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = dt.datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"invalid published_at ISO datetime: {raw!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI)
    else:
        parsed = parsed.astimezone(SHANGHAI)
    return parsed


def _assert_no_privacy_leak(payload: Any, *, context: str) -> None:
    hits = scan_privacy(payload)
    if hits:
        raise ValueError(f"private portfolio/account fields forbidden in {context}: {','.join(hits[:4])}")


@contextlib.contextmanager
def _ledger_lock(runtime_dir: Path) -> Iterator[None]:
    ensure_private_dir(runtime_dir)
    lock_path = runtime_dir / ".research_ledger.lock"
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
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            out.append(obj)
    return out


def _append_jsonl_atomic(directory: Path, filename: str, record: dict[str, Any]) -> tuple[Path, int]:
    path = directory / filename
    with _ledger_lock(directory):
        existing = [
            ln
            for ln in (path.read_text(encoding="utf-8").splitlines() if path.is_file() else [])
            if ln.strip()
        ]
        existing.append(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        atomic_write_text(path, "\n".join(existing) + "\n")
    return path, len(existing)


def _validate_error_tags(raw_tags: Any) -> list[str]:
    if raw_tags is None:
        return []
    if not isinstance(raw_tags, list):
        raise ValueError("error_tags must be a list of allowed error tag strings")
    cleaned: list[str] = []
    for tag in raw_tags:
        if not isinstance(tag, str) or tag not in ERROR_TAG_SET:
            raise ValueError(f"invalid error_tag {tag!r}; allowed={list(ERROR_TAGS)}")
        if tag not in cleaned:
            cleaned.append(tag)
    return cleaned


def _validate_verdict(raw_verdict: Any) -> str:
    if not isinstance(raw_verdict, str) or raw_verdict not in VERDICT_SET:
        raise ValueError(f"invalid verdict {raw_verdict!r}; allowed={list(VERDICTS)}")
    return raw_verdict


def _is_trading_day_local(
    day: dt.date,
    *,
    runtime_dir: Path | None = None,
    trading_dates: set[str] | None = None,
) -> tuple[bool, bool]:
    """Return (is_trading_day, calendar_verified).

    Uses cached calendar ONLY when day falls within [min(cached), max(cached)].
    Weekends are always confirmed non-trading days.
    """
    day_iso = day.isoformat()
    if trading_dates is not None:
        return (day_iso in trading_dates), True
    if runtime_dir is not None:
        cached_dates, _ = load_cached_calendar(day.year, runtime_dir=runtime_dir)
        if cached_dates:
            if min(cached_dates) <= day_iso <= max(cached_dates):
                return (day_iso in cached_dates), True
    if day.weekday() >= 5:
        return False, True
    return True, False


def resolve_anti_lookahead_entry_basis(
    published_at: str,
    requested_entry_basis: str | None = None,
    *,
    runtime_dir: Path | None = None,
    trading_dates: set[str] | None = None,
) -> tuple[str, dt.datetime, str]:
    """Enforce zero-lookahead entry_basis rule for external theses.

    Rules (Asia/Shanghai):
      * Non-trading day OR time >= 15:00 -> MUST be `next_open` (fail-closed if caller requests same_day_*).
      * Trading day pre-market (< 09:30) -> defaults to `same_day_open` (allows any valid basis).
      * Trading day intraday (09:30 <= t < 15:00) -> defaults to `same_day_close`
        (allows `same_day_close` or `next_open`; refuses `same_day_open` as lookahead).
    """
    pub_dt = _parse_shanghai_dt(published_at)
    pub_day = pub_dt.date()
    pub_time = pub_dt.timetz().replace(tzinfo=None)
    is_trading, cal_verified = _is_trading_day_local(
        pub_day, runtime_dir=runtime_dir, trading_dates=trading_dates
    )

    if requested_entry_basis is not None and requested_entry_basis not in ENTRY_BASIS_SET:
        raise ValueError(f"invalid entry_basis {requested_entry_basis!r}; allowed={list(ENTRY_BASES)}")

    if not is_trading:
        if requested_entry_basis in ("same_day_open", "same_day_close"):
            raise ValueError(
                f"lookahead_violation: published_at={pub_dt.isoformat()} is on non-trading day "
                f"{pub_day.isoformat()}; entry_basis={requested_entry_basis!r} is forbidden, must use 'next_open'"
            )
        return "next_open", pub_dt, "non_trading_day_forced_next_open"

    if pub_time >= CLOSE_TIME:
        if requested_entry_basis in ("same_day_open", "same_day_close"):
            raise ValueError(
                f"lookahead_violation: published_at={pub_dt.isoformat()} is post-close (>=15:00 CST); "
                f"entry_basis={requested_entry_basis!r} is forbidden, must use 'next_open'"
            )
        return "next_open", pub_dt, "post_close_forced_next_open"

    suffix = "" if cal_verified else "_calendar_unverified"
    if pub_time < OPEN_TIME:
        return (requested_entry_basis or "same_day_open"), pub_dt, f"pre_market_same_day_open_default{suffix}"

    if requested_entry_basis == "same_day_open":
        raise ValueError(
            f"lookahead_violation: published_at={pub_dt.isoformat()} is intraday (>=09:30 CST); "
            "entry_basis='same_day_open' is forbidden"
        )
    return (requested_entry_basis or "same_day_close"), pub_dt, f"intraday_same_day_close_default{suffix}"


# ------------------------------------------------------------------ 1. write-card

def _yaml_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(str(value), ensure_ascii=False)


def _render_yaml_frontmatter(meta: dict[str, Any]) -> str:
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, list):
            if not value:
                lines.append(f"{key}: []")
            else:
                lines.append(f"{key}:")
                for item in value:
                    lines.append(f"  - {_yaml_scalar(item)}")
        else:
            lines.append(f"{key}: {_yaml_scalar(value)}")
    lines.append("---")
    return "\n".join(lines)


def _is_signals_path(path: Path) -> bool:
    parts = [p.lower() for p in path.parts]
    for idx in range(len(parts) - 1):
        if parts[idx] == "03_memory" and parts[idx + 1] == "signals":
            return True
    return False


def _atomic_write_public_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        tmp_path.write_text(content, encoding="utf-8")
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def write_research_card(
    raw: dict[str, Any],
    *,
    output_root: str | Path,
    promote_signal: bool = False,
    signal_path: str | Path | None = None,
    runtime_dir: str | Path | None = None,
    trading_dates: set[str] | None = None,
) -> dict[str, Any]:
    """Generate a structured Markdown research card with strict T2 EGM blind-review gate."""
    if not isinstance(raw, dict):
        raise ValueError("card payload must be a JSON object")
    _assert_no_privacy_leak(raw, context="research card")

    review_tier = str(raw.get("review_tier") or "").strip().upper()
    if review_tier not in REVIEW_TIER_SET:
        raise ValueError(f"review_tier must be one of {list(REVIEW_TIERS)}, got {raw.get('review_tier')!r}")

    egm_passed = raw.get("egm_blind_review_passed")
    if not isinstance(egm_passed, bool):
        raise ValueError("egm_blind_review_passed must be a boolean")

    author_handle = str(raw.get("author_handle") or "").strip()
    source_url = str(raw.get("source_url") or "").strip()
    falsification_rule = str(raw.get("falsification_rule") or "").strip()
    if not author_handle:
        raise ValueError("author_handle is required")
    if not source_url:
        raise ValueError("source_url is required")
    if not falsification_rule:
        raise ValueError("falsification_rule is required")

    resolved_rt = resolve_runtime_dir(runtime_dir) if runtime_dir is not None else None
    entry_basis, pub_dt, _ = resolve_anti_lookahead_entry_basis(
        str(raw.get("published_at") or ""),
        raw.get("entry_basis"),
        runtime_dir=resolved_rt,
        trading_dates=trading_dates,
    )
    tickers_raw = raw.get("tickers")
    if not isinstance(tickers_raw, list) or not all(isinstance(t, str) and t.strip() for t in tickers_raw):
        raise ValueError("tickers must be a list of non-empty ticker strings")
    tickers = [t.strip() for t in tickers_raw]

    error_tags = _validate_error_tags(raw.get("error_tags"))
    verdict = _validate_verdict(raw.get("verdict"))

    category = str(raw.get("category") or ("companies" if len(tickers) == 1 else "themes")).strip().lower()
    if category not in ("companies", "themes"):
        raise ValueError(f"category must be 'companies' or 'themes', got {category!r}")

    root_path = Path(output_root).expanduser().resolve()
    explicit_signal_target = Path(signal_path).expanduser().resolve() if signal_path else None
    wants_signal_write = bool(
        promote_signal
        or explicit_signal_target is not None
        or _is_signals_path(root_path)
    )

    # Hard code gate: T2 cards MUST pass EGM blind review before any promotion to 03_memory/signals/.
    if wants_signal_write and review_tier == "T2" and egm_passed is not True:
        raise GateRejectionError(
            "T2_REQUIRES_EGM_BLIND_REVIEW",
            "硬闸门拦截：review_tier=T2 且 egm_blind_review_passed!=true，物理拒绝写入/升格 03_memory/signals/",
        )
    if _is_signals_path(root_path):
        raise ValueError(
            "output_root must be the INVESTRAG repository root, not a 03_memory/signals subdirectory; "
            "use --promote-signal or --signal-path to write signals"
        )
    if wants_signal_write and verdict not in PROMOTABLE_VERDICTS:
        raise GateRejectionError(
            "UNPROMOTABLE_VERDICT",
            f"硬闸门拦截：verdict={verdict!r} 不可升格写入 03_memory/signals/（仅允许 accepted/partial）",
        )

    slug_seed = str(raw.get("slug") or raw.get("title") or (tickers[0] if tickers else "card")).strip()
    slug_clean = _SLUG_SAFE_RE.sub("-", slug_seed).strip("-") or "research-card"
    date_prefix = pub_dt.date().isoformat()
    filename = f"{date_prefix}_{slug_clean}.md"

    frontmatter = {
        "review_tier": review_tier,
        "egm_blind_review_passed": egm_passed,
        "author_handle": author_handle,
        "source_url": source_url,
        "published_at": pub_dt.isoformat(timespec="seconds"),
        "entry_basis": entry_basis,
        "tickers": tickers,
        "error_tags": error_tags,
        "verdict": verdict,
        "falsification_rule": falsification_rule,
    }
    title = str(raw.get("title") or slug_seed).strip()
    summary = str(raw.get("summary") or "").strip()
    body_lines = [
        _render_yaml_frontmatter(frontmatter),
        "",
        f"# {title}",
        "",
        f"- **作者**: `{author_handle}` | **审核层级**: `{review_tier}` | **EGM 盲审通过**: `{egm_passed}`",
        f"- **结论**: `{verdict}` | **入场基准**: `{entry_basis}` | **标的**: {', '.join(tickers) if tickers else '无'}",
        f"- **原文链接**: {source_url}",
        f"- **证伪条件**: {falsification_rule}",
    ]
    if error_tags:
        body_lines.append(f"- **硬伤标签**: {', '.join(error_tags)}")
    if summary:
        body_lines.extend(["", "## 核心摘要", "", summary])
    body_lines.extend(["", "仅供理论学习和理论练习使用，不构成投资建议。", ""])
    markdown_text = "\n".join(body_lines)

    card_path = root_path / "01_sources" / "research" / category / filename
    _atomic_write_public_text(card_path, markdown_text)

    promoted_path: str | None = None
    if wants_signal_write:
        target_signal = explicit_signal_target or (root_path / "03_memory" / "signals" / filename)
        _atomic_write_public_text(target_signal, markdown_text)
        promoted_path = str(target_signal)

    return {
        "status": "written",
        "card_path": str(card_path),
        "signal_path": promoted_path,
        "review_tier": review_tier,
        "egm_blind_review_passed": egm_passed,
        "entry_basis": entry_basis,
        "verdict": verdict,
        "error_tags": error_tags,
    }


# ------------------------------------------------------------------ 2. record-source & author-scorecard

def record_source(
    raw: dict[str, Any],
    *,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and append an external source verification record to source_ledger.jsonl."""
    if not isinstance(raw, dict):
        raise ValueError("source record must be a JSON object")
    _assert_no_privacy_leak(raw, context="source_ledger")

    author_handle = str(raw.get("author_handle") or "").strip()
    source_url = str(raw.get("source_url") or "").strip()
    if not author_handle:
        raise ValueError("author_handle is required")
    if not source_url:
        raise ValueError("source_url is required")

    pub_dt = _parse_shanghai_dt(raw.get("published_at"))
    verdict = _validate_verdict(raw.get("verdict"))
    error_tags = _validate_error_tags(raw.get("error_tags"))

    tickers_raw = raw.get("tickers") or []
    if not isinstance(tickers_raw, list):
        raise ValueError("tickers must be a list")
    tickers = [str(t).strip() for t in tickers_raw if str(t).strip()]

    record = {
        "schema_version": 1,
        "recorded_at": dt.datetime.now(SHANGHAI).isoformat(timespec="seconds"),
        "author_handle": author_handle,
        "author_key": _normalize_handle(author_handle),
        "source_url": source_url,
        "published_at": pub_dt.isoformat(timespec="seconds"),
        "verdict": verdict,
        "error_tags": error_tags,
        "tickers": tickers,
        "note": str(raw.get("note") or "").strip(),
    }

    directory = resolve_runtime_dir(runtime_dir)
    path, total_rows = _append_jsonl_atomic(directory, SOURCE_LEDGER_FILE, record)
    return {
        "status": "recorded",
        "path": str(path),
        "total_records": total_rows,
        "author_handle": author_handle,
        "verdict": verdict,
        "error_tags": error_tags,
    }


def author_scorecard(
    handle: str,
    *,
    runtime_dir: str | Path | None = None,
    min_sample: int = MIN_SCORECARD_SAMPLE,
) -> dict[str, Any]:
    """Aggregate an author's historical verification records & error red flags without fake win rates."""
    target_key = _normalize_handle(handle)
    if not target_key:
        raise ValueError("handle must be non-empty")

    directory = resolve_runtime_dir(runtime_dir)
    records = _read_jsonl(directory / SOURCE_LEDGER_FILE)
    matched = [
        rec
        for rec in records
        if _normalize_handle(str(rec.get("author_key") or rec.get("author_handle") or "")) == target_key
    ]

    verdict_counts = {v: 0 for v in VERDICTS}
    tag_counts = {t: 0 for t in ERROR_TAGS}
    for rec in matched:
        v = str(rec.get("verdict") or "")
        if v in verdict_counts:
            verdict_counts[v] += 1
        for tag in rec.get("error_tags") or []:
            if tag in tag_counts:
                tag_counts[tag] += 1

    total = len(matched)
    red_flags = [
        {"error_tag": tag, "count": cnt, "rate": round(cnt / total, 4) if total > 0 else 0.0}
        for tag, cnt in tag_counts.items()
        if cnt > 0
    ]

    if total < min_sample:
        win_rate_status = "insufficient_sample"
        accepted_rate = None
        falsified_rate = None
    else:
        win_rate_status = "verified"
        accepted_rate = round(verdict_counts["accepted"] / total, 4)
        falsified_rate = round(verdict_counts["falsified"] / total, 4)

    return {
        "schema_version": 1,
        "author_handle": handle,
        "author_key": target_key,
        "total_reviewed": total,
        "min_sample_required": min_sample,
        "verdict_counts": verdict_counts,
        "error_tag_counts": tag_counts,
        "red_flags": red_flags,
        "has_red_flags": bool(red_flags),
        "win_rate_status": win_rate_status,
        "accepted_rate": accepted_rate,
        "falsified_rate": falsified_rate,
    }


# ------------------------------------------------------------------ 3. record-thesis & evaluate-theses

def record_thesis(
    raw: dict[str, Any],
    *,
    runtime_dir: str | Path | None = None,
    trading_dates: set[str] | None = None,
) -> dict[str, Any]:
    """Record an external thesis in isolated theses.jsonl with strict zero-lookahead entry_basis."""
    if not isinstance(raw, dict):
        raise ValueError("thesis payload must be a JSON object")
    _assert_no_privacy_leak(raw, context="theses_ledger")

    # Physically forbid persisting static qfq entry prices.
    for forbidden_px in ("qfq_price", "entry_qfq_price", "static_qfq_price"):
        if forbidden_px in raw and raw[forbidden_px] is not None:
            raise ValueError(
                f"static qfq price field {forbidden_px!r} is forbidden; returns must be computed via v_daily_hfq"
            )

    author_handle = str(raw.get("author_handle") or "").strip()
    source_url = str(raw.get("source_url") or "").strip()
    ticker = str(raw.get("ticker") or "").strip().upper()
    bucket = str(raw.get("bucket") or "").strip().lower()
    falsification_rule = str(raw.get("falsification_rule") or "").strip()
    if not author_handle:
        raise ValueError("author_handle is required")
    if not source_url:
        raise ValueError("source_url is required")
    if not ticker or not _THSCODE_RE.match(ticker):
        raise ValueError(f"ticker must match 6-digit thscode format (e.g. 600519.SH), got {raw.get('ticker')!r}")
    if bucket not in THESIS_BUCKET_SET:
        raise ValueError(f"bucket must be one of {list(THESIS_BUCKETS)}, got {raw.get('bucket')!r}")
    if not falsification_rule:
        raise ValueError("falsification_rule is required")

    directory = resolve_runtime_dir(runtime_dir)
    entry_basis, pub_dt, basis_rule = resolve_anti_lookahead_entry_basis(
        str(raw.get("published_at") or ""),
        raw.get("entry_basis"),
        runtime_dir=directory,
        trading_dates=trading_dates,
    )

    direction = str(raw.get("direction") or "long").strip().lower()
    if direction not in ("long", "short"):
        raise ValueError(f"direction must be 'long' or 'short', got {direction!r}")

    thesis_id = str(raw.get("thesis_id") or "").strip()
    if not thesis_id:
        digest = hashlib.sha256(
            f"{author_handle}|{source_url}|{ticker}|{pub_dt.isoformat()}".encode("utf-8")
        ).hexdigest()[:12]
        thesis_id = f"th_{pub_dt.strftime('%Y%m%d')}_{digest}"

    record = {
        "schema_version": 1,
        "thesis_id": thesis_id,
        "recorded_at": dt.datetime.now(SHANGHAI).isoformat(timespec="seconds"),
        "author_handle": author_handle,
        "author_key": _normalize_handle(author_handle),
        "source_url": source_url,
        "published_at": pub_dt.isoformat(timespec="seconds"),
        "published_date": pub_dt.date().isoformat(),
        "ticker": ticker,
        "bucket": bucket,
        "direction": direction,
        "entry_basis": entry_basis,
        "entry_basis_rule": basis_rule,
        "bench_code": str(raw.get("bench_code") or "").strip() or None,
        "falsification_rule": falsification_rule,
        "note": str(raw.get("note") or "").strip(),
    }

    path = directory / THESES_LEDGER_FILE
    with _ledger_lock(directory):
        existing_lines = [
            ln
            for ln in (path.read_text(encoding="utf-8").splitlines() if path.is_file() else [])
            if ln.strip()
        ]
        for ln in existing_lines:
            try:
                prev_obj = json.loads(ln)
            except json.JSONDecodeError:
                continue
            if isinstance(prev_obj, dict) and prev_obj.get("thesis_id") == thesis_id:
                return {
                    "status": "duplicate_skipped",
                    "thesis_id": thesis_id,
                    "bucket": prev_obj.get("bucket", bucket),
                    "entry_basis": prev_obj.get("entry_basis", entry_basis),
                    "entry_basis_rule": prev_obj.get("entry_basis_rule", basis_rule),
                    "path": str(path),
                    "total_records": len(existing_lines),
                }
        existing_lines.append(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        atomic_write_text(path, "\n".join(existing_lines) + "\n")
    return {
        "status": "recorded",
        "thesis_id": thesis_id,
        "bucket": bucket,
        "entry_basis": entry_basis,
        "entry_basis_rule": basis_rule,
        "path": str(path),
        "total_records": len(existing_lines),
    }


def _load_index_history_bars(index_cache_dir: Path | None, bench_code: str) -> dict[str, dict[str, float | None]] | None:
    if index_cache_dir is None or not index_cache_dir.is_dir():
        return None
    safe_name = bench_code.replace(".", "_")
    for candidate in (index_cache_dir / f"{safe_name}.json", index_cache_dir / f"{bench_code}.json"):
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = payload.get("bars") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            continue
        bars: dict[str, dict[str, float | None]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            d = str(row.get("date") or "")[:10]
            c = row.get("close")
            o = row.get("open")
            if d and _is_finite_num(c) and float(c) > 0:
                open_val = float(o) if (_is_finite_num(o) and float(o) > 0) else None
                bars[d] = {"open": open_val, "close": float(c)}
        if bars:
            return bars
    return None


def _first_date_ge(sorted_dates: list[str], target: str) -> str | None:
    idx = bisect.bisect_left(sorted_dates, target)
    return sorted_dates[idx] if idx < len(sorted_dates) else None


def _first_date_gt(sorted_dates: list[str], target: str) -> str | None:
    idx = bisect.bisect_right(sorted_dates, target)
    return sorted_dates[idx] if idx < len(sorted_dates) else None


def evaluate_theses(
    *,
    runtime_dir: str | Path | None = None,
    theses: list[dict[str, Any]] | None = None,
    hfq_rows: list[dict[str, Any]] | None = None,
    duckdb_fixture: str | Path | None = None,
    index_cache_dir: str | Path | None = None,
    lock_path: str | Path | None = None,
    query_fn: Callable[..., list[dict[str, Any]]] | None = None,
    min_sample: int = MIN_SCORECARD_SAMPLE,
) -> dict[str, Any]:
    """Evaluate external theses in a single back-adjusted `v_daily_hfq` query, split by accepted/rejected."""
    directory = resolve_runtime_dir(runtime_dir) if (theses is None or runtime_dir is not None) else None
    if theses is None:
        assert directory is not None
        theses_list = _read_jsonl(directory / THESES_LEDGER_FILE)
    else:
        theses_list = list(theses)

    if not theses_list:
        return {
            "schema_version": 1,
            "price_basis": "v_daily_hfq",
            "survivorship_note": SURVIVORSHIP_NOTE,
            "total_theses": 0,
            "buckets": {
                "accepted": {"count": 0, "summary_status": "insufficient_sample", "min_sample_required": min_sample},
                "rejected": {"count": 0, "summary_status": "insufficient_sample", "min_sample_required": min_sample},
            },
            "evaluations": [],
        }

    pub_dates: list[str] = []
    for item in theses_list:
        pd_str = str(item.get("published_date") or "")[:10]
        if not pd_str and item.get("published_at"):
            pd_str = _parse_shanghai_dt(item["published_at"]).date().isoformat()
        if pd_str:
            try:
                pub_dates.append(dt.date.fromisoformat(pd_str).isoformat())
            except ValueError:
                continue

    if not pub_dates:
        return {
            "schema_version": 1,
            "price_basis": "v_daily_hfq",
            "hfq_latest_date": None,
            "survivorship_note": SURVIVORSHIP_NOTE,
            "total_theses": len(theses_list),
            "buckets": {
                "accepted": {"count": 0, "summary_status": "insufficient_sample", "min_sample_required": min_sample},
                "rejected": {"count": 0, "summary_status": "insufficient_sample", "min_sample_required": min_sample},
            },
            "evaluations": [],
        }

    min_pub_date = min(pub_dates)
    max_needed_date = (dt.date.fromisoformat(max(pub_dates)) + dt.timedelta(days=45)).isoformat()

    # Single query over v_daily_hfq (never mixes static qfq with future qfq).
    if hfq_rows is not None:
        rows = hfq_rows
    elif duckdb_fixture is not None:
        fx = json.loads(Path(duckdb_fixture).read_text(encoding="utf-8"))
        rows = fx.get("v_daily_hfq", fx) if isinstance(fx, dict) else fx
    else:
        qfn = query_fn or query_hithink_duckdb_json
        sql = (
            "SELECT thscode, CAST(date AS VARCHAR) AS date, open, close "
            f"FROM v_daily_hfq WHERE date >= DATE '{min_pub_date}' AND date <= DATE '{max_needed_date}' "
            "ORDER BY date, thscode"
        )
        rows = qfn(sql, lock_path=lock_path)

    bars_by_code: dict[str, dict[str, dict[str, float]]] = {}
    dates_by_code: dict[str, list[str]] = {}
    market_dates_set: set[str] = set()

    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("thscode") or "").strip().upper()
        day = str(row.get("date") or "")[:10]
        open_px = row.get("open")
        close_px = row.get("close")
        if (
            code
            and day
            and _is_finite_num(open_px)
            and _is_finite_num(close_px)
            and float(open_px) > 0
            and float(close_px) > 0
        ):
            bars_by_code.setdefault(code, {})[day] = {"open": float(open_px), "close": float(close_px)}
            market_dates_set.add(day)

    for code, day_map in bars_by_code.items():
        dates_by_code[code] = sorted(day_map)
    market_dates = sorted(market_dates_set)
    market_date_idx = {d: i for i, d in enumerate(market_dates)}
    hfq_latest_date = market_dates[-1] if market_dates else None

    resolved_idx_cache: Path | None = None
    if index_cache_dir is not None:
        resolved_idx_cache = Path(index_cache_dir).expanduser()
    elif directory is not None:
        candidate_dir = directory / "index_history_cache"
        if candidate_dir.is_dir():
            resolved_idx_cache = candidate_dir

    bench_cache: dict[str, dict[str, dict[str, float | None]] | None] = {}
    evaluations: list[dict[str, Any]] = []

    for item in theses_list:
        thesis_id = str(item.get("thesis_id") or "")
        ticker = str(item.get("ticker") or "").strip().upper()
        bucket = str(item.get("bucket") or "accepted").strip().lower()
        direction = str(item.get("direction") or "long").strip().lower()
        sign = -1.0 if direction == "short" else 1.0
        entry_basis = str(item.get("entry_basis") or "next_open").strip()
        pub_date = str(item.get("published_date") or "")[:10]
        if not pub_date and item.get("published_at"):
            pub_date = _parse_shanghai_dt(item["published_at"]).date().isoformat()
        bench_code = str(item.get("bench_code") or "").strip() or None

        stock_bars = bars_by_code.get(ticker, {})
        stock_dates = dates_by_code.get(ticker, [])

        if not market_dates or not stock_dates:
            evaluations.append({
                "thesis_id": thesis_id,
                "ticker": ticker,
                "bucket": bucket,
                "entry_basis": entry_basis,
                "status": "missing_hfq_bars",
                "anchor_date": None,
                "suspended_shifted": False,
                "returns": {},
                "excess_vs_all_a_median": {},
                "excess_vs_bench": None,
                "missing_reason": "index_history_not_cached" if bench_code else None,
            })
            continue

        # Anti-lookahead double check: if same_day_* was recorded on a holiday absent from market_dates,
        # refuse silently shifting to the next trading day's close.
        if entry_basis in ("same_day_open", "same_day_close") and hfq_latest_date and pub_date <= hfq_latest_date and pub_date not in market_date_idx:
            evaluations.append({
                "thesis_id": thesis_id,
                "ticker": ticker,
                "bucket": bucket,
                "entry_basis": entry_basis,
                "status": "non_trading_day_basis_mismatch",
                "anchor_date": None,
                "suspended_shifted": False,
                "returns": {},
                "excess_vs_all_a_median": {},
                "excess_vs_bench": None,
                "missing_reason": "non_trading_day_must_use_next_open",
            })
            continue

        # Determine nominal market anchor date & stock actual anchor date (with suspension shifting).
        if entry_basis == "next_open":
            nominal_anchor = _first_date_gt(market_dates, pub_date)
        else:
            nominal_anchor = _first_date_ge(market_dates, pub_date)

        suspended_shifted = False
        if nominal_anchor is None:
            actual_anchor = None
        elif nominal_anchor in stock_bars:
            actual_anchor = nominal_anchor
        else:
            actual_anchor = _first_date_ge(stock_dates, nominal_anchor)
            if actual_anchor is not None:
                suspended_shifted = True

        if actual_anchor is None:
            evaluations.append({
                "thesis_id": thesis_id,
                "ticker": ticker,
                "bucket": bucket,
                "entry_basis": entry_basis,
                "status": "pending_anchor_bar",
                "anchor_date": None,
                "suspended_shifted": suspended_shifted,
                "returns": {},
                "excess_vs_all_a_median": {},
                "excess_vs_bench": None,
                "missing_reason": "index_history_not_cached" if bench_code else None,
            })
            continue

        anchor_bar = stock_bars[actual_anchor]
        anchor_price = anchor_bar["close"] if entry_basis == "same_day_close" else anchor_bar["open"]
        anchor_mkt_idx = market_date_idx.get(actual_anchor)

        t0_intraday: float | None = None
        if entry_basis == "next_open":
            t0_intraday = round((anchor_bar["close"] / anchor_bar["open"] - 1.0) * sign, 6)

        horizon_returns: dict[str, float | None] = {}
        horizon_dates: dict[str, str | None] = {}
        excess_vs_all_a: dict[str, float | None] = {}
        excess_vs_bench_map: dict[str, float | None] = {}
        bench_missing_horizons: list[str] = []
        bench_missing_reason: str | None = None

        bench_bars: dict[str, dict[str, float | None]] | None = None
        if bench_code:
            if bench_code not in bench_cache:
                bench_cache[bench_code] = _load_index_history_bars(resolved_idx_cache, bench_code)
            bench_bars = bench_cache[bench_code]
            if bench_bars is None:
                bench_missing_reason = "index_history_not_cached"

        for k in HORIZONS:
            label = f"T+{k}"
            if anchor_mkt_idx is None or anchor_mkt_idx + k >= len(market_dates):
                horizon_returns[label] = None
                horizon_dates[label] = None
                excess_vs_all_a[label] = None
                if bench_bars is not None:
                    excess_vs_bench_map[label] = None
                continue

            nominal_target = market_dates[anchor_mkt_idx + k]
            if nominal_target in stock_bars:
                actual_target = nominal_target
            else:
                actual_target = _first_date_ge(stock_dates, nominal_target)
                if actual_target is not None:
                    suspended_shifted = True

            if actual_target is None:
                horizon_returns[label] = None
                horizon_dates[label] = None
                excess_vs_all_a[label] = None
                if bench_bars is not None:
                    excess_vs_bench_map[label] = None
                continue

            stock_ret = (stock_bars[actual_target]["close"] / anchor_price - 1.0) * sign
            horizon_returns[label] = round(stock_ret, 6)
            horizon_dates[label] = actual_target

            # All-A median return over the same [actual_anchor, actual_target] window.
            mkt_rets: list[float] = []
            for other_bars in bars_by_code.values():
                b0 = other_bars.get(actual_anchor)
                b1 = other_bars.get(actual_target)
                if b0 is None or b1 is None:
                    continue
                p0 = b0["close"] if entry_basis == "same_day_close" else b0["open"]
                if p0 > 0:
                    mkt_rets.append(b1["close"] / p0 - 1.0)
            if mkt_rets:
                med_ret = statistics.median(mkt_rets)
                excess_vs_all_a[label] = round(stock_ret - med_ret * sign, 6)
            else:
                excess_vs_all_a[label] = None

            if bench_bars is not None:
                bb0 = bench_bars.get(actual_anchor)
                bb1 = bench_bars.get(actual_target)
                if bb0 and bb1:
                    bp0 = bb0["close"] if entry_basis == "same_day_close" else bb0["open"]
                    bp1 = bb1["close"]
                    if bp0 is None:
                        excess_vs_bench_map[label] = None
                        bench_missing_horizons.append(label)
                        bench_missing_reason = "index_open_price_missing"
                    elif bp1 is not None and bp0 > 0:
                        bench_ret = bp1 / bp0 - 1.0
                        excess_vs_bench_map[label] = round(stock_ret - bench_ret * sign, 6)
                    else:
                        excess_vs_bench_map[label] = None
                        bench_missing_horizons.append(label)
                        bench_missing_reason = bench_missing_reason or "index_history_not_cached"
                else:
                    excess_vs_bench_map[label] = None
                    bench_missing_horizons.append(label)
                    bench_missing_reason = bench_missing_reason or "index_history_not_cached"

        has_any_bench_excess = any(v is not None for v in excess_vs_bench_map.values())
        eval_entry: dict[str, Any] = {
            "thesis_id": thesis_id,
            "ticker": ticker,
            "bucket": bucket,
            "direction": direction,
            "entry_basis": entry_basis,
            "status": "evaluated",
            "anchor_date": actual_anchor,
            "suspended_shifted": suspended_shifted,
            "returns": horizon_returns,
            "horizon_dates": horizon_dates,
            "excess_vs_all_a_median": excess_vs_all_a,
            "excess_vs_bench": excess_vs_bench_map if (bench_bars is not None and has_any_bench_excess) else None,
            "missing_reason": bench_missing_reason,
        }
        if bench_missing_horizons:
            eval_entry["bench_missing_horizons"] = bench_missing_horizons
        if entry_basis == "next_open":
            eval_entry["T+0_intraday"] = t0_intraday
        evaluations.append(eval_entry)

    # Bucketed summaries (strictly separated accepted vs rejected; never merged).
    buckets_summary: dict[str, Any] = {}
    for bucket_name in THESIS_BUCKETS:
        bucket_items = [e for e in evaluations if e.get("bucket") == bucket_name]
        t5_vals = [
            e["returns"]["T+5"]
            for e in bucket_items
            if isinstance(e.get("returns"), dict) and _is_finite_num(e["returns"].get("T+5"))
        ]
        t5_excess = [
            e["excess_vs_all_a_median"]["T+5"]
            for e in bucket_items
            if isinstance(e.get("excess_vs_all_a_median"), dict)
            and _is_finite_num(e["excess_vs_all_a_median"].get("T+5"))
        ]
        if len(t5_vals) < min_sample:
            buckets_summary[bucket_name] = {
                "count": len(bucket_items),
                "t5_completed": len(t5_vals),
                "min_sample_required": min_sample,
                "summary_status": "insufficient_sample",
                "median_t5_return": None,
                "median_t5_excess_vs_all_a": None,
                "win_rate_t5": None,
            }
        else:
            buckets_summary[bucket_name] = {
                "count": len(bucket_items),
                "t5_completed": len(t5_vals),
                "min_sample_required": min_sample,
                "summary_status": "verified",
                "median_t5_return": round(statistics.median(t5_vals), 6),
                "median_t5_excess_vs_all_a": round(statistics.median(t5_excess), 6) if t5_excess else None,
                "win_rate_t5": round(sum(1 for x in t5_vals if x > 0) / len(t5_vals), 4),
            }

    return {
        "schema_version": 1,
        "price_basis": "v_daily_hfq",
        "hfq_latest_date": hfq_latest_date,
        "survivorship_note": SURVIVORSHIP_NOTE,
        "total_theses": len(theses_list),
        "buckets": buckets_summary,
        "evaluations": evaluations,
    }


def _load_json_input(path_arg: str | None) -> dict[str, Any]:
    data = (
        json.loads(Path(path_arg).read_text(encoding="utf-8"))
        if path_arg
        else json.load(sys.stdin)
    )
    if not isinstance(data, dict):
        raise ValueError("input payload must be a JSON object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic external research verification ledger")
    sub = parser.add_subparsers(dest="command", required=True)

    p_card = sub.add_parser("write-card", help="Write structured research card Markdown with T2 EGM gate")
    p_card.add_argument("--input", default=None, help="JSON card payload (default stdin)")
    p_card.add_argument("--output-root", required=True, help="Target INVESTRAG root directory")
    p_card.add_argument("--runtime-dir", default=None, help="Optional runtime dir for local trading calendar cache")
    p_card.add_argument("--promote-signal", action="store_true", help="Also promote/write to 03_memory/signals/")
    p_card.add_argument("--signal-path", default=None, help="Optional explicit signal destination path")

    p_src = sub.add_parser("record-source", help="Append external source verification record")
    p_src.add_argument("--input", default=None, help="JSON source record (default stdin)")
    p_src.add_argument("--runtime-dir", default=None)

    p_sc = sub.add_parser("author-scorecard", help="Aggregate author historical verification scorecard")
    p_sc.add_argument("--handle", required=True, help="Author handle (with or without leading @)")
    p_sc.add_argument("--runtime-dir", default=None)

    p_th = sub.add_parser("record-thesis", help="Record external thesis with anti-lookahead entry_basis")
    p_th.add_argument("--input", default=None, help="JSON thesis payload (default stdin)")
    p_th.add_argument("--runtime-dir", default=None)

    p_ev = sub.add_parser("evaluate-theses", help="Evaluate external theses using local DuckDB v_daily_hfq")
    p_ev.add_argument("--runtime-dir", default=None)
    p_ev.add_argument("--duckdb-fixture", default=None, help="Optional offline JSON fixture for v_daily_hfq")
    p_ev.add_argument("--index-cache-dir", default=None, help="Optional offline index history cache dir")

    args = parser.parse_args(argv)
    try:
        if args.command == "write-card":
            raw = _load_json_input(args.input)
            res = write_research_card(
                raw,
                output_root=args.output_root,
                promote_signal=args.promote_signal,
                signal_path=args.signal_path,
                runtime_dir=args.runtime_dir,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == "record-source":
            raw = _load_json_input(args.input)
            res = record_source(raw, runtime_dir=args.runtime_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == "author-scorecard":
            res = author_scorecard(args.handle, runtime_dir=args.runtime_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == "record-thesis":
            raw = _load_json_input(args.input)
            res = record_thesis(raw, runtime_dir=args.runtime_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        res = evaluate_theses(
            runtime_dir=args.runtime_dir,
            duckdb_fixture=args.duckdb_fixture,
            index_cache_dir=args.index_cache_dir,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except GateRejectionError as exc:
        print(json.dumps({"status": "rejected", "code": exc.code, "error": exc.message}, ensure_ascii=False), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
