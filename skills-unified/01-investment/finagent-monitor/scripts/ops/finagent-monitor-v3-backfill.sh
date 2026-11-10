#!/bin/bash
# ============================================================
# FinAgent v3 — Per-Author Backfill via bird search
# 用途：对库中所有 bird 博主逐个搜索回填历史推文
# 调度：一次性任务，补档完成后退出
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$ROOT_DIR/scripts/finagent-runtime-paths.sh"
RUNNER="$ROOT_DIR/scripts/finagent-monitor-v3.py"
PYTHON_BIN="${FINAGENT_PYTHON_BIN:-/opt/homebrew/bin/python3.11}"
DB_PATH="$FINAGENT_DB_PATH"
LOG_DIR="$FINAGENT_LOG_DIR"
LOG_FILE="$LOG_DIR/finagent-monitor-v3-backfill.log"
MAX_PER_AUTHOR="${1:-150}"

mkdir -p "$LOG_DIR"

echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] BACKFILL_START" >> "$LOG_FILE"

# 获取所有 bird 博主列表，按库中最旧推文时间升序（最缺数据的先补）
AUTHORS=$(sqlite3 "$DB_PATH" "
  SELECT author_username, author_name, MIN(created_at) as oldest
  FROM raw_events
  WHERE source = 'bird'
  GROUP BY author_username
  ORDER BY oldest ASC
" 2>/dev/null)

TOTAL=$(echo "$AUTHORS" | grep -c '^' || echo 0)
IDX=0

while IFS='|' read -r username name oldest; do
  IDX=$((IDX + 1))
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] [$IDX/$TOTAL] @$username (oldest DB: $oldest)" >> "$LOG_FILE"

  QUERY="from:$username"
  TMP=$(mktemp)
  SEARCH_LOG="$LOG_DIR/backfill_search_$$.log"

  set +e
  bird search "$QUERY" --json --count "$MAX_PER_AUTHOR" 2>"$SEARCH_LOG" > "$TMP"
  RC=$?
  set -e

  if [[ $RC -ne 0 ]] || [[ ! -s "$TMP" ]] || [[ $(python3 -c "import json; json.load(open('$TMP'))" 2>/dev/null || echo "invalid") == "invalid" ]]; then
    echo "  SKIP @$username (no results or error)" >> "$LOG_FILE"
    cat "$SEARCH_LOG" >> "$LOG_FILE"
    rm -f "$TMP" "$SEARCH_LOG"
    sleep 2
    continue
  fi

  # 用 --json-file source 导入，backfill flag 让 cursor 不生效
  IMPORT_LOG="$LOG_DIR/backfill_import_$$.log"
  "$PYTHON_BIN" "$RUNNER" \
    --sources "json-file" \
    --json-input "$TMP" \
    2>>"$IMPORT_LOG" || true

  INSERTED=$(grep -oP 'inserted=\K\d+' "$IMPORT_LOG" 2>/dev/null | tail -1 || echo "?")
  echo "  INSERTED=$INSERTED" >> "$LOG_FILE"

  rm -f "$TMP" "$SEARCH_LOG" "$IMPORT_LOG"
  sleep 5  # 礼貌间隔，避免限流

done <<< "$AUTHORS"

echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] BACKFILL_DONE total=$TOTAL" >> "$LOG_FILE"
