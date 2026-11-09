#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
LOG_DIR="${FINAGENT_LOG_DIR:-$ROOT_DIR/logs}"
REPORTS_DIR="${FINAGENT_REPORTS_DIR:-$ROOT_DIR/scripts/v3/reports}"
DB_PATH="${FINAGENT_DB_PATH:-$ROOT_DIR/scripts/v3/data/finagent_monitor_v3.db}"

LOG_RETENTION_DAYS="${FINAGENT_LOG_RETENTION_DAYS:-14}"
REPORT_RETENTION_DAYS="${FINAGENT_REPORT_RETENTION_DAYS:-14}"
ACCEPTANCE_RETENTION_DAYS="${FINAGENT_ACCEPTANCE_RETENTION_DAYS:-30}"

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
fi

print_delete() {
  local path="$1"
  if (( DRY_RUN == 1 )); then
    echo "[DRY-RUN] delete $path"
  else
    rm -f "$path"
    echo "[DELETE] $path"
  fi
}

cleanup_dir_by_age() {
  local target_dir="$1"
  local pattern="$2"
  local days="$3"
  if [[ ! -d "$target_dir" ]]; then
    return 0
  fi
  while IFS= read -r file; do
    [[ -z "$file" ]] && continue
    print_delete "$file"
  done < <(find "$target_dir" -type f -name "$pattern" -mtime "+$days" 2>/dev/null)
}

echo "[INFO] retention cleanup start dry_run=$DRY_RUN"
cleanup_dir_by_age "$LOG_DIR" "*.log" "$LOG_RETENTION_DAYS"
cleanup_dir_by_age "$REPORTS_DIR" "FinAgent-v3-*.md" "$REPORT_RETENTION_DAYS"
cleanup_dir_by_age "$REPORTS_DIR/acceptance" "acceptance-*.md" "$ACCEPTANCE_RETENTION_DAYS"
cleanup_dir_by_age "$REPORTS_DIR/acceptance" "acceptance-*.json" "$ACCEPTANCE_RETENTION_DAYS"

if [[ -f "$DB_PATH" ]]; then
  if (( DRY_RUN == 1 )); then
    echo "[DRY-RUN] sqlite VACUUM on $DB_PATH"
  else
    python3 - "$DB_PATH" <<'PY'
import sqlite3
import sys

db_path = sys.argv[1]
conn = sqlite3.connect(db_path)
try:
    conn.execute("VACUUM")
finally:
    conn.close()
print(f"[INFO] sqlite vacuum complete: {db_path}")
PY
  fi
else
  echo "[WARN] db not found: $DB_PATH"
fi

echo "[OK] retention cleanup done"
