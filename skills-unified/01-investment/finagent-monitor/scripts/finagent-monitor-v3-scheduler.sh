#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
RUNNER="$SCRIPT_DIR/finagent-monitor-v3.py"
PYTHON_BIN="${PYTHON_BIN:-python3}"
LOG_DIR="$ROOT_DIR/logs"
LOG_FILE="$LOG_DIR/finagent-monitor-v3-scheduler.log"

mkdir -p "$LOG_DIR"

# ---------------------------------------------------------------------------
# Default X env (from 2026-07-25 agent verify: FinAgent List + following)
# External FINAGENT_* exports always win; only fill when unset/empty.
# ---------------------------------------------------------------------------
export FINAGENT_SOURCES="${FINAGENT_SOURCES:-x-list,x-search,x-authors,x-timeline}"
export FINAGENT_LIST_ID="${FINAGENT_LIST_ID:-2002410599381393796}"
export FINAGENT_X_BACKEND="${FINAGENT_X_BACKEND:-auto}"
export FINAGENT_X_TIMELINE="${FINAGENT_X_TIMELINE:-following}"
export FINAGENT_X_PRIORITY_AUTHORS="${FINAGENT_X_PRIORITY_AUTHORS:-livermoerR,cnfinancewatch,Deelu179242,tiany221}"
export FINAGENT_X_SEARCH_QUERIES="${FINAGENT_X_SEARCH_QUERIES:-半导体设备,光模块,PCB,覆铜板,英伟达,台积电,AI算力}"
export FINAGENT_X_SEARCH_LIMIT="${FINAGENT_X_SEARCH_LIMIT:-30}"
export FINAGENT_X_AUTHOR_LIMIT="${FINAGENT_X_AUTHOR_LIMIT:-100}"
export FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS="${FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS:-72}"
export FINAGENT_X_AUTHOR_SYNC_MAX_PAGES="${FINAGENT_X_AUTHOR_SYNC_MAX_PAGES:-3}"
export FINAGENT_ENABLE_AUTHOR_SYNC="${FINAGENT_ENABLE_AUTHOR_SYNC:-true}"
export FINAGENT_AUTHOR_SYNC_LIMIT="${FINAGENT_AUTHOR_SYNC_LIMIT:-30}"
export FINAGENT_AUTHOR_SYNC_FETCH_LIMIT="${FINAGENT_AUTHOR_SYNC_FETCH_LIMIT:-100}"
export FINAGENT_AUTHOR_SYNC_MAX_PAGES="${FINAGENT_AUTHOR_SYNC_MAX_PAGES:-3}"
export FINAGENT_X_TIMELINE_LIMIT="${FINAGENT_X_TIMELINE_LIMIT:-50}"
export FINAGENT_ENABLE_LONGFORM="${FINAGENT_ENABLE_LONGFORM:-true}"
export FINAGENT_LONGFORM_MAX_PER_RUN="${FINAGENT_LONGFORM_MAX_PER_RUN:-15}"
export FINAGENT_LONGFORM_TIMEOUT_SEC="${FINAGENT_LONGFORM_TIMEOUT_SEC:-45}"
export FINAGENT_OCR_LANGS="${FINAGENT_OCR_LANGS:-chi_sim+eng}"
export FINAGENT_X_CROSS_CHANNEL_DEDUP="${FINAGENT_X_CROSS_CHANNEL_DEDUP:-true}"

SOURCES="${FINAGENT_SOURCES}"
RETRIES="${FINAGENT_RETRIES:-2}"
RETRY_SLEEP_SEC="${FINAGENT_RETRY_SLEEP_SEC:-20}"

# List-only wrapper is optional. Prefer real bird for search/user/thread.
# Keep wrapper only when FINAGENT_USE_LIST_WRAPPER=1
if [[ "${FINAGENT_USE_LIST_WRAPPER:-0}" == "1" ]]; then
  export FINAGENT_BIRD_BIN="${FINAGENT_BIRD_BIN:-/Users/yanggenxing/.local/bin/finagent-bird-wrapper.sh}"
fi
# opencli on PATH (x-timeline / bird fallback). Prefer active nvm node.
export PATH="${PATH}:/Users/yanggenxing/.nvm/versions/node/v24.15.0/bin:/Users/yanggenxing/.nvm/versions/node/v23.6.0/bin:/opt/homebrew/bin:/usr/local/bin"

run_once() {
  local run_mode="$1"
  local cmd=("$PYTHON_BIN" "$RUNNER" "--mode" "$run_mode" "--sources" "$SOURCES")
  if [[ -n "${FINAGENT_RSS_FEED_URL:-}" ]]; then
    cmd+=("--rss-feed-url" "$FINAGENT_RSS_FEED_URL")
  fi

  {
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] START mode=$run_mode sources=$SOURCES"
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] X authors=${FINAGENT_X_PRIORITY_AUTHORS} author_recovery=${FINAGENT_X_AUTHOR_SYNC_LOOKBACK_HOURS}h/${FINAGENT_X_AUTHOR_LIMIT} posts/${FINAGENT_X_AUTHOR_SYNC_MAX_PAGES} pages observed_pool=${FINAGENT_ENABLE_AUTHOR_SYNC}/${FINAGENT_AUTHOR_SYNC_LIMIT}"
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] X search=${FINAGENT_X_SEARCH_QUERIES}"
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] X timeline=${FINAGENT_X_TIMELINE} backend=${FINAGENT_X_BACKEND} longform_max=${FINAGENT_LONGFORM_MAX_PER_RUN}"
    "${cmd[@]}"
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] DONE mode=$run_mode"
  } >> "$LOG_FILE" 2>&1
}

run_with_retry() {
  local run_mode="$1"
  local max_attempts=$((RETRIES + 1))
  local attempt=1
  while (( attempt <= max_attempts )); do
    if run_once "$run_mode"; then
      return 0
    fi
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] RETRY mode=$run_mode attempt=$attempt/$max_attempts" >> "$LOG_FILE"
    if (( attempt == max_attempts )); then
      return 1
    fi
    sleep "$RETRY_SLEEP_SEC"
    attempt=$((attempt + 1))
  done
}

resolve_auto_mode() {
  local hour
  hour="$(date +%H | sed 's/^0*//')"
  if [[ -z "$hour" ]]; then
    hour=0
  fi

  if (( hour < 10 )); then
    echo "premarket"
  elif (( hour < 15 )); then
    echo "intraday"
  else
    echo "eod"
  fi
}

MODE="${1:-auto}"
if [[ "$MODE" == --mode=* ]]; then
  MODE="${MODE#--mode=}"
elif [[ "$MODE" == "--mode" ]]; then
  MODE="${2:-auto}"
fi
case "$MODE" in
  auto)
    run_with_retry "$(resolve_auto_mode)"
    ;;
  premarket|intraday|eod)
    run_with_retry "$MODE"
    ;;
  all)
    run_with_retry "premarket"
    run_with_retry "intraday"
    run_with_retry "eod"
    ;;
  *)
    echo "Usage: $0 [auto|premarket|intraday|eod|all]" >&2
    exit 2
    ;;
esac
