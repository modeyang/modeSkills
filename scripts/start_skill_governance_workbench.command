#!/usr/bin/env bash
# Launch the local Skill Governance Workbench and open it in the default browser.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
HOST="127.0.0.1"
PORT="8787"
OPEN_BROWSER=true

usage() {
  echo "用法：$(basename "$0") [--port 端口] [--no-browser]"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port)
      PORT="${2:-}"
      shift 2
      ;;
    --no-browser)
      OPEN_BROWSER=false
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "❌ 不支持的参数：$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ ! "$PORT" =~ ^[1-9][0-9]{0,4}$ ]] || (( PORT > 65535 )); then
  echo "❌ 端口必须是 1 到 65535 的整数。" >&2
  exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "❌ 未找到 python3，无法启动工作台。" >&2
  exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "❌ 未找到 curl，无法确认本地工作台状态。" >&2
  exit 1
fi

URL="http://${HOST}:${PORT}"
STATE_DIR="$REPO_ROOT/.skill-harness"
LOG_PATH="$STATE_DIR/workbench.log"
PID_PATH="$STATE_DIR/workbench.pid"
mkdir -p "$STATE_DIR"

is_ready() {
  curl --fail --silent --max-time 2 "$URL/api/v1/health" >/dev/null 2>&1
}

open_browser() {
  if [[ "$OPEN_BROWSER" != true ]]; then
    return
  fi
  if command -v open >/dev/null 2>&1; then
    open "$URL" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
}

if is_ready; then
  echo "✅ 工作台已在运行：$URL"
  open_browser
  exit 0
fi

if command -v lsof >/dev/null 2>&1 && lsof -t -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "❌ 端口 $PORT 已被其他本地服务占用，未启动新进程。" >&2
  echo "ℹ️ 请使用 --port 指定其他端口。" >&2
  exit 1
fi

echo "ℹ️ 正在启动技能治理工作台…"
nohup python3 "$REPO_ROOT/scripts/skill_harness.py" workbench serve --host "$HOST" --port "$PORT" >"$LOG_PATH" 2>&1 < /dev/null &
WORKBENCH_PID=$!
printf '%s\n' "$WORKBENCH_PID" > "$PID_PATH"

for _ in $(seq 1 30); do
  if is_ready; then
    echo "✅ 工作台已启动：$URL"
    echo "ℹ️ 日志：$LOG_PATH"
    open_browser
    exit 0
  fi
  sleep 0.2
done

echo "❌ 工作台未能在 6 秒内启动。请查看日志：$LOG_PATH" >&2
tail -n 30 "$LOG_PATH" >&2 || true
exit 1
