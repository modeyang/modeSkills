#!/usr/bin/env python3
"""Minimal dual-cadence flywheel recorder, weekly reliability auditor, and monthly backtester.

Subcommands:
  * record-decision  Append 1 JSONL row under ~/.local/share/modebot-intraday/decisions/YYYY-MM-DD.jsonl
                     ONLY when actionable_window=true or regime_changed=true; requires bench_code,
                     falsification_rule, ts, regime, actionable_window; rejects private fields.
  * weekly-audit     Pure engineering reliability + discipline fact audit over recent 5 trading days:
                     missing slot rate, degraded rate, privacy block count (>0 -> hard red light),
                     optional read-only portfolio.sqlite same-day roundtrip fact count (never invents
                     intraday trade ordering), manual intervention placeholder, and <=2 review candidates
                     (never auto-creates tickets).
  * monthly-backtest Full-sample T+5 backtest gate: refuses win-rate / excess-return output whenever
                     valid bench_code sample count N < 10 (returns status="insufficient_sample").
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
import sqlite3
import statistics
import sys
from pathlib import Path
from typing import Any, Iterator

from runtime_calendar import (
    atomic_write_text,
    ensure_private_dir,
    resolve_runtime_dir,
)
from runtime_duckdb_lock import query_hithink_duckdb_json
from runtime_feishu_deliver import RECEIPT_FILE, scan_privacy
from runtime_state_chain import DATE_FILE_RE

MIN_BACKTEST_SAMPLE = 10
REQUIRED_DECISION_FIELDS = ("bench_code", "falsification_rule", "ts", "regime", "actionable_window")
INTRADAY_EXPECTED_SLOTS: tuple[str, ...] = ("09:26", "10:30", "11:30", "14:40")
_DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_SLOT_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})")
_INDEX_CODE_RE = re.compile(r"(?:\.TI$|^000\d{3}\.SH$|^399\d{3}\.SZ$|^899\d{3}\.BJ$)", re.IGNORECASE)


def _is_index_code(code: str) -> bool:
    return bool(_INDEX_CODE_RE.search(str(code or "").strip()))


def _normalize_slot_label(slot: Any) -> str:
    text = str(slot or "").strip()
    m = _SLOT_TIME_RE.match(text)
    if m:
        return f"{int(m.group(1)):02d}:{int(m.group(2)):02d}"
    return text


def _is_finite_num(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


@contextlib.contextmanager
def _decisions_lock(decisions_dir: Path) -> Iterator[None]:
    ensure_private_dir(decisions_dir)
    lock_path = decisions_dir / ".decisions.lock"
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


# ------------------------------------------------------------------ 1. record-decision

def record_decision(
    raw: dict[str, Any],
    *,
    runtime_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Validate and record a public decision row when actionable_window or regime_changed."""
    if not isinstance(raw, dict):
        raise ValueError("decision record must be a JSON object")

    privacy_hits = scan_privacy(raw)
    if privacy_hits:
        raise ValueError(f"private fields forbidden in decision log: {','.join(privacy_hits[:4])}")

    for field in REQUIRED_DECISION_FIELDS:
        if field not in raw:
            raise ValueError(f"missing required field: {field}")

    for text_field in ("bench_code", "falsification_rule", "ts", "regime"):
        val = raw.get(text_field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"field {text_field} must be a non-empty string")

    if not isinstance(raw.get("actionable_window"), bool):
        raise ValueError("actionable_window must be a boolean")

    regime_changed = bool(raw.get("regime_changed", False))
    actionable = raw["actionable_window"]
    if not actionable and not regime_changed:
        return {
            "status": "skipped",
            "reason": "not_actionable_and_regime_unchanged",
        }

    ts_str = raw["ts"].strip()
    date_match = _DATE_PREFIX_RE.match(ts_str)
    if not date_match:
        raise ValueError(f"ts must start with YYYY-MM-DD: {ts_str!r}")
    trade_date = date_match.group(1)
    dt.date.fromisoformat(trade_date)

    record = {
        "schema_version": 1,
        "trade_date": trade_date,
        "ts": ts_str,
        "regime": raw["regime"].strip(),
        "regime_changed": regime_changed,
        "actionable_window": actionable,
        "bench_code": raw["bench_code"].strip(),
        "falsification_rule": raw["falsification_rule"].strip(),
        "note": str(raw.get("note") or "").strip(),
    }

    base_dir = resolve_runtime_dir(runtime_dir)
    decisions_dir = base_dir / "decisions"
    day_path = decisions_dir / f"{trade_date}.jsonl"

    with _decisions_lock(decisions_dir):
        existing: list[str] = []
        if day_path.is_file():
            existing = [ln for ln in day_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        existing.append(json.dumps(record, ensure_ascii=False, separators=(",", ":")))
        atomic_write_text(day_path, "\n".join(existing) + "\n")

    return {
        "status": "recorded",
        "trade_date": trade_date,
        "path": str(day_path),
        "records_today": len(existing),
    }


# ------------------------------------------------------------------ 2. weekly-audit

def _count_same_day_roundtrips(portfolio_db: Path, dates: list[str]) -> dict[str, Any]:
    """Read-only fact count of same-day buy+sell on the same code (no intraday ordering assumed)."""
    if not dates or not portfolio_db.is_file():
        return {"available": False, "roundtrip_count": None, "pairs": []}
    try:
        with sqlite3.connect(f"file:{portfolio_db}?mode=ro", uri=True) as conn:
            tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            if "observed_trades" not in tables:
                return {"available": False, "roundtrip_count": None, "pairs": []}
            placeholders = ",".join("?" for _ in dates)
            rows = conn.execute(
                f"SELECT date, payload FROM observed_trades WHERE date IN ({placeholders})",
                dates,
            ).fetchall()
    except sqlite3.Error as exc:
        return {"available": False, "roundtrip_count": None, "error": str(exc)[:100], "pairs": []}

    sides_by_day_code: dict[tuple[str, str], set[str]] = {}
    for trade_date, payload_raw in rows:
        try:
            payload = json.loads(payload_raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        code = str(payload.get("code") or "").strip()
        side_raw = str(payload.get("side") or "").strip().lower()
        if not code or not side_raw:
            continue
        if side_raw in ("buy", "b", "买入", "证券买入"):
            norm_side = "buy"
        elif side_raw in ("sell", "s", "卖出", "证券卖出"):
            norm_side = "sell"
        else:
            continue
        sides_by_day_code.setdefault((str(trade_date), code), set()).add(norm_side)

    pairs = sorted(
        (
            {"date": d, "code": c}
            for (d, c), sides in sides_by_day_code.items()
            if "buy" in sides and "sell" in sides
        ),
        key=lambda x: (x["date"], x["code"]),
    )
    return {
        "available": True,
        "roundtrip_count": len(pairs),
        "pairs": pairs,
    }


def _is_close_record(rec: dict[str, Any]) -> bool:
    if str(rec.get("mode") or "").strip().lower() == "close":
        return True
    slot = str(rec.get("slot") or "").strip().lower()
    if slot == "close":
        return True
    match = _SLOT_TIME_RE.match(slot)
    if match:
        hour, minute = int(match.group(1)), int(match.group(2))
        return (hour * 60 + minute) >= 15 * 60
    return False


def _summarize_dual_ledgers(directory: Path, window_dates: list[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Summarize modebot own decisions ledger and external theses ledger independently (never mixed)."""
    decisions_dir = directory / "decisions"
    dec_total = 0
    dec_in_window = 0
    if decisions_dir.is_dir():
        for entry in sorted(decisions_dir.iterdir()):
            if not entry.is_file() or not DATE_FILE_RE.match(entry.name):
                continue
            day = entry.stem
            try:
                lines = [ln for ln in entry.read_text(encoding="utf-8").splitlines() if ln.strip()]
            except OSError:
                continue
            dec_total += len(lines)
            if day in window_dates:
                dec_in_window += len(lines)

    decisions_ledger = {
        "ledger": "modebot_decisions",
        "path": str(decisions_dir),
        "total_records": dec_total,
        "window_records": dec_in_window,
        "min_sample_required": MIN_BACKTEST_SAMPLE,
        "sample_gate_status": "ready" if dec_total >= MIN_BACKTEST_SAMPLE else "insufficient_sample",
    }

    theses_path = directory / "theses.jsonl"
    accepted_total = 0
    rejected_total = 0
    accepted_window = 0
    rejected_window = 0
    win_start = min(window_dates) if window_dates else None
    win_end = max(window_dates) if window_dates else None
    if theses_path.is_file():
        try:
            for line in theses_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(rec, dict):
                    continue
                bucket = str(rec.get("bucket") or "").strip().lower()
                pub_day = str(rec.get("published_at") or "")[:10]
                in_win = bool(win_start and win_end and pub_day and win_start <= pub_day <= win_end)
                if bucket == "accepted":
                    accepted_total += 1
                    if in_win:
                        accepted_window += 1
                elif bucket == "rejected":
                    rejected_total += 1
                    if in_win:
                        rejected_window += 1
        except OSError:
            pass

    external_theses_ledger = {
        "ledger": "external_theses",
        "path": str(theses_path),
        "isolated_from_decisions": True,
        "accepted": {
            "total_records": accepted_total,
            "window_records": accepted_window,
            "min_sample_required": MIN_BACKTEST_SAMPLE,
            "sample_gate_status": "ready" if accepted_total >= MIN_BACKTEST_SAMPLE else "insufficient_sample",
        },
        "rejected": {
            "total_records": rejected_total,
            "window_records": rejected_window,
            "min_sample_required": MIN_BACKTEST_SAMPLE,
            "sample_gate_status": "ready" if rejected_total >= MIN_BACKTEST_SAMPLE else "insufficient_sample",
        },
    }
    return decisions_ledger, external_theses_ledger


def run_weekly_audit(
    *,
    runtime_dir: str | Path | None = None,
    days: int = 5,
    expected_slots_per_day: int | None = None,
    expected_slots: tuple[str, ...] | list[str] | None = None,
    portfolio_db: str | Path | None = None,
    manual_interventions: int | None = None,
) -> dict[str, Any]:
    """Audit engineering reliability, slot completeness by explicit slot names, and dual ledgers."""
    directory = resolve_runtime_dir(runtime_dir)
    if expected_slots is not None:
        slot_roster = tuple(_normalize_slot_label(s) for s in expected_slots if str(s).strip())
    elif expected_slots_per_day is not None and expected_slots_per_day < len(INTRADAY_EXPECTED_SLOTS):
        slot_roster = INTRADAY_EXPECTED_SLOTS[: max(expected_slots_per_day, 0)]
    else:
        slot_roster = INTRADAY_EXPECTED_SLOTS

    expected_count_per_day = (
        max(int(expected_slots_per_day), len(slot_roster))
        if expected_slots is None and expected_slots_per_day is not None
        else len(slot_roster)
    )

    date_files: list[tuple[str, Path]] = []
    if directory.is_dir():
        for entry in sorted(directory.iterdir()):
            if not entry.is_file():
                continue
            m = DATE_FILE_RE.match(entry.name)
            if m:
                date_files.append((m.group(1), entry))

    recent = date_files[-days:] if days > 0 else []
    window_dates = [d for d, _ in recent]
    total_expected = len(recent) * expected_count_per_day
    total_observed = 0
    total_missing = 0
    total_degraded = 0
    per_day: list[dict[str, Any]] = []

    for day, path in recent:
        records: list[dict[str, Any]] = []
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    if isinstance(rec, dict):
                        records.append(rec)
        except (OSError, json.JSONDecodeError):
            records = []

        intraday_slots_seen: set[str] = set()
        close_slots_seen: set[str] = set()
        for rec in records:
            slot_val = _normalize_slot_label(rec.get("slot"))
            if not slot_val:
                continue
            if _is_close_record(rec):
                close_slots_seen.add(slot_val)
            else:
                intraday_slots_seen.add(slot_val)

        matched_expected = [s for s in slot_roster if s in intraday_slots_seen]
        missing_expected = [s for s in slot_roster if s not in intraday_slots_seen]
        missing_cnt = max(len(missing_expected), expected_count_per_day - len(intraday_slots_seen))
        degraded_cnt = sum(
            1
            for r in records
            if r.get("degraded") is True or r.get("usable_as_baseline") is False
        )
        total_observed += len(records)
        total_missing += missing_cnt
        total_degraded += degraded_cnt
        per_day.append({
            "date": day,
            "records": len(records),
            "distinct_slots": len(matched_expected),
            "observed_intraday_slots": matched_expected,
            "missing_intraday_slots": missing_expected,
            "close_slots_observed": sorted(close_slots_seen),
            "missing_slots": missing_cnt,
            "degraded_records": degraded_cnt,
        })

    missing_slot_rate = round(total_missing / total_expected, 4) if total_expected > 0 else None
    degraded_rate = round(total_degraded / total_observed, 4) if total_observed > 0 else None

    # Inspect receipts.jsonl for privacy blocks and delivery failures.
    receipt_path = directory / RECEIPT_FILE
    privacy_block_count = 0
    verified_deliveries = 0
    if receipt_path.is_file():
        for line in receipt_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            rec_date = str(rec.get("trade_date") or rec.get("target_date") or rec.get("recorded_at") or "")[:10]
            if window_dates:
                in_window = bool(rec_date and min(window_dates) <= rec_date <= max(window_dates))
            else:
                in_window = True
            if not in_window:
                continue
            if rec.get("event") == "privacy_refused" or rec.get("reason") == "privacy-refused":
                privacy_block_count += 1
            elif rec.get("verified") is True:
                verified_deliveries += 1

    hard_red_light = privacy_block_count > 0

    roundtrip_stats = (
        _count_same_day_roundtrips(Path(portfolio_db).expanduser(), window_dates)
        if portfolio_db
        else {"available": False, "roundtrip_count": None, "pairs": []}
    )

    decisions_ledger, external_theses_ledger = _summarize_dual_ledgers(directory, window_dates)

    candidates: list[str] = []
    if hard_red_light:
        candidates.append(f"【硬红灯】近窗口出现 {privacy_block_count} 次隐私拦截命中，立即排查上游载荷与卡片模板字段隔离。")
    if missing_slot_rate is not None and missing_slot_rate > 0.1:
        candidates.append(f"盘中预期 4 档缺档率 {missing_slot_rate * 100:.1f}% 偏高，复核定时触发器与日历 precheck 链路。")
    if degraded_rate is not None and degraded_rate > 0.2 and len(candidates) < 2:
        candidates.append(f"降级率 {degraded_rate * 100:.1f}% 偏高，核查 hithink 超时阈值与备源切换日志。")
    candidates = candidates[:2]

    return {
        "schema_version": 2,
        "audit_type": "weekly_engineering_and_discipline",
        "window_dates": window_dates,
        "days_audited": len(window_dates),
        "expected_intraday_slots": list(slot_roster),
        "expected_slots_per_day": expected_count_per_day,
        "missing_slot_rate": missing_slot_rate,
        "degraded_rate": degraded_rate,
        "verified_deliveries": verified_deliveries,
        "privacy_block_count": privacy_block_count,
        "hard_red_light": hard_red_light,
        "same_day_roundtrip_facts": roundtrip_stats,
        "manual_interventions": manual_interventions,
        "ledgers": {
            "decisions": decisions_ledger,
            "external_theses": external_theses_ledger,
            "mixing_forbidden": True,
        },
        "candidates_for_review": candidates,
        "auto_ticket_created": False,
        "per_day": per_day,
    }


def render_weekly_audit_markdown(report: dict[str, Any]) -> str:
    dates = report.get("window_dates") or []
    period = f"{dates[0]} ~ {dates[-1]}" if dates else "无状态文件"
    red_badge = "🔴 硬红灯（隐私拦截命中 > 0）" if report["hard_red_light"] else "🟢 正常（隐私拦截 = 0）"
    miss_pct = f"{report['missing_slot_rate'] * 100:.1f}%" if report["missing_slot_rate"] is not None else "N/A"
    deg_pct = f"{report['degraded_rate'] * 100:.1f}%" if report["degraded_rate"] is not None else "N/A"
    rt = report["same_day_roundtrip_facts"]
    rt_str = str(rt["roundtrip_count"]) if rt.get("available") else "未接入只读持仓库"
    manual_str = (
        str(report["manual_interventions"])
        if report["manual_interventions"] is not None
        else "待人工填写"
    )
    expected_slots_str = "/".join(report.get("expected_intraday_slots") or INTRADAY_EXPECTED_SLOTS)
    ledgers = report.get("ledgers") or {}
    dec = ledgers.get("decisions") or {}
    ext = ledgers.get("external_theses") or {}
    ext_acc = ext.get("accepted") or {}
    ext_rej = ext.get("rejected") or {}

    lines = [
        f"# 盘中运行周度工程与纪律审计 ({period})",
        "",
        f"- **隐私隔离状态**: {red_badge}（命中数: `{report['privacy_block_count']}`）",
        f"- **覆盖交易日**: {report['days_audited']} 天（盘中预期 {report['expected_slots_per_day']} 档：{expected_slots_str}；收盘 15:00 单独统计不冲抵盘中缺档）",
        f"- **盘中缺档率**: {miss_pct} | **降级率**: {deg_pct} | **已核验飞书送达**: {report['verified_deliveries']}",
        f"- **同票同日双向成交事实次数**: {rt_str}（仅客观事实计数，不推断盘中先后顺序）",
        f"- **人工介入次数**: {manual_str}",
        "",
        "## 双账本独立样本统计（严禁混凑 N>=10）",
        f"- **账本 1（modebot 自身 decisions）**: 累计 `{dec.get('total_records', 0)}` 条（本窗口 `{dec.get('window_records', 0)}` 条），门禁状态 `{dec.get('sample_gate_status', 'insufficient_sample')}`",
        f"- **账本 2（外源 theses，物理隔离）**: accepted 累计 `{ext_acc.get('total_records', 0)}` 条（`{ext_acc.get('sample_gate_status', 'insufficient_sample')}`）| rejected 累计 `{ext_rej.get('total_records', 0)}` 条（`{ext_rej.get('sample_gate_status', 'insufficient_sample')}`）",
        "",
        "## 待拍板候选（最多 2 条，不自动建工单）",
    ]
    cands = report.get("candidates_for_review") or []
    if cands:
        for idx, item in enumerate(cands, 1):
            lines.append(f"{idx}. {item}")
    else:
        lines.append("- 本周无需要拍板的工程/纪律告警项。")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------ 3. monthly-backtest

def _load_index_cache_closes(index_cache_dir: Path | None, code: str) -> dict[str, float]:
    if index_cache_dir is None or not index_cache_dir.is_dir():
        return {}
    safe_name = code.replace(".", "_")
    for candidate in (index_cache_dir / f"{safe_name}.json", index_cache_dir / f"{code}.json"):
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        rows = payload.get("bars") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            continue
        closes: dict[str, float] = {}
        for bar in rows:
            if not isinstance(bar, dict):
                continue
            d = str(bar.get("date") or "")[:10]
            c = bar.get("close")
            if d and _is_finite_num(c) and float(c) > 0:
                closes[d] = float(c)
        if closes:
            return closes
    return {}


def build_returns_map_from_hfq(
    decisions: list[dict[str, Any]],
    *,
    hfq_rows: list[dict[str, Any]] | None = None,
    duckdb_fixture: str | Path | None = None,
    index_cache_dir: str | Path | None = None,
    lock_path: str | Path | None = None,
    query_fn: Any = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Compute T+5 returns_map directly from local DuckDB `v_daily_hfq` (or injected fixture).

    Uses back-adjusted (`v_daily_hfq`) close-to-close ratios within a single query snapshot so
    ex-dividend / bonus-share adjustments never cause qfq drift.
    """
    decision_dates: set[str] = set()
    bench_codes: set[str] = set()
    for item in decisions:
        if not isinstance(item, dict):
            continue
        td = str(item.get("trade_date") or "")[:10]
        if not td:
            m = _DATE_PREFIX_RE.match(str(item.get("ts") or ""))
            td = m.group(1) if m else ""
        bc = str(item.get("bench_code") or "").strip()
        if td and bc:
            decision_dates.add(td)
            bench_codes.add(bc)

    if not decision_dates:
        return {}, []

    validated_dates: set[str] = set()
    for d in decision_dates:
        try:
            validated_dates.add(dt.date.fromisoformat(d).isoformat())
        except ValueError:
            continue
    if not validated_dates:
        return {}, []

    min_date = min(validated_dates)
    max_date = (dt.date.fromisoformat(max(validated_dates)) + dt.timedelta(days=20)).isoformat()
    if hfq_rows is not None:
        rows = hfq_rows
    elif duckdb_fixture is not None:
        raw_fx = json.loads(Path(duckdb_fixture).read_text(encoding="utf-8"))
        rows = raw_fx.get("v_daily_hfq", raw_fx) if isinstance(raw_fx, dict) else raw_fx
    else:
        qfn = query_fn or query_hithink_duckdb_json
        sql = (
            "SELECT thscode, CAST(date AS VARCHAR) AS date, close "
            f"FROM v_daily_hfq WHERE date >= DATE '{min_date}' AND date <= DATE '{max_date}' "
            "ORDER BY date, thscode"
        )
        rows = qfn(sql, lock_path=lock_path)

    closes_by_code: dict[str, dict[str, float]] = {}
    all_dates_set: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        code = str(row.get("thscode") or "").strip()
        day = str(row.get("date") or "")[:10]
        close_val = row.get("close")
        if code and day and _is_finite_num(close_val) and float(close_val) > 0:
            closes_by_code.setdefault(code, {})[day] = float(close_val)
            all_dates_set.add(day)

    trading_dates = sorted(all_dates_set)
    date_to_idx = {d: i for i, d in enumerate(trading_dates)}
    idx_cache = Path(index_cache_dir).expanduser() if index_cache_dir else None

    returns_map: dict[str, dict[str, Any]] = {}
    missing_entries: list[dict[str, Any]] = []

    for item in decisions:
        if not isinstance(item, dict):
            continue
        td = str(item.get("trade_date") or "")[:10]
        if not td:
            m = _DATE_PREFIX_RE.match(str(item.get("ts") or ""))
            td = m.group(1) if m else ""
        bc = str(item.get("bench_code") or "").strip()
        if not td or not bc:
            continue
        lookup_key = f"{td}:{bc}"
        if lookup_key in returns_map:
            continue

        start_idx = date_to_idx.get(td)
        if start_idx is None or start_idx + 5 >= len(trading_dates):
            returns_map[lookup_key] = {"t_plus_5_complete": False}
            continue

        t5_date = trading_dates[start_idx + 5]
        t1_date = trading_dates[start_idx + 1]

        # Compute All-A median T+5 and T+1 returns from v_daily_hfq.
        all_a_t5: list[float] = []
        all_a_t1: list[float] = []
        for c_map in closes_by_code.values():
            c0 = c_map.get(td)
            if c0 is None or c0 <= 0:
                continue
            c5 = c_map.get(t5_date)
            if c5 is not None:
                all_a_t5.append((c5 / c0 - 1.0) * 100.0)
            c1 = c_map.get(t1_date)
            if c1 is not None:
                all_a_t1.append((c1 / c0 - 1.0) * 100.0)

        bench_series = closes_by_code.get(bc)
        if bench_series is None:
            bench_series = _load_index_cache_closes(idx_cache, bc)

        if not bench_series or td not in bench_series or t5_date not in bench_series:
            miss_reason = "index_history_not_cached" if _is_index_code(bc) else "symbol_history_missing"
            missing_entries.append({
                "key": lookup_key,
                "missing_reason": miss_reason,
            })
            returns_map[lookup_key] = {
                "t_plus_5_complete": False,
                "missing_reason": miss_reason,
                "next_day_all_a_median_pct": round(statistics.median(all_a_t1), 6) if all_a_t1 else None,
            }
            continue

        bench_t5_pct = round((bench_series[t5_date] / bench_series[td] - 1.0) * 100.0, 6)
        all_a_med_t5 = round(statistics.median(all_a_t5), 6) if all_a_t5 else None
        next_day_med = round(statistics.median(all_a_t1), 6) if all_a_t1 else None
        returns_map[lookup_key] = {
            "t_plus_5_complete": all_a_med_t5 is not None,
            "bench_t5_return_pct": bench_t5_pct,
            "all_a_median_t5_return_pct": all_a_med_t5,
            "next_day_all_a_median_pct": next_day_med,
            "price_source": "v_daily_hfq",
        }

    return returns_map, missing_entries

def run_monthly_backtest(
    decisions: list[dict[str, Any]],
    returns_map: dict[str, dict[str, Any]],
    *,
    min_sample: int = MIN_BACKTEST_SAMPLE,
) -> dict[str, Any]:
    """Compute T+5 excess returns & red-light next-day realization only when N >= 10."""
    excess_returns: list[float] = []
    red_next_day_hits = 0
    red_next_day_total = 0
    seen_keys: set[str] = set()

    for item in decisions:
        if not isinstance(item, dict):
            continue
        trade_date = str(item.get("trade_date") or "").strip()
        if not trade_date:
            ts_str = str(item.get("ts") or "")
            m = _DATE_PREFIX_RE.match(ts_str)
            trade_date = m.group(1) if m else ""
        bench_code = str(item.get("bench_code") or "").strip()
        if not trade_date or not bench_code:
            continue

        lookup_key = f"{trade_date}:{bench_code}"
        if lookup_key in seen_keys:
            continue
        seen_keys.add(lookup_key)

        ret_entry = returns_map.get(lookup_key)
        if not isinstance(ret_entry, dict):
            continue

        regime = str(item.get("regime") or "").lower()
        next_day_med = ret_entry.get("next_day_all_a_median_pct")
        if ("red" in regime or "红" in regime) and _is_finite_num(next_day_med):
            red_next_day_total += 1
            if float(next_day_med) < 0:
                red_next_day_hits += 1

        if ret_entry.get("t_plus_5_complete") is False:
            continue

        bench_ret = ret_entry.get("bench_t5_return_pct")
        all_a_median = ret_entry.get("all_a_median_t5_return_pct")
        if _is_finite_num(bench_ret) and _is_finite_num(all_a_median):
            excess_returns.append(float(bench_ret) - float(all_a_median))

    sample_n = len(excess_returns)
    if sample_n < min_sample:
        return {
            "status": "insufficient_sample",
            "n": sample_n,
            "required": min_sample,
        }

    mean_excess = round(statistics.fmean(excess_returns), 4)
    median_excess = round(statistics.median(excess_returns), 4)
    red_realization_rate = (
        round(red_next_day_hits / red_next_day_total, 4)
        if red_next_day_total > 0
        else None
    )

    return {
        "status": "ok",
        "n": sample_n,
        "required": min_sample,
        "mean_excess_return_pct": mean_excess,
        "median_excess_return_pct": median_excess,
        "red_light_next_day_samples": red_next_day_total,
        "red_light_next_day_realization_rate": red_realization_rate,
    }


def _load_decisions_input(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        parsed = json.loads(text)
        return parsed if isinstance(parsed, list) else []
    records: list[dict[str, Any]] = []
    for line in text.splitlines():
        if line.strip():
            obj = json.loads(line)
            if isinstance(obj, dict):
                records.append(obj)
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Minimal dual-cadence flywheel recorder & auditor")
    sub = parser.add_subparsers(dest="command", required=True)

    p_rec = sub.add_parser("record-decision", help="Record an actionable or regime-change decision")
    p_rec.add_argument("--input", default=None, help="JSON decision file (default stdin)")
    p_rec.add_argument("--runtime-dir", default=None)

    p_wk = sub.add_parser("weekly-audit", help="Run weekly engineering reliability & discipline fact audit")
    p_wk.add_argument("--runtime-dir", default=None)
    p_wk.add_argument("--days", type=int, default=5)
    p_wk.add_argument("--expected-slots-per-day", type=int, default=4)
    p_wk.add_argument("--portfolio-db", default=None)
    p_wk.add_argument("--manual-interventions", type=int, default=None)
    p_wk.add_argument("--format", choices=("markdown", "json"), default="markdown")

    p_mo = sub.add_parser("monthly-backtest", help="Run T+5 backtest with N>=10 minimum sample gate")
    p_mo.add_argument("--decisions", required=True, help="JSON or JSONL file of decision records")
    p_mo.add_argument("--returns", default=None, help="Optional JSON mapping of date:bench_code -> return metrics (if omitted, queries local DuckDB v_daily_hfq)")
    p_mo.add_argument("--duckdb-fixture", default=None, help="Optional offline JSON fixture for v_daily_hfq rows")
    p_mo.add_argument("--index-cache-dir", default=None, help="Optional offline index daily history cache dir")

    args = parser.parse_args(argv)
    try:
        if args.command == "record-decision":
            raw = (
                json.loads(Path(args.input).read_text(encoding="utf-8"))
                if args.input
                else json.load(sys.stdin)
            )
            res = record_decision(raw, runtime_dir=args.runtime_dir)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == "weekly-audit":
            report = run_weekly_audit(
                runtime_dir=args.runtime_dir,
                days=args.days,
                expected_slots_per_day=args.expected_slots_per_day,
                portfolio_db=args.portfolio_db,
                manual_interventions=args.manual_interventions,
            )
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print(render_weekly_audit_markdown(report), end="")
            return 2 if report["hard_red_light"] else 0
        decisions = _load_decisions_input(Path(args.decisions))
        if args.returns:
            returns_map = json.loads(Path(args.returns).read_text(encoding="utf-8"))
            res = run_monthly_backtest(decisions, returns_map)
        else:
            returns_map, missing = build_returns_map_from_hfq(
                decisions,
                duckdb_fixture=args.duckdb_fixture,
                index_cache_dir=args.index_cache_dir,
            )
            res = run_monthly_backtest(decisions, returns_map)
            res["price_source"] = "v_daily_hfq"
            if missing:
                res["missing_benchmarks"] = missing
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
