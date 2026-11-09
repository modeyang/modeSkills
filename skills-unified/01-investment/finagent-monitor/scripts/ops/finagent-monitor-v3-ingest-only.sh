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
AUTH_TOKEN="${FINAGENT_AUTH_TOKEN:-}"
CT0="${FINAGENT_CT0:-}"

mkdir -p "$LOG_DIR"

cmd=("$PYTHON_BIN" "$RUNNER" "--sources" "$SOURCES" "--mode" "intraday" "--no-report")

if [[ -n "$AUTH_TOKEN" ]]; then
  cmd+=("--auth-token" "$AUTH_TOKEN")
fi
if [[ -n "$CT0" ]]; then
  cmd+=("--ct0" "$CT0")
fi

{
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_START sources=$SOURCES"
  "${cmd[@]}"
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_DONE sources=$SOURCES"
} >> "$LOG_FILE" 2>&1
