#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    data_dir = Path.home() / ".finagent"
    obs_dir = Path(os.getenv("FINAGENT_OBS_LOG_DIR", str(data_dir / "logs" / "observation"))).expanduser()
    reports_dir = os.getenv("FINAGENT_REPORT_DIR", os.getenv("FINAGENT_REPORTS_DIR", str(data_dir / "reports")))
    out_dir = Path(reports_dir).expanduser() / "acceptance"
    parser = argparse.ArgumentParser(description="Summarize 72h observation logs")
    parser.add_argument("--log-file", type=Path, default=None, help="JSONL from observe_72h.sh")
    parser.add_argument("--obs-dir", type=Path, default=obs_dir)
    parser.add_argument("--output-dir", type=Path, default=out_dir)
    parser.add_argument("--min-success-rate", type=float, default=0.90)
    parser.add_argument("--min-cross-source-merge-rate", type=float, default=0.01)
    parser.add_argument("--max-suspected-fp-rate", type=float, default=0.25)
    parser.add_argument("--require-related-section", action="store_true", default=True)
    parser.add_argument("--no-require-related-section", action="store_true")
    return parser.parse_args()


def _load_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _pick_log_file(args: argparse.Namespace) -> Path:
    if args.log_file:
        return args.log_file
    candidates = sorted(args.obs_dir.glob("observe-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise FileNotFoundError(f"no observation logs found in {args.obs_dir}")
    return candidates[0]


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def _safe_bool(value: Any) -> bool:
    return bool(value)


def summarize(log_file: Path, args: argparse.Namespace) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for line in log_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    total_rounds = len(rows)
    failed_rounds = sum(1 for r in rows if str(r.get("round_status", "")).lower() == "fail")
    health_failures = sum(1 for r in rows if int(r.get("health_exit", 1)) != 0)
    accept_failures = sum(1 for r in rows if int(r.get("accept_exit", 1)) != 0)

    success_rates: list[float] = []
    merge_rates: list[float] = []
    fp_rates: list[float] = []
    related_hits = 0

    for row in rows:
        path = Path(str(row.get("accept_json_path") or ""))
        if not path.exists():
            continue
        payload = _load_json(path)
        metrics = payload.get("metrics", {}) if isinstance(payload, dict) else {}

        run_stability = metrics.get("phase6_run_stability", {}) if isinstance(metrics, dict) else {}
        cross_source = metrics.get("phase4c_cross_source_merge", {}) if isinstance(metrics, dict) else {}
        fp_proxy = metrics.get("phase4a_false_positive_proxy", {}) if isinstance(metrics, dict) else {}
        related_check = metrics.get("phase5_related_section_check", {}) if isinstance(metrics, dict) else {}

        success_rates.append(_safe_float(run_stability.get("success_rate"), 0.0))
        merge_rates.append(_safe_float(cross_source.get("cross_source_merge_ratio"), 0.0))
        fp_rates.append(_safe_float(fp_proxy.get("suspected_false_positive_rate"), 1.0))
        if _safe_bool(related_check.get("has_related_section")):
            related_hits += 1

    avg_success = sum(success_rates) / len(success_rates) if success_rates else 0.0
    avg_merge = sum(merge_rates) / len(merge_rates) if merge_rates else 0.0
    avg_fp = sum(fp_rates) / len(fp_rates) if fp_rates else 1.0
    related_ratio = related_hits / len(success_rates) if success_rates else 0.0

    require_related = args.require_related_section and not args.no_require_related_section
    checks = {
        "run_success_rate": avg_success >= args.min_success_rate,
        "cross_source_merge_rate": avg_merge >= args.min_cross_source_merge_rate,
        "suspected_false_positive_rate": avg_fp <= args.max_suspected_fp_rate,
        "related_section_presence": (related_ratio > 0.0) if require_related else True,
    }
    passed = sum(1 for ok in checks.values() if ok)
    total = len(checks)
    status = "pass" if passed == total else ("warn" if passed >= 2 else "fail")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_log_file": str(log_file),
        "observation": {
            "rounds": total_rounds,
            "failed_rounds": failed_rounds,
            "health_failures": health_failures,
            "acceptance_failures": accept_failures,
        },
        "metrics_aggregate": {
            "avg_run_success_rate": round(avg_success, 4),
            "avg_cross_source_merge_rate": round(avg_merge, 4),
            "avg_suspected_false_positive_rate": round(avg_fp, 4),
            "related_section_presence_ratio": round(related_ratio, 4),
        },
        "thresholds": {
            "min_success_rate": args.min_success_rate,
            "min_cross_source_merge_rate": args.min_cross_source_merge_rate,
            "max_suspected_fp_rate": args.max_suspected_fp_rate,
            "require_related_section": require_related,
        },
        "checks": checks,
        "status": status,
    }


def write_outputs(summary: dict[str, Any], output_dir: Path) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    json_path = output_dir / f"observation-summary-{ts}.json"
    md_path = output_dir / f"observation-summary-{ts}.md"

    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    checks = summary.get("checks", {})
    agg = summary.get("metrics_aggregate", {})
    obs = summary.get("observation", {})
    threshold = summary.get("thresholds", {})

    lines = [
        "# 72h Observation Summary",
        "",
        f"- Generated at (UTC): {summary.get('generated_at')}",
        f"- Input log: `{summary.get('input_log_file')}`",
        f"- Final status: **{summary.get('status')}**",
        "",
        "## Observation",
        f"- Rounds: {obs.get('rounds', 0)}",
        f"- Failed rounds: {obs.get('failed_rounds', 0)}",
        f"- Health failures: {obs.get('health_failures', 0)}",
        f"- Acceptance failures: {obs.get('acceptance_failures', 0)}",
        "",
        "## Aggregated Metrics",
        f"- Avg run success rate: {agg.get('avg_run_success_rate', 0)}",
        f"- Avg cross-source merge rate: {agg.get('avg_cross_source_merge_rate', 0)}",
        f"- Avg suspected false positive rate: {agg.get('avg_suspected_false_positive_rate', 0)}",
        f"- Related section presence ratio: {agg.get('related_section_presence_ratio', 0)}",
        "",
        "## Thresholds",
        f"- Min success rate: {threshold.get('min_success_rate')}",
        f"- Min cross-source merge rate: {threshold.get('min_cross_source_merge_rate')}",
        f"- Max suspected false positive rate: {threshold.get('max_suspected_fp_rate')}",
        f"- Require related section: {threshold.get('require_related_section')}",
        "",
        "## Check Results",
        f"- run_success_rate: {checks.get('run_success_rate')}",
        f"- cross_source_merge_rate: {checks.get('cross_source_merge_rate')}",
        f"- suspected_false_positive_rate: {checks.get('suspected_false_positive_rate')}",
        f"- related_section_presence: {checks.get('related_section_presence')}",
        "",
    ]
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return md_path, json_path


def main() -> int:
    args = parse_args()
    try:
        log_file = _pick_log_file(args)
    except FileNotFoundError as exc:
        print(f"[ERROR] {exc}")
        return 1

    summary = summarize(log_file, args)
    md_path, json_path = write_outputs(summary, args.output_dir)
    print("Observation summary generated:")
    print(f"- markdown: {md_path}")
    print(f"- json: {json_path}")
    print(f"- status: {summary.get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

