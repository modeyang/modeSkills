#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
V3_DIR="${SCRIPT_DIR}/v3"
DB_PATH="$FINAGENT_DB_PATH"
WINDOW_HOURS="${FINAGENT_HEALTH_WINDOW_HOURS:-24}"

if [[ ! -f "$DB_PATH" ]]; then
  echo "HEARTBEAT_WARN: db_missing path=${DB_PATH}"
  exit 1
fi

python3 - "$DB_PATH" "$WINDOW_HOURS" <<'PY'
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

if len(sys.argv) < 3:
    print("HEARTBEAT_WARN: bad_args")
    raise SystemExit(1)

db_path = sys.argv[1]
window_hours = int(sys.argv[2])
cutoff = (datetime.now(timezone.utc) - timedelta(hours=window_hours)).isoformat(timespec="seconds")

conn = sqlite3.connect(db_path)
conn.row_factory = sqlite3.Row
try:
    rows = conn.execute(
        """
        SELECT id, source, started_at, ended_at, status, error_text
        FROM ingestion_runs
        WHERE started_at >= ?
        ORDER BY id DESC
        """,
        (cutoff,),
    ).fetchall()
except sqlite3.DatabaseError as exc:
    print(f"HEARTBEAT_WARN: db_error {exc}")
    raise SystemExit(1)
finally:
    conn.close()

if not rows:
    print(f"HEARTBEAT_WARN: no_runs_in_last_{window_hours}h")
    raise SystemExit(1)

total = len(rows)
failed = sum(1 for r in rows if str(r["status"] or "") != "success")
last = rows[0]
last_status = str(last["status"] or "")

if failed > max(1, total // 2):
    print(
        f"HEARTBEAT_WARN: high_failure_ratio failed={failed} total={total} "
        f"last_run=#{last['id']} status={last_status}"
    )
    raise SystemExit(1)

if last_status != "success":
    print(
        f"HEARTBEAT_WARN: latest_run_failed id={last['id']} source={last['source']} "
        f"error={str(last['error_text'] or '')[:120]}"
    )
    raise SystemExit(1)

print(f"HEARTBEAT_OK runs={total} failed={failed} latest_run=#{last['id']} source={last['source']}")
PY

if [[ "${FINAGENT_CONTENT_AUDIT_HEALTH:-true}" == "true" ]]; then
  python3 "$V3_DIR/ops/content_audit.py" health --db "$DB_PATH" >/dev/null
fi
