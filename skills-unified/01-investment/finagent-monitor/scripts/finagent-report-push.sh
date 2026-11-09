#!/bin/bash
# finagent-report-push.sh
# Watch for new FinAgent reports and push detailed summaries to #Finagent-feed

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
REPORTS_DIR="$FINAGENT_REPORT_DIR"
EXTRACT_SCRIPT="$SCRIPT_DIR/extract-report.py"
STATE_FILE="$FINAGENT_STATE_DIR/report_pushed.txt"
mkdir -p "$REPORTS_DIR" "$FINAGENT_STATE_DIR"
TARGET="#Finagent-feed"

# Initialize state with already-seen files
if [ ! -f "$STATE_FILE" ]; then
    ls "$REPORTS_DIR"/*.md 2>/dev/null | sort > "$STATE_FILE"
fi

while true; do
    # Get current list of reports
    CURRENT=$(ls "$REPORTS_DIR"/*.md 2>/dev/null | sort)

    # Find new files
    NEW_FILES=$(comm -13 "$STATE_FILE" <(echo "$CURRENT") 2>/dev/null)

    if [ -n "$NEW_FILES" ]; then
        while IFS= read -r filepath; do
            filename=$(basename "$filepath")

            # Determine report type and max signals
            if [[ "$filename" == *"premarket"* ]]; then
                emoji="🌅"
                label="盘前报告"
                max_signals=5
            elif [[ "$filename" == *"eod"* ]]; then
                emoji="🌙"
                label="日终复盘"
                max_signals=5
            elif [[ "$filename" == *"intraday"* ]]; then
                emoji="📊"
                label="盘中快报"
                max_signals=3
            else
                emoji="📋"
                label="报告"
                max_signals=3
            fi

            # Extract date from filename
            date_part=$(echo "$filename" | grep -oE '[0-9]{8}' | head -1)

            # Count signals
            signal_count=$(grep -c 'alpha_candidate' "$filepath" 2>/dev/null || echo "?")

            # Extract detailed content via Python
            content=$(python3 "$EXTRACT_SCRIPT" "$filepath" $max_signals 2>/dev/null)

            # Build message
            MSG="${emoji} **${label}**（${date_part}）

📊 信号数：${signal_count}

${content}

---
_自动推送：FinAgent Monitor v3 | $(date '+%Y-%m-%d %H:%M')_"

            slock message send --target "$TARGET" <<EOF
${MSG}
EOF

            # Brief pause between messages
            sleep 3

        done <<< "$NEW_FILES"

        # Update state
        echo "$CURRENT" > "$STATE_FILE"
    fi

    # Check every 60 seconds for new reports
    sleep 60
done
