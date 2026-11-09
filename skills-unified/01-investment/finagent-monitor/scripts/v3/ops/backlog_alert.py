#!/usr/bin/env python3
"""Check pipeline backlog and DLQ health, emit alert if threshold exceeded.

Usage:
    python3 ops/backlog_alert.py [--db PATH] [--threshold N]

Exit codes:
    0 = healthy
    1 = alert (backlog > threshold or DLQ exhausted > 5)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finagent_monitor_v3.config import PipelineConfig
from finagent_monitor_v3.storage import Repository


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline backlog health check")
    parser.add_argument("--db", type=Path, default=PipelineConfig.from_env().db_path)
    parser.add_argument("--threshold", type=int, default=100)
    parser.add_argument("--json", action="store_true", help="Output JSON")
    args = parser.parse_args()

    repo = Repository(args.db)
    repo.init_schema()

    backlog = repo.get_backlog_stats()
    dlq = repo.count_dlq()
    last_runs = repo.fetch_last_runs(limit=3)

    # Determine alert status
    alerts = []
    if backlog["backlog"] > args.threshold:
        alerts.append(f"backlog={backlog['backlog']} (threshold={args.threshold})")
    if dlq.get("exhausted", 0) > 5:
        alerts.append(f"dlq_exhausted={dlq['exhausted']}")
    if last_runs and last_runs[0].get("status") == "failed":
        alerts.append(f"last_run_failed: {last_runs[0].get('error_text', 'unknown')}")

    report = {
        "backlog": backlog,
        "dlq": dlq,
        "last_runs": [
            {"id": r["id"], "source": r["source"], "status": r["status"], "fetched": r["fetched_count"]}
            for r in last_runs
        ],
        "alerts": alerts,
        "healthy": len(alerts) == 0,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "HEALTHY" if report["healthy"] else "ALERT"
        print(f"[{status}] raw_events={backlog['raw_events']} signals={backlog['fact_signals']} backlog={backlog['backlog']}")
        print(f"  DLQ: pending={dlq['pending']} resolved={dlq['resolved']} exhausted={dlq['exhausted']}")
        for r in last_runs:
            print(f"  Run#{r['id']}: {r['source']} {r['status']} fetched={r['fetched_count']}")
        if alerts:
            print(f"  ALERTS: {'; '.join(alerts)}")

    repo.close()
    sys.exit(0 if report["healthy"] else 1)


if __name__ == "__main__":
    main()
