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
ANALYZE_START=$SECONDS
EXIT_CODE=0
RESULT=$("$PYTHON_BIN" "${SCRIPT_DIR}/fact_signal_invest_analyzer.py" \
    --lookback "$LOOKBACK_HOURS" --apply --new-only --json "$@" 2>>"$LOG_FILE") || EXIT_CODE=$?
if [[ "$EXIT_CODE" != 0 && "$EXIT_CODE" != 2 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_FAILED exit=$EXIT_CODE; analyze 失败，跳过 verify" >> "$LOG_FILE"
    exit "$EXIT_CODE"
fi
if ! SUMMARY=$(printf '%s' "$RESULT" | "$PYTHON_BIN" -c '
import json,sys
d=json.load(sys.stdin)
print("accepted={accepted_research} completed_sources={completed_sources} formal_promotions={formal_promotions} pending_retry={pending_retry}".format(**d))
'); then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_FAILED invalid_json; analyze 失败，跳过 verify" >> "$LOG_FILE"
    exit 1
fi
ANALYZE_ELAPSED=$((SECONDS - ANALYZE_START))
RETRY_LOG=""
if [[ "$EXIT_CODE" == 2 ]]; then
    RETRY_COUNT=$(printf '%s' "$RESULT" | "$PYTHON_BIN" -c 'import json,sys; print(json.load(sys.stdin)["pending_retry"])')
    RETRY_LOG=" retry=$RETRY_COUNT"
fi
echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_DONE${RETRY_LOG} elapsed=${ANALYZE_ELAPSED}s $SUMMARY" >> "$LOG_FILE"
printf '%s\n' "$RESULT"

VERIFY_START=$SECONDS
VERIFY_EXIT_CODE=0
VERIFY_RESULT=$("$PYTHON_BIN" - "${SCRIPT_DIR}/v3/ops/verify_signals.py" 2>>"$LOG_FILE" <<'PY'
import os
import signal
import subprocess
import sys

process = subprocess.Popen(
    [sys.executable, sys.argv[1], "--db", os.environ["FINAGENT_DB_PATH"]],
    start_new_session=True,
)
try:
    exit_code = process.wait(timeout=1800)
except subprocess.TimeoutExpired:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
    raise SystemExit(124)
raise SystemExit(exit_code)
PY
) || VERIFY_EXIT_CODE=$?
VERIFY_ELAPSED=$((SECONDS - VERIFY_START))
if [[ "$VERIFY_EXIT_CODE" == 124 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_TIMEOUT elapsed=${VERIFY_ELAPSED}s limit=1800s" >> "$LOG_FILE"
elif [[ "$VERIFY_EXIT_CODE" != 0 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_FAILED exit=$VERIFY_EXIT_CODE elapsed=${VERIFY_ELAPSED}s" >> "$LOG_FILE"
else
    if VERIFY_SUMMARY=$(printf '%s' "$VERIFY_RESULT" | "$PYTHON_BIN" -c '
import json,sys
d=json.load(sys.stdin)
errors=d.get("errors") or []
if errors:
    sources=sorted({e.partition(":")[0] for e in errors if isinstance(e,str) and e.partition(":")[0] in {"kaze_bookmarks","echopai_reports"}})
    source_text=",".join(sources) or "unknown"
    print("errors={} sources={}".format(len(errors),source_text))
    raise SystemExit(2)
dist=d["distribution"]
keys=("verified_primary","verified_secondary","corroborated","unverified")
counts=[dist[key] for key in keys]
if any(type(n) is not int for n in counts):
    raise SystemExit("invalid distribution counts")
print("checked={} {}".format(d["checked"], " ".join(f"{key}={dist[key]}" for key in keys)))
' 2>>"$LOG_FILE"); then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_DONE elapsed=${VERIFY_ELAPSED}s $VERIFY_SUMMARY" >> "$LOG_FILE"
        printf 'Verification: %s\n' "$VERIFY_SUMMARY"
    else
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] VERIFY_FAILED exit=0 elapsed=${VERIFY_ELAPSED}s ${VERIFY_SUMMARY:-invalid_json_or_distribution}" >> "$LOG_FILE"
    fi
fi
exit 0
