#!/bin/bash
# ============================================================
# FinAgent v3 — Pure Ingestion Launcher
# 用途：只抓取信号入库，不生成报告，适合高频采集
# 调度：配合 launchd StartInterval=900（15分钟）；
#       交易时段（工作日北京时间 09:00-15:30）每轮放行，
#       非交易时段距上次成功 <25 分钟时跳过（维持 ~30 分钟节奏）；
#       主列表采集成功后，可按独立开关在非交易/非汇报高峰时段
#       对白名单重点博主执行 x-authors 兜底回补（失败不影响主退出码）
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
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
export FINAGENT_ENABLE_LONGFORM=false

mkdir -p "$LOG_DIR"

_resolve_gate_python() {
  if [[ -n "${FINAGENT_GATE_PYTHON_BIN:-}" ]]; then
    printf '%s' "$FINAGENT_GATE_PYTHON_BIN"
  elif [[ -x /opt/homebrew/bin/python3.11 ]]; then
    printf '%s' /opt/homebrew/bin/python3.11
  else
    command -v python3 || printf '%s' "$PYTHON_BIN"
  fi
}

_check_ingest_gate() {
  local force_lower
  force_lower="$(printf '%s' "${FINAGENT_INGEST_FORCE:-}" | tr '[:upper:]' '[:lower:]')"
  if [[ "$force_lower" == "1" || "$force_lower" == "true" || "$force_lower" == "yes" ]]; then
    printf 'ALLOW\tforce\tFINAGENT_INGEST_FORCE=%s' "${FINAGENT_INGEST_FORCE}"
    return 0
  fi

  local gate_py
  gate_py="$(_resolve_gate_python)"
  "$gate_py" - "$FINAGENT_DB_PATH" <<'PY'
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

MIN_OFF_HOURS_INTERVAL_SEC = 25 * 60
SHANGHAI = ZoneInfo("Asia/Shanghai")


def _parse_iso_epoch(raw: str) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


now_env = os.environ.get("FINAGENT_NOW_EPOCH", "").strip()
try:
    now_epoch = float(now_env) if now_env else time.time()
except ValueError:
    now_epoch = time.time()

dt_sh = datetime.fromtimestamp(now_epoch, tz=SHANGHAI)
sec_of_day = dt_sh.hour * 3600 + dt_sh.minute * 60 + dt_sh.second
is_trading_window = dt_sh.weekday() < 5 and (9 * 3600 <= sec_of_day <= 15 * 3600 + 30 * 60)
if is_trading_window:
    print(f"ALLOW\ttrading_hours\tshanghai_time={dt_sh.isoformat(timespec='seconds')}")
    raise SystemExit(0)

db_path = Path(sys.argv[1]).expanduser()
if not db_path.is_file():
    print(f"WARN\tdb_missing\tshanghai_time={dt_sh.isoformat(timespec='seconds')} db={db_path}")
    raise SystemExit(0)

# Use standard read-only SQLite URI (?mode=ro, NEVER immutable=1) so uncommitted WAL checkpoints remain visible.
uri = db_path.resolve().as_uri() + "?mode=ro"
try:
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    try:
        rows = conn.execute(
            "SELECT ended_at FROM ingestion_runs "
            "WHERE status = 'success' AND ended_at IS NOT NULL AND ended_at != '' "
            "AND source NOT LIKE 'x-authors%' "
            "ORDER BY id DESC LIMIT 20"
        ).fetchall()
    finally:
        conn.close()
except sqlite3.Error as exc:
    msg = str(exc).replace("\t", " ").replace("\n", " ")
    print(f"WARN\tdb_query_failed\tshanghai_time={dt_sh.isoformat(timespec='seconds')} error={msg}")
    raise SystemExit(0)

epochs = [ep for (val,) in rows if (ep := _parse_iso_epoch(val)) is not None]
if not epochs:
    print(f"ALLOW\tno_prior_success\tshanghai_time={dt_sh.isoformat(timespec='seconds')}")
    raise SystemExit(0)

last_epoch = max(epochs)
age_sec = now_epoch - last_epoch
if age_sec < 0:
    print(
        f"WARN\tfuture_timestamp\tshanghai_time={dt_sh.isoformat(timespec='seconds')} "
        f"last_success_age_sec={int(age_sec)}"
    )
    raise SystemExit(0)

if age_sec < MIN_OFF_HOURS_INTERVAL_SEC:
    print(
        f"SKIP\toff_hours_cooldown\tshanghai_time={dt_sh.isoformat(timespec='seconds')} "
        f"last_success_age_sec={int(age_sec)} min_interval_sec={MIN_OFF_HOURS_INTERVAL_SEC}"
    )
    raise SystemExit(0)

print(
    f"ALLOW\toff_hours_due\tshanghai_time={dt_sh.isoformat(timespec='seconds')} "
    f"last_success_age_sec={int(age_sec)} min_interval_sec={MIN_OFF_HOURS_INTERVAL_SEC}"
)
PY
}

_run_author_backfill() {
  local gate_py
  gate_py="$(_resolve_gate_python)"
  "$gate_py" "$SCRIPT_DIR/finagent-offhours-author-backfill.py" \
    --runner "$RUNNER" --python-bin "$PYTHON_BIN" || true
}

GATE_LINE=""
if ! GATE_LINE="$(_check_ingest_gate)"; then
  GATE_LINE="WARN	gate_exec_failed	fallback=allow"
fi
IFS=$'\t' read -r GATE_ACTION GATE_REASON GATE_DETAIL <<< "$GATE_LINE"

if [[ "$GATE_ACTION" == "SKIP" ]]; then
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_SKIP reason=$GATE_REASON $GATE_DETAIL" >> "$LOG_FILE"
  exit 0
fi

cmd=("$PYTHON_BIN" "$RUNNER" "--sources" "$SOURCES" "--list-id" "${FINAGENT_LIST_ID:-2002410599381393796}" "--x-backend" "$BACKEND" "--mode" "intraday" "--no-report" "--disable-longform" "--existing-schema")


{
  if [[ "$GATE_ACTION" == "WARN" ]]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_GATE_WARN reason=$GATE_REASON $GATE_DETAIL fallback=allow"
  fi
  echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_START sources=$SOURCES backend=$BACKEND gate=$GATE_REASON"
  if [[ "$BACKEND" == opencli ]]; then
    case "${FINAGENT_FALLBACK_REASON:-operator_selected}" in
      kaze_unavailable|operator_selected) ;;
      *) echo "invalid FINAGENT_FALLBACK_REASON"; exit 2 ;;
    esac
    echo "FALLBACK backend=opencli reason=${FINAGENT_FALLBACK_REASON:-operator_selected}"
  fi
  if "${cmd[@]}"; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_DONE sources=$SOURCES backend=$BACKEND"
    _run_author_backfill || true
  else
    status=$?
    echo "[$(date '+%Y-%m-%d %H:%M:%S %Z')] INGEST_FAILED sources=$SOURCES backend=$BACKEND exit=$status"
    exit "$status"
  fi
} >> "$LOG_FILE" 2>&1
