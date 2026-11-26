#!/bin/bash
# Existing schedule; research intake and explicit final-summary push only.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
LOG_DIR="$FINAGENT_LOG_DIR"
mkdir -p "$LOG_DIR"
LOG_FILE="${LOG_DIR}/invest-analyzer.log"
LOOKBACK_HOURS="${FINAGENT_INVEST_LOOKBACK:-4}"
PYTHON_BIN="${FINAGENT_PYTHON_BIN:-python3}"

# The analyzer owns a per-database OS lock and durable retries.
EXIT_CODE=0
RESULT=$("$PYTHON_BIN" "${SCRIPT_DIR}/fact_signal_invest_analyzer.py" \
    --lookback "$LOOKBACK_HOURS" --apply --new-only --json "$@" 2>>"$LOG_FILE") || EXIT_CODE=$?
if [[ "$EXIT_CODE" != 0 && "$EXIT_CODE" != 2 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: analyzer exit=$EXIT_CODE" >> "$LOG_FILE"
    exit "$EXIT_CODE"
fi
if ! SUMMARY=$(printf '%s' "$RESULT" | "$PYTHON_BIN" -c '
import json,sys
d=json.load(sys.stdin)
if d.get("status")=="busy":
    print("busy; another analyzer owns the database")
else:
    print("accepted={accepted_research} completed_sources={completed_sources} formal_promotions={formal_promotions} pending_retry={pending_retry}".format(**d))
'); then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ERROR: invalid analyzer JSON" >> "$LOG_FILE"
    exit 1
fi
echo "[$(date '+%Y-%m-%d %H:%M:%S')] DONE $SUMMARY" >> "$LOG_FILE"
printf '%s\n' "$RESULT"
exit "$EXIT_CODE"
