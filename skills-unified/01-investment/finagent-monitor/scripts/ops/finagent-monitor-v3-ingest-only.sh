#!/bin/bash
# ============================================================
# FinAgent v3 — Pure Ingestion Launcher
# 用途：只抓取信号入库，不生成报告，适合高频采集
# 调度：每30分钟一次，由 launchd 控制
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$ROOT_DIR/scripts/finagent-runtime-paths.sh"
RUNNER="$ROOT_DIR/scripts/finagent-monitor-v3.py"
PYTHON_BIN="${FINAGENT_PYTHON_BIN:-/opt/homebrew/bin/python3.11}"
LOG_DIR="$FINAGENT_LOG_DIR"
LOG_FILE="$LOG_DIR/finagent-monitor-v3-ingest.log"

SOURCES="${FINAGENT_SOURCES:-bird}"
BACKEND="${FINAGENT_X_BACKEND:-twittercli}"

case "$BACKEND" in
  twittercli|kaze|opencli) ;;
  *) echo "invalid FINAGENT_X_BACKEND: use twittercli, kaze or opencli" >&2; exit 2 ;;
esac
case "$SOURCES" in
  bird|x-list|x_list) ;;
  *) echo "ingest launcher supports only the X list source" >&2; exit 2 ;;
esac
# Author sync and longform use legacy browser channels, so keep this collector isolated.
export FINAGENT_ENABLE_AUTHOR_SYNC=false

mkdir -p "$LOG_DIR"

cmd=("$PYTHON_BIN" "$RUNNER" "--sources" "$SOURCES" "--list-id" "${FINAGENT_LIST_ID:-2002410599381393796}" "--x-backend" "$BACKEND" "--mode" "intraday" "--no-report" "--disable-longform" "--existing-schema")


{
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_START sources=$SOURCES backend=$BACKEND"
  if [[ "$BACKEND" == opencli ]]; then
    case "${FINAGENT_FALLBACK_REASON:-operator_selected}" in
      kaze_unavailable|operator_selected) ;;
      *) echo "invalid FINAGENT_FALLBACK_REASON"; exit 2 ;;
    esac
    echo "FALLBACK backend=opencli reason=${FINAGENT_FALLBACK_REASON:-operator_selected}"
  fi
  if "${cmd[@]}"; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_DONE sources=$SOURCES backend=$BACKEND"
  else
    status=$?
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_FAILED sources=$SOURCES backend=$BACKEND exit=$status"
    exit "$status"
  fi
} >> "$LOG_FILE" 2>&1
