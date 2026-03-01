#!/bin/bash
# Thread Monitor - Monitor a thread for new replies and get notifications
#
# Usage:
#   ./thread_monitor.sh <tweet-id-or-url> [check-interval-seconds]
#
# Example:
#   ./thread_monitor.sh 1234567890123456789 60
#   ./thread_monitor.sh https://x.com/user/status/1234567890123456789

set -e

# Configuration
TWEET_ID="$1"
INTERVAL="${2:-60}"  # Default 60 seconds
STATE_FILE="thread_monitor_state.json"

if [ -z "$TWEET_ID" ]; then
    echo "Usage: $0 <tweet-id-or-url> [check-interval-seconds]" >&2
    exit 2
fi

# Extract tweet ID from URL if needed
if [[ "$TWEET_ID" =~ ^https?:// ]]; then
    TWEET_ID=$(echo "$TWEET_ID" | grep -oE '[0-9]{10,}' | tail -1)
fi

echo "🔍 Thread Monitor Started"
echo "Tweet ID: $TWEET_ID"
echo "Check interval: ${INTERVAL}s"
echo "Press Ctrl+C to stop"
echo ""

# Initialize state
if [ ! -f "$STATE_FILE" ]; then
    echo '{"seen_replies":[]}' > "$STATE_FILE"
fi

# Main monitoring loop
while true; do
    TIMESTAMP=$(date '+%Y-%m-%d %H:%M:%S')
    echo "[$TIMESTAMP] Checking for new replies..."

    # Fetch current replies
    REPLIES=$(bird replies "$TWEET_ID" --json 2>/dev/null)

    if [ $? -ne 0 ]; then
        echo "❌ Error fetching replies. Will retry..." >&2
        sleep "$INTERVAL"
        continue
    fi

    # Get seen reply IDs
    SEEN_IDS=$(jq -r '.seen_replies[]' "$STATE_FILE" 2>/dev/null || echo "")

    # Check each reply
    NEW_REPLIES=0
    while read -r REPLY_DATA; do
        REPLY_ID=$(echo "$REPLY_DATA" | jq -r '.id')
        AUTHOR=$(echo "$REPLY_DATA" | jq -r '.author.username')
        TEXT=$(echo "$REPLY_DATA" | jq -r '.text' | head -c 100)

        # Check if this is a new reply
        if ! echo "$SEEN_IDS" | grep -q "^$REPLY_ID$"; then
            echo ""
            echo "🆕 New reply from @$AUTHOR:"
            echo "   $TEXT..."
            echo "   https://x.com/$AUTHOR/status/$REPLY_ID"

            # Add to seen list
            SEEN_IDS="$SEEN_IDS"$'\n'"$REPLY_ID"
            NEW_REPLIES=$((NEW_REPLIES + 1))

            # Optional: Send notification (macOS)
            if command -v osascript &> /dev/null; then
                osascript -e "display notification \"@$AUTHOR: $TEXT...\" with title \"New Reply on X\""
            fi
        fi
    done < <(echo "$REPLIES" | jq -c '.[]' 2>/dev/null)

    # Update state file
    if [ $NEW_REPLIES -gt 0 ]; then
        echo "$SEEN_IDS" | grep -v '^$' | jq -R . | jq -s '{seen_replies: .}' > "$STATE_FILE"
        echo "✅ Found $NEW_REPLIES new reply/replies"
    else
        echo "No new replies"
    fi

    echo "Sleeping for ${INTERVAL}s..."
    sleep "$INTERVAL"
done
