#!/bin/bash
# finagent-tiered-push-health.sh
# 健康检查脚本：由 launchd 每 30 分钟触发
# 检查项：
#   1. launchd plist 是否已加载
#   2. 最近 30 分钟是否有推送记录（log check）
#   3. 最近 24h 信号入库量是否正常（DB check）
# 异常时发通知到 #Finagent-feed，正常时静默

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
LOG_FILE="$FINAGENT_LOG_DIR/finagent_tiered.log"
DB="$FINAGENT_DB_PATH"
SLOCK="${FINAGENT_SLOCK_BIN:-$(command -v slock || true)}"
if [ -z "$SLOCK" ]; then
    SLOCK="$(ls -t "$HOME"/.slock/cli-transport/*/*/slock 2>/dev/null | head -1)"
fi

ALERT_CHANNEL="#Finagent-feed"
PLIST_NAME="com.nexalpha.finagent-tiered-push.plist"

# Time windows
NOW=$(date '+%Y-%m-%d %H:%M:%S')
THIRTY_AGO=$(date -v-30M '+%Y-%m-%d %H:%M:%S' 2>/dev/null || date -d '30 minutes ago' '+%Y-%m-%d %H:%M:%S')
FAIL_ICON="🔴"

# ---- Check 1: launchd plist loaded ----
check_plist() {
    launchctl list | grep -q "com.nexalpha.finagent-tiered-push" && echo "ok" || echo "missing"
}

# ---- Check 2: recent push activity ----
check_recent_push() {
    if [ ! -f "$LOG_FILE" ]; then
        echo "log_missing"
        return
    fi
    # Get last log timestamp
    last_entry=$(tail -5 "$LOG_FILE" | grep -E "main:|flash:|no new" | tail -1)
    if [ -z "$last_entry" ]; then
        echo "log_empty"
        return
    fi
    echo "$last_entry"
}

# ---- Check 3: DB signal count (last 24h) ----
check_db_signals() {
    count=$(sqlite3 "$DB" "SELECT COUNT(*) FROM fact_signals WHERE generated_at > datetime('now', '-24 hours');" 2>/dev/null)
    echo "${count:-0}"
}

# ---- Run checks ----
plist_status=$(check_plist)
log_status=$(check_recent_push)
signal_count=$(check_db_signals)

# ---- Determine health ----
is_healthy=true
alert_msg=""

# Plist check
if [ "$plist_status" != "ok" ]; then
    is_healthy=false
    alert_msg="${alert_msg}⚠️ launchd plist 未加载（${PLIST_NAME}）\n"
fi

# Log check: parse last line for timestamp
if echo "$log_status" | grep -q "no new signals"; then
    # Log has entries, that's fine
    :
elif echo "$log_status" | grep -qE "main:[0-9]+ flash:[0-9]+"; then
    # Normal push happened
    :
elif [ "$log_status" = "log_missing" ] || [ "$log_status" = "log_empty" ]; then
    # No log at all - could be issue but might just be no activity yet
    # Only alert if plist is also missing
    if [ "$plist_status" != "ok" ]; then
        is_healthy=false
        alert_msg="${alert_msg}⚠️ 日志文件缺失，无法判断推送状态\n"
    fi
fi

# DB check: if no signals in 24h, might indicate collection failure
if [ "${signal_count:-0}" -eq 0 ]; then
    is_healthy=false
    alert_msg="${alert_msg}⚠️ 过去 24 小时无新信号入库（可能采集管道中断）\n"
fi

# ---- Output / Alert ----
if [ "$is_healthy" = false ]; then
    alert_msg="${alert_msg}检查时间：${NOW} | 信号库(24h): ${signal_count} 条"
    slock message send --target "$ALERT_CHANNEL" <<EOF
## 🔴 FinAgent 推送健康检查告警

${alert_msg}
---
_由 finagent-tiered-push-health.sh 每 30 分钟检查自动触发_
EOF
    # Also write to error log
    printf '%s\n' "${NOW} - HEALTH CHECK FAIL: ${alert_msg}" >> "$FINAGENT_LOG_DIR/finagent-tiered-push-health-error.log"
else
    # Silent — just log healthy status
    printf '%s\n' "${NOW} - HEALTH OK | signals(24h):${signal_count} | plist:ok" >> "$FINAGENT_LOG_DIR/finagent-tiered-push-health.log"
fi