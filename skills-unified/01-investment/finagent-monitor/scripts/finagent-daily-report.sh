#!/bin/bash
# finagent-daily-report.sh
# 每天 07:00 生成投资日报并推送到 #investrag
# Usage: ./finagent-daily-report.sh [--dry-run]

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
REPORT_SCRIPT="$SCRIPT_DIR/finagent_daily_report.py"
TARGET="#investrag"
THRESHOLD=60
LIMIT=200

if [[ "${1:-}" == "--dry-run" ]]; then
    echo "=== DRY RUN ==="
    python3 "$REPORT_SCRIPT" --threshold "$THRESHOLD" --limit "$LIMIT"
    exit $?
fi

REPORT=$(python3 "$REPORT_SCRIPT" --threshold "$THRESHOLD" --limit "$LIMIT" 2>&1)

if [ -z "$REPORT" ]; then
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] Report empty, skipping."
    exit 0
fi

slock message send --target "$TARGET" <<EOF
${REPORT}
EOF

echo "[$(date '+%Y-%m-%d %H:%M:%S')] Daily report sent to $TARGET"