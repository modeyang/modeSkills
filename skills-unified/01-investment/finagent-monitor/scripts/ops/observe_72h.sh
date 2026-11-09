#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

DURATION_HOURS=72
INTERVAL_MINUTES=60
DB_PATH="${FINAGENT_DB_PATH:-$ROOT_DIR/scripts/v3/data/finagent_monitor_v3.db}"
REPORTS_DIR="${FINAGENT_REPORTS_DIR:-$ROOT_DIR/scripts/v3/reports}"
OBS_LOG_DIR="${FINAGENT_OBS_LOG_DIR:-$ROOT_DIR/logs/observation}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --duration-hours)
      DURATION_HOURS="${2:-}"
      shift 2
      ;;
    --interval-minutes)
      INTERVAL_MINUTES="${2:-}"
      shift 2
      ;;
    *)
      echo "Usage: $0 [--duration-hours N] [--interval-minutes N]" >&2
      exit 2
      ;;
  esac
done

if ! [[ "$DURATION_HOURS" =~ ^[0-9]+$ ]] || ! [[ "$INTERVAL_MINUTES" =~ ^[0-9]+$ ]]; then
  echo "[ERROR] duration-hours and interval-minutes must be non-negative integers" >&2
  exit 2
fi
if (( INTERVAL_MINUTES <= 0 )); then
  echo "[ERROR] interval-minutes must be > 0" >&2
  exit 2
fi

mkdir -p "$OBS_LOG_DIR"
START_TS="$(date +%Y%m%d-%H%M%S)"
LOG_TXT="$OBS_LOG_DIR/observe-${START_TS}.log"
LOG_JSONL="$OBS_LOG_DIR/observe-${START_TS}.jsonl"

TOTAL_MINUTES=$(( DURATION_HOURS * 60 ))
ROUNDS=$(( TOTAL_MINUTES / INTERVAL_MINUTES ))
if (( ROUNDS <= 0 )); then
  ROUNDS=1
fi

echo "[INFO] start observation: duration=${DURATION_HOURS}h interval=${INTERVAL_MINUTES}m rounds=${ROUNDS}" | tee -a "$LOG_TXT"
echo "[INFO] db_path=$DB_PATH reports_dir=$REPORTS_DIR" | tee -a "$LOG_TXT"

round=1
while (( round <= ROUNDS )); do
  ROUND_TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "[INFO] round=$round/$ROUNDS ts=$ROUND_TS" | tee -a "$LOG_TXT"

  HEALTH_OUTPUT="$(bash scripts/finagent-monitor-v3-healthcheck.sh 2>&1)" || HEALTH_EXIT=$?
  HEALTH_EXIT="${HEALTH_EXIT:-0}"
  echo "[HEALTH][$HEALTH_EXIT] $HEALTH_OUTPUT" | tee -a "$LOG_TXT"

  ACCEPT_OUTPUT="$(PYTHONPATH=scripts/v3 python3 scripts/v3/ops/acceptance_report.py --db-path "$DB_PATH" --reports-dir "$REPORTS_DIR" --window-hours "$DURATION_HOURS" 2>&1)" || ACCEPT_EXIT=$?
  ACCEPT_EXIT="${ACCEPT_EXIT:-0}"
  echo "[ACCEPT][$ACCEPT_EXIT] $ACCEPT_OUTPUT" | tee -a "$LOG_TXT"

  ACCEPT_JSON_PATH="$(printf "%s\n" "$ACCEPT_OUTPUT" | sed -n 's/^- json: //p' | tail -n 1)"
  READINESS_STATUS="unknown"
  if [[ -n "$ACCEPT_JSON_PATH" && -f "$ACCEPT_JSON_PATH" ]]; then
    READINESS_STATUS="$(python3 - "$ACCEPT_JSON_PATH" <<'PY'
import json
import sys
path = sys.argv[1]
try:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    print(str(data.get("readiness", {}).get("status", "unknown")))
except Exception:
    print("unknown")
PY
)"
  fi

  ROUND_STATUS="$READINESS_STATUS"
  if (( HEALTH_EXIT != 0 || ACCEPT_EXIT != 0 )); then
    ROUND_STATUS="fail"
  fi

  ROUND_TS_ENV="$ROUND_TS" \
  HEALTH_EXIT_ENV="$HEALTH_EXIT" \
  HEALTH_OUTPUT_ENV="$HEALTH_OUTPUT" \
  ACCEPT_EXIT_ENV="$ACCEPT_EXIT" \
  ACCEPT_OUTPUT_ENV="$ACCEPT_OUTPUT" \
  ACCEPT_JSON_ENV="$ACCEPT_JSON_PATH" \
  READINESS_ENV="$READINESS_STATUS" \
  ROUND_STATUS_ENV="$ROUND_STATUS" \
  python3 - "$LOG_JSONL" <<'PY'
import json
import os
import sys

row = {
    "ts": os.getenv("ROUND_TS_ENV", ""),
    "health_exit": int(os.getenv("HEALTH_EXIT_ENV", "1")),
    "health_output": os.getenv("HEALTH_OUTPUT_ENV", "")[:2000],
    "accept_exit": int(os.getenv("ACCEPT_EXIT_ENV", "1")),
    "accept_output": os.getenv("ACCEPT_OUTPUT_ENV", "")[:2000],
    "accept_json_path": os.getenv("ACCEPT_JSON_ENV", ""),
    "readiness_status": os.getenv("READINESS_ENV", "unknown"),
    "round_status": os.getenv("ROUND_STATUS_ENV", "unknown"),
}
with open(sys.argv[1], "a", encoding="utf-8") as f:
    f.write(json.dumps(row, ensure_ascii=False) + "\n")
PY

  unset HEALTH_EXIT ACCEPT_EXIT

  if (( round < ROUNDS )); then
    sleep $(( INTERVAL_MINUTES * 60 ))
  fi
  round=$((round + 1))
done

echo "[DONE] observation log:" | tee -a "$LOG_TXT"
echo "- text: $LOG_TXT" | tee -a "$LOG_TXT"
echo "- jsonl: $LOG_JSONL" | tee -a "$LOG_TXT"

