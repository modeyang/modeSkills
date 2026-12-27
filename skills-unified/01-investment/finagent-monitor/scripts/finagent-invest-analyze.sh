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

# System One 预筛：先压缩近 N 天 pending（research 放行 / commentary·noise 归档 / 低置信保留）。
# 预筛失败不阻断 analyze —— 采集与评估照常，只在日志里记 PREFILTER_FAILED。
PREFILTER_DAYS="${FINAGENT_PREFILTER_DAYS:-2}"
PREFILTER_LIMIT="${FINAGENT_PREFILTER_LIMIT:-200}"
PREFILTER_START=$SECONDS
PREFILTER_EXIT=0
PREFILTER_RESULT=$("$PYTHON_BIN" "${SCRIPT_DIR}/v3/ops/prefilter_gate.py" \
    --days "$PREFILTER_DAYS" --limit "$PREFILTER_LIMIT" --apply 2>>"$LOG_FILE") || PREFILTER_EXIT=$?
PREFILTER_ELAPSED=$((SECONDS - PREFILTER_START))
if [[ "$PREFILTER_EXIT" == 0 ]]; then
    PREFILTER_SUMMARY=$(printf '%s' "$PREFILTER_RESULT" | "$PYTHON_BIN" -c '
import json,sys
d=json.load(sys.stdin)
dist=d.get("verdict_distribution") or {}
be=d.get("backends") or {}
print("processed={} errors={} research={} commentary={} noise={} jev_ok={} flash_used={}".format(
    d.get("processed",0), d.get("errors",0), dist.get("research",0), dist.get("commentary",0),
    dist.get("noise",0), be.get("jev_ok",0), be.get("flash_used",0)))
' 2>/dev/null) || PREFILTER_SUMMARY="processed=?"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] PREFILTER_DONE elapsed=${PREFILTER_ELAPSED}s $PREFILTER_SUMMARY" >> "$LOG_FILE"
else
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] PREFILTER_FAILED exit=$PREFILTER_EXIT elapsed=${PREFILTER_ELAPSED}s; 跳过预筛继续 analyze" >> "$LOG_FILE"
fi

# The analyzer owns a per-database OS lock and durable retries.
ANALYZE_START=$SECONDS
EXIT_CODE=0
RESULT=$("$PYTHON_BIN" "${SCRIPT_DIR}/fact_signal_invest_analyzer.py" \
    --lookback "$LOOKBACK_HOURS" --apply --new-only --json "$@" 2>>"$LOG_FILE") || EXIT_CODE=$?
if [[ "$EXIT_CODE" != 0 && "$EXIT_CODE" != 2 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_FAILED exit=$EXIT_CODE; analyze 失败，跳过 verify" >> "$LOG_FILE"
    exit "$EXIT_CODE"
fi
ANALYZE_ELAPSED=$((SECONDS - ANALYZE_START))
PARSED_STATUS=0
PARSED_OUTPUT=$(printf '%s' "$RESULT" | "$PYTHON_BIN" -c '
import json, sys

try:
    d = json.load(sys.stdin)
except ValueError as exc:
    print(f"invalid_json: {exc}", file=sys.stderr)
    raise SystemExit(1)

if not isinstance(d, dict):
    print("invalid_json: expected JSON object", file=sys.stderr)
    raise SystemExit(1)

if d.get("status") == "busy":
    reason = str(d.get("reason") or "another research analyzer is active").replace("\n", " ").strip()
    print(f"BUSY\t{reason}")
    raise SystemExit(3)

required = ("accepted_research", "completed_sources", "formal_promotions", "pending_retry")
missing = [k for k in required if k not in d]
if missing:
    print("missing_keys=" + ",".join(missing), file=sys.stderr)
    raise SystemExit(2)

invalid = [k for k in required if type(d[k]) is not int]
if invalid:
    print("invalid_count_types=" + ",".join(invalid), file=sys.stderr)
    raise SystemExit(2)

summary = (
    "accepted={accepted_research} completed_sources={completed_sources} "
    "formal_promotions={formal_promotions} pending_retry={pending_retry}"
).format(**d)
print("OK\t{}\t{}".format(d["pending_retry"], summary))
' 2>>"$LOG_FILE") || PARSED_STATUS=$?

if [[ "$PARSED_STATUS" == 3 ]]; then
    BUSY_REASON="${PARSED_OUTPUT#BUSY	}"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_BUSY elapsed=${ANALYZE_ELAPSED}s reason=${BUSY_REASON}; 另一分析器运行中，跳过 verify" >> "$LOG_FILE"
    printf '%s\n' "$RESULT"
    exit 0
fi
if [[ "$PARSED_STATUS" != 0 ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] ANALYZE_FAILED invalid_json_or_missing_keys; analyze 失败，跳过 verify" >> "$LOG_FILE"
    exit 1
fi
IFS=$'\t' read -r _ PARSED_RETRY SUMMARY <<< "$PARSED_OUTPUT"
RETRY_LOG=""
if [[ "$EXIT_CODE" == 2 ]]; then
    RETRY_LOG=" retry=$PARSED_RETRY"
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
    [sys.executable, sys.argv[1], "--db", os.environ["FINAGENT_DB_PATH"],
     "--limit", os.environ.get("FINAGENT_VERIFY_LIMIT", "100")],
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
    sources=sorted({e.partition(":")[0] for e in errors if isinstance(e,str) and e.partition(":")[0] in {"bookmarks","kaze_bookmarks","echopai_reports"}})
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

# IQ4 每日闸门快照：只读复采+脱敏写 INVESTRAG 正式库（~/INVESTRAG）收据目录；失败不阻断主链路。
INVESTRAG_ROOT="${FINAGENT_INVESTRAG_ROOT:-$HOME/INVESTRAG}"
SNAPSHOT_PATH="${FINAGENT_GATE_SNAPSHOT_PATH:-$INVESTRAG_ROOT/outputs/receipts/gate-dashboard-latest.json}"
"$PYTHON_BIN" "${SCRIPT_DIR}/v3/ops/gate_dashboard.py" \
    --snapshot "$SNAPSHOT_PATH" --cleanup-receipts-dir "$INVESTRAG_ROOT/outputs/receipts" \
    >>"$LOG_FILE" 2>&1 || echo "[$(date '+%Y-%m-%d %H:%M:%S')] GATE_SNAPSHOT_FAILED" >> "$LOG_FILE"

exit 0
