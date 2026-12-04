"""Report generators for harness operations."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .ledger import HarnessLedger


def daily_report(ledger: HarnessLedger, date_str: Optional[str] = None) -> Dict[str, object]:
    target = date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    runs = [r for r in ledger.list_runs() if (r.get("started_at") or "").startswith(target)]

    by_status: Dict[str, int] = {}
    for run in runs:
        status = run.get("status", "unknown")
        by_status[status] = by_status.get(status, 0) + 1

    success = by_status.get("succeeded", 0)
    total = len(runs)
    success_rate = round(success / total, 4) if total else 0.0

    step_metrics = _build_step_metrics(ledger, [run["run_id"] for run in runs])
    skill_metrics = _build_skill_metrics(ledger, [run["run_id"] for run in runs])

    return {
        "date": target,
        "total_runs": total,
        "status_breakdown": by_status,
        "success_rate": success_rate,
        "step_metrics": step_metrics,
        "skill_metrics": skill_metrics,
    }


def failed_report(ledger: HarnessLedger) -> dict[str, object]:
    failed = [
        run
        for run in ledger.list_runs()
        if run.get("status") in ("failed", "partial_failed", "needs_review")
    ]
    return {"failed_runs": failed, "count": len(failed)}


def save_daily_report(ledger: HarnessLedger, payload: Dict[str, Any]) -> Dict[str, str]:
    stem = f"daily-{payload['date']}"
    return _save_report_files(ledger, stem, payload, _render_daily_markdown(payload))


def save_failed_report(ledger: HarnessLedger, payload: Dict[str, Any]) -> Dict[str, str]:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    stem = f"failed-{stamp}"
    return _save_report_files(ledger, stem, payload, _render_failed_markdown(payload))


def _save_report_files(ledger: HarnessLedger, stem: str, payload: Dict[str, Any], markdown: str) -> Dict[str, str]:
    report_dir = os.path.join(os.path.dirname(ledger.db_path), "reports")
    # pi-lens-ignore: unchecked-throwing-call-python
    os.makedirs(report_dir, exist_ok=True)
    json_path = os.path.join(report_dir, f"{stem}.json")
    md_path = os.path.join(report_dir, f"{stem}.md")
    # pi-lens-ignore: unchecked-throwing-call-python
    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=True, indent=2)
    # pi-lens-ignore: unchecked-throwing-call-python
    with open(md_path, "w", encoding="utf-8") as handle:
        handle.write(markdown)
    return {"json": json_path, "markdown": md_path}


def _build_step_metrics(ledger: HarnessLedger, run_ids: List[str]) -> Dict[str, Dict[str, float]]:
    metrics: Dict[str, Dict[str, float]] = {}
    for run_id in run_ids:
        for row in ledger.list_steps(run_id):
            step = row["step_name"]
            status = row["status"]
            duration_ms = row.get("duration_ms") or 0
            state = metrics.setdefault(
                step,
                {"count": 0.0, "success": 0.0, "skipped": 0.0, "failed": 0.0, "duration_total_ms": 0.0},
            )
            state["count"] += 1
            state["duration_total_ms"] += duration_ms
            if status == "success":
                state["success"] += 1
            elif status == "skipped":
                state["skipped"] += 1
            elif status == "failed":
                state["failed"] += 1
    for step, state in metrics.items():
        count = state["count"] or 1.0
        state["avg_duration_ms"] = round(state["duration_total_ms"] / count, 2)
    return metrics


def _build_skill_metrics(ledger: HarnessLedger, run_ids: List[str]) -> Dict[str, Dict[str, float]]:
    metrics: Dict[str, Dict[str, float]] = {}
    for run_id in run_ids:
        for row in ledger.list_skill_invocations(run_id):
            skill = row["skill_name"]
            status = row["status"]
            duration_ms = row.get("duration_ms") or 0
            state = metrics.setdefault(
                skill,
                {"count": 0.0, "success": 0.0, "failed": 0.0, "skipped": 0.0, "duration_total_ms": 0.0},
            )
            state["count"] += 1
            state["duration_total_ms"] += duration_ms
            if status == "success":
                state["success"] += 1
            elif status == "failed":
                state["failed"] += 1
            elif status == "skipped":
                state["skipped"] += 1
    for _, state in metrics.items():
        count = state["count"] or 1.0
        state["avg_duration_ms"] = round(state["duration_total_ms"] / count, 2)
        state["success_rate"] = round(state["success"] / count, 4)
    return metrics


def _render_daily_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        f"# Daily Harness Report {payload['date']}",
        "",
        "## Run 级指标",
        f"- total_runs: {payload['total_runs']}",
        f"- success_rate: {payload['success_rate']}",
        f"- status_breakdown: {json.dumps(payload['status_breakdown'], ensure_ascii=True)}",
        "",
        "## Step 级指标",
    ]
    step_metrics = payload.get("step_metrics", {})
    if not step_metrics:
        lines.append("- no step data")
    else:
        for step, stat in sorted(step_metrics.items()):
            lines.append(
                f"- {step}: count={int(stat['count'])}, success={int(stat['success'])}, skipped={int(stat['skipped'])}, failed={int(stat['failed'])}, avg_duration_ms={stat['avg_duration_ms']}"
            )
    lines.append("")
    lines.append("## Skill 旁支指标")
    skill_metrics = payload.get("skill_metrics", {})
    if not skill_metrics:
        lines.append("- no skill data")
    else:
        for skill, stat in sorted(skill_metrics.items()):
            lines.append(
                f"- {skill}: count={int(stat['count'])}, success={int(stat['success'])}, failed={int(stat['failed'])}, skipped={int(stat['skipped'])}, success_rate={stat['success_rate']}, avg_duration_ms={stat['avg_duration_ms']}"
            )
    lines.append("")
    return "\n".join(lines)


def _render_failed_markdown(payload: Dict[str, Any]) -> str:
    lines = [
        "# Failed Runs Report",
        "",
        f"- count: {payload['count']}",
    ]
    for run in payload.get("failed_runs", []):
        lines.append(
            f"- {run.get('run_id')}: status={run.get('status')}, current_step={run.get('current_step')}, error={run.get('error_message')}"
        )
    lines.append("")
    return "\n".join(lines)
