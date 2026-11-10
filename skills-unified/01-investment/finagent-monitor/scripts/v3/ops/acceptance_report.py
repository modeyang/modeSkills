#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

V3_DIR = Path(__file__).resolve().parents[1]
if str(V3_DIR) not in sys.path:
    sys.path.insert(0, str(V3_DIR))

from finagent_monitor_v3.config import (
    DEFAULT_DATA_DIR,
    PipelineConfig,
    ensure_private_data_dir,
)

UTC = timezone.utc


@dataclass(slots=True)
class ReportArtifacts:
    markdown_path: Path
    json_path: Path
    payload: dict[str, Any]


def parse_args() -> argparse.Namespace:
    config = PipelineConfig.from_env()
    default_db = config.db_path
    default_reports_dir = config.report_dir
    default_output_dir = default_reports_dir / "acceptance"
    if DEFAULT_DATA_DIR in default_output_dir.parents:
        ensure_private_data_dir()

    parser = argparse.ArgumentParser(
        description="Generate FinAgent v3 acceptance report (Markdown + JSON)."
    )
    parser.add_argument("--db-path", type=Path, default=default_db)
    parser.add_argument("--reports-dir", type=Path, default=default_reports_dir)
    parser.add_argument("--output-dir", type=Path, default=default_output_dir)
    parser.add_argument("--window-hours", type=int, default=72)
    parser.add_argument("--min-score", type=float, default=60.0)
    return parser.parse_args()


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _safe_json_loads(value: Any, fallback: Any) -> Any:
    if value in (None, ""):
        return fallback
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return fallback
    return parsed


def _safe_query(conn: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> list[sqlite3.Row]:
    try:
        return conn.execute(sql, params).fetchall()
    except sqlite3.DatabaseError:
        return []


def _compute_run_stability(conn: sqlite3.Connection, cutoff_iso: str) -> dict[str, Any]:
    rows = _safe_query(
        conn,
        """
        SELECT id, source, started_at, ended_at, status, error_text
        FROM ingestion_runs
        WHERE started_at >= ?
        ORDER BY id DESC
        """,
        (cutoff_iso,),
    )
    total = len(rows)
    success = sum(1 for row in rows if str(row["status"] or "") == "success")
    failed = total - success
    success_rate = round((success / total) if total else 0.0, 4)

    latest = rows[0] if rows else None
    return {
        "total_runs": total,
        "success_runs": success,
        "failed_runs": failed,
        "success_rate": success_rate,
        "latest_run": {
            "id": int(latest["id"]) if latest else None,
            "source": str(latest["source"]) if latest else None,
            "status": str(latest["status"]) if latest else None,
            "started_at": str(latest["started_at"]) if latest else None,
            "ended_at": str(latest["ended_at"]) if latest else None,
            "error_text": str(latest["error_text"] or "")[:200] if latest else None,
        },
    }


def _compute_cross_source_merge(conn: sqlite3.Connection, cutoff_iso: str) -> dict[str, Any]:
    total_rows = _safe_query(
        conn,
        """
        SELECT COUNT(DISTINCT fs.event_key) AS total_events
        FROM fact_signals fs
        WHERE fs.generated_at >= ?
        """,
        (cutoff_iso,),
    )
    merged_rows = _safe_query(
        conn,
        """
        SELECT COUNT(*) AS merged_events
        FROM (
          SELECT fs.event_key
          FROM fact_signals fs
          JOIN raw_events r ON r.id = fs.raw_event_id
          WHERE fs.generated_at >= ?
          GROUP BY fs.event_key
          HAVING COUNT(DISTINCT r.source) >= 2
        ) t
        """,
        (cutoff_iso,),
    )
    total_events = int(total_rows[0]["total_events"]) if total_rows else 0
    merged_events = int(merged_rows[0]["merged_events"]) if merged_rows else 0
    ratio = round((merged_events / total_events), 4) if total_events else 0.0
    return {
        "total_events": total_events,
        "cross_source_merged_events": merged_events,
        "cross_source_merge_ratio": ratio,
    }


def _compute_false_positive_proxy(
    conn: sqlite3.Connection, cutoff_iso: str, min_score: float
) -> dict[str, Any]:
    rows = _safe_query(
        conn,
        """
        SELECT fs.id, fs.score, fs.tags_json, fs.evidence_json, ce.link_meta_json
        FROM fact_signals fs
        LEFT JOIN content_enrichments ce ON ce.raw_event_id = fs.raw_event_id
        WHERE fs.generated_at >= ? AND fs.score >= ?
        """,
        (cutoff_iso, min_score),
    )

    suspected = 0
    total = 0
    for row in rows:
        total += 1
        evidence = _safe_json_loads(row["evidence_json"], {})
        link_meta = _safe_json_loads(row["link_meta_json"], [])
        tags = _safe_json_loads(row["tags_json"], [])

        portfolio = evidence.get("portfolio") if isinstance(evidence, dict) else {}
        if not isinstance(portfolio, dict):
            portfolio = {}
        relevance = float(portfolio.get("relevance_score") or 0.0)
        inferred_tickers = portfolio.get("inferred_tickers") or []
        inferred_ticker_count = len(inferred_tickers) if isinstance(inferred_tickers, list) else 0

        has_low_quality_link = any(
            isinstance(item, dict) and bool(item.get("low_quality_summary"))
            for item in (link_meta if isinstance(link_meta, list) else [])
        )
        tag_count = len(tags) if isinstance(tags, list) else 0

        # 4A proxy: high-score items with weak portfolio signal + low-quality links + no tags.
        if has_low_quality_link and relevance < 0.30 and inferred_ticker_count == 0 and tag_count == 0:
            suspected += 1

    suspect_rate = round((suspected / total), 4) if total else 0.0
    return {
        "high_score_signals": total,
        "suspected_false_positives": suspected,
        "suspected_false_positive_rate": suspect_rate,
        "definition": (
            "high-score signal with low_quality_summary links, portfolio relevance < 0.30, "
            "no inferred ticker and no tag"
        ),
    }


def _compute_feedback_score_effect(conn: sqlite3.Connection, cutoff_iso: str) -> dict[str, Any]:
    rows = _safe_query(
        conn,
        """
        SELECT f.label, fs.score, fs.evidence_json
        FROM feedback f
        JOIN fact_signals fs ON fs.id = f.signal_id
        WHERE f.created_at >= ?
        """,
        (cutoff_iso,),
    )

    by_label: dict[str, list[float]] = {}
    adjusted_signals = 0

    for row in rows:
        label = str(row["label"] or "unknown")
        score = float(row["score"] or 0.0)
        by_label.setdefault(label, []).append(score)

        evidence = _safe_json_loads(row["evidence_json"], {})
        multiplier = 1.0
        if isinstance(evidence, dict):
            try:
                multiplier = float(evidence.get("feedback_multiplier", 1.0))
            except (TypeError, ValueError):
                multiplier = 1.0
        if abs(multiplier - 1.0) > 1e-6:
            adjusted_signals += 1

    averages = {
        label: round(sum(values) / len(values), 3) for label, values in by_label.items() if values
    }
    useful_avg = averages.get("useful")
    useless_avg = averages.get("useless")
    spread = round((useful_avg - useless_avg), 3) if useful_avg is not None and useless_avg is not None else None

    total = len(rows)
    adjusted_ratio = round((adjusted_signals / total), 4) if total else 0.0
    return {
        "feedback_rows": total,
        "avg_score_by_label": averages,
        "useful_minus_useless_score_spread": spread,
        "signals_with_non_default_feedback_multiplier": adjusted_signals,
        "non_default_feedback_multiplier_ratio": adjusted_ratio,
    }


def _compute_related_section_check(reports_dir: Path) -> dict[str, Any]:
    report_candidates = sorted(
        reports_dir.glob("FinAgent-v3-intraday-*.md"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not report_candidates:
        report_candidates = sorted(
            reports_dir.glob("FinAgent-v3-premarket-*.md"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )

    latest_report = report_candidates[0] if report_candidates else None
    if latest_report is None:
        return {
            "latest_report": None,
            "has_related_section": False,
            "has_action_keywords": False,
            "action_keywords_found": [],
        }

    text = latest_report.read_text(encoding="utf-8", errors="ignore")
    has_related_section = "与我有关" in text
    keywords = ["风险", "机会", "观察"]
    found = [kw for kw in keywords if kw in text]
    return {
        "latest_report": str(latest_report),
        "has_related_section": has_related_section,
        "has_action_keywords": len(found) > 0,
        "action_keywords_found": found,
    }


def _build_readiness(payload: dict[str, Any]) -> dict[str, Any]:
    run_stability = payload["metrics"]["phase6_run_stability"]
    related = payload["metrics"]["phase5_related_section_check"]

    checks = {
        "runs_success_rate_ge_0_90": bool(run_stability["success_rate"] >= 0.90 and run_stability["total_runs"] > 0),
        "latest_report_has_related_section": bool(related["has_related_section"]),
        "latest_report_has_action_keywords": bool(related["has_action_keywords"]),
    }
    passed = sum(1 for ok in checks.values() if ok)
    total = len(checks)
    status = "pass" if passed == total else ("warn" if passed >= 1 else "fail")
    return {
        "status": status,
        "passed_checks": passed,
        "total_checks": total,
        "checks": checks,
    }


def build_report(db_path: Path, reports_dir: Path, output_dir: Path, window_hours: int, min_score: float) -> ReportArtifacts:
    now = _now_utc()
    cutoff = now - timedelta(hours=window_hours)
    cutoff_iso = _iso(cutoff)
    now_iso = _iso(now)

    if not db_path.exists():
        raise FileNotFoundError(f"db not found: {db_path}")

    conn = _connect(db_path)
    try:
        metrics = {
            "phase4a_false_positive_proxy": _compute_false_positive_proxy(conn, cutoff_iso, min_score),
            "phase4b_feedback_score_effect": _compute_feedback_score_effect(conn, cutoff_iso),
            "phase4c_cross_source_merge": _compute_cross_source_merge(conn, cutoff_iso),
            "phase5_related_section_check": _compute_related_section_check(reports_dir),
            "phase6_run_stability": _compute_run_stability(conn, cutoff_iso),
        }
    finally:
        conn.close()

    payload = {
        "generated_at": now_iso,
        "window_hours": window_hours,
        "window_start": cutoff_iso,
        "db_path": str(db_path),
        "reports_dir": str(reports_dir),
        "metrics": metrics,
    }
    payload["release_readiness"] = _build_readiness(payload)

    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    json_path = output_dir / f"acceptance-{stamp}.json"
    md_path = output_dir / f"acceptance-{stamp}.md"

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown(payload), encoding="utf-8")

    return ReportArtifacts(markdown_path=md_path, json_path=json_path, payload=payload)


def _render_markdown(payload: dict[str, Any]) -> str:
    m = payload["metrics"]
    readiness = payload["release_readiness"]

    p4a = m["phase4a_false_positive_proxy"]
    p4b = m["phase4b_feedback_score_effect"]
    p4c = m["phase4c_cross_source_merge"]
    p5 = m["phase5_related_section_check"]
    p6 = m["phase6_run_stability"]

    lines = [
        "# FinAgent v3 上线验收报告",
        "",
        f"- 生成时间(UTC): {payload['generated_at']}",
        f"- 验收窗口: 最近 {payload['window_hours']} 小时（起点 {payload['window_start']}）",
        f"- 数据库: `{payload['db_path']}`",
        f"- 报告目录: `{payload['reports_dir']}`",
        "",
        "## 总体就绪度",
        "",
        f"- 状态: **{readiness['status'].upper()}** ({readiness['passed_checks']}/{readiness['total_checks']} checks passed)",
        "",
    ]
    for name, ok in readiness["checks"].items():
        lines.append(f"- {'✅' if ok else '⚠️'} {name}")

    lines.extend(
        [
            "",
            "## Phase-4A 误报代理指标",
            "",
            f"- 高分信号数: {p4a['high_score_signals']}",
            f"- 疑似误报数: {p4a['suspected_false_positives']}",
            f"- 疑似误报率: {p4a['suspected_false_positive_rate']}",
            f"- 代理定义: {p4a['definition']}",
            "",
            "## Phase-4B 反馈驱动评分变化",
            "",
            f"- feedback 样本数: {p4b['feedback_rows']}",
            f"- label 均分: {json.dumps(p4b['avg_score_by_label'], ensure_ascii=False)}",
            f"- useful-useless 分差: {p4b['useful_minus_useless_score_spread']}",
            (
                "- 非默认 feedback_multiplier 信号占比: "
                f"{p4b['signals_with_non_default_feedback_multiplier']}/{p4b['feedback_rows']} "
                f"({p4b['non_default_feedback_multiplier_ratio']})"
            ),
            "",
            "## Phase-4C 跨源事件合并",
            "",
            f"- 事件总数: {p4c['total_events']}",
            f"- 跨源合并事件数: {p4c['cross_source_merged_events']}",
            f"- 跨源合并率: {p4c['cross_source_merge_ratio']}",
            "",
            "## Phase-5 报告“与我有关”检查",
            "",
            f"- 最新报告: {p5['latest_report'] or 'N/A'}",
            f"- 包含“与我有关”区块: {p5['has_related_section']}",
            f"- 包含动作关键词: {p5['has_action_keywords']}",
            f"- 命中关键词: {', '.join(p5['action_keywords_found']) if p5['action_keywords_found'] else 'N/A'}",
            "",
            "## Phase-6 运行稳定性",
            "",
            f"- 运行总数: {p6['total_runs']}",
            f"- 成功/失败: {p6['success_runs']}/{p6['failed_runs']}",
            f"- 成功率: {p6['success_rate']}",
            f"- 最新运行: {json.dumps(p6['latest_run'], ensure_ascii=False)}",
            "",
        ]
    )
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    artifacts = build_report(
        db_path=args.db_path.expanduser(),
        reports_dir=args.reports_dir.expanduser(),
        output_dir=args.output_dir.expanduser(),
        window_hours=max(1, int(args.window_hours)),
        min_score=float(args.min_score),
    )
    print("Acceptance report generated:")
    print(f"- markdown: {artifacts.markdown_path}")
    print(f"- json: {artifacts.json_path}")
    print(f"- readiness: {artifacts.payload['release_readiness']['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

