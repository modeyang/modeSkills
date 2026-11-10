#!/bin/bash
# finagent-feed-push.sh
# Every 10 minutes, check for new high-scoring tweets (>=60) and push to #Finagent-feed
# Features:
#   - threshold: score >= 60
#   - content filter: blocks categories=["other"] and joke/meme patterns
#   - URL validation: skips rows where post_id is not numeric
#   - uses score >= not > for proper threshold handling

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
DB="$FINAGENT_DB_PATH"
STATE_FILE="$FINAGENT_STATE_DIR/feed_last_seen.txt"
mkdir -p "$FINAGENT_STATE_DIR"
TARGET="#Finagent-feed"
THRESHOLD=60
INTERVAL=600  # 10 minutes

# Content filter: patterns indicating non-investment content
# Extended to cover: social media ops, political/news, platform流量, platform self-reference
FILTER_PATTERNS="翻车|AI荐股|段子|笑话|抖机灵|调侃|KTV|公主|整活|😂|🤣|😅|😭|🙃|🙈|💀|🤮|🥴|尽头"
FILTER_PATTERNS="${FILTER_PATTERNS}|阅读量|播放量|点赞|敲空格|发帖|发帖量"
FILTER_PATTERNS="${FILTER_PATTERNS}|违停|罚单|摄像头|监控|福克斯|Fox.news"
FILTER_PATTERNS="${FILTER_PATTERNS}|共产主义|民主党|共和党|政治|社会话题|马斯克|黄仁勋|库克|川普|特朗普"
FILTER_PATTERNS="${FILTER_PATTERNS}|共和党|民主党|选举|投票|总统|国会|参议院|众议院"
FILTER_PATTERNS="${FILTER_PATTERNS}|谣言|诽谤|p图"
FILTER_PATTERNS="${FILTER_PATTERNS}|译名|卢比奥|鲁比奥|制裁名单|外交|领事馆|大使馆|国务卿|外交部"
FILTER_PATTERNS="${FILTER_PATTERNS}|315|315晚会|扒皮|网红鸡爪|增高骗局|最大价值就是炒股|骗局"
FILTER_PATTERNS="${FILTER_PATTERNS}|传送带|行李|扶正|英雄|毒贩|藏货|故事|心灵鸡汤|一大早起来|利好跟着就起来"
FILTER_PATTERNS="${FILTER_PATTERNS}|台海|习近|习主席"
FILTER_PATTERNS="${FILTER_PATTERNS}|做空|做多|买|卖|仓位翻倍|仓位减半|加仓|减仓|补仓|割肉|抄底|抄底买|出了"
FILTER_PATTERNS="${FILTER_PATTERNS}|经济危机|黑天鹅|崩盘将至|众说纷纭|该相信谁|无所适从|危机将至|大崩盘|灾难性"

# Initialize state - start from 1 hour ago if no state file
if [ ! -f "$STATE_FILE" ]; then
    # Default to ID-based cursor (0 = all records)
    echo "0" > "$STATE_FILE"
fi

while true; do
    LAST_ID=$(cat "$STATE_FILE")

    # Validate state: must be positive integer, fallback to 0 if invalid
    if ! [[ "$LAST_ID" =~ ^[0-9]+$ ]] || [ "$LAST_ID" -gt 10000 ]; then
        LAST_ID="0"
    fi

    # Preserve the current cursor when this iteration finds no new results.
    MAX_ID="$LAST_ID"

    # Query for new high-scoring tweets since last check
    # Uses fs.id cursor to avoid time drift (state file tracks last pushed signal ID)
    RESULTS=$(sqlite3 -separator '|' "$DB" "
    SELECT
        fs.id,
        fs.score,
        fs.sentiment,
        fs.signal_type,
        fs.categories_json,
        re.author_username,
        re.author_name,
        re.created_at,
        re.source_post_id,
        substr(np.canonical_text, 1, 280)
    FROM fact_signals fs
    JOIN raw_events re ON fs.raw_event_id = re.id
    LEFT JOIN normalized_posts np ON np.raw_event_id = re.id
    WHERE fs.id > $LAST_ID
      AND fs.score >= $THRESHOLD
      AND fs.generated_at > datetime('now', '-24 hours')  -- max lookback 24h
    ORDER BY fs.id ASC
    LIMIT 20;
    " 2>/dev/null)

    if [ -n "$RESULTS" ]; then
        # Build message
        MSG="## 📡 FinAgent Feed（score>=${THRESHOLD}）

"
        PUSH_COUNT=0

        while IFS='|' read -r signal_id score sentiment signal_type categories_json author_username author_name created_at post_id text_preview; do
            # Track max id for state update
            MAX_ID="$signal_id"

            # Trim whitespace
            score=$(echo "$score" | xargs)
            sentiment=$(echo "$sentiment" | xargs)
            author_name=$(echo "$author_name" | xargs)
            author_username=$(echo "$author_username" | xargs)
            categories_json=$(echo "$categories_json" | xargs)
            text_preview=$(echo "$text_preview" | xargs)
            post_id=$(echo "$post_id" | xargs)

            # Skip non-numeric post_id (malformed URL)
            if ! [[ "$post_id" =~ ^[0-9]+$ ]]; then
                continue
            fi

            # Block categories=["other"]
            if echo "$categories_json" | grep -q '"other"'; then
                continue
            fi

            # Block joke/meme patterns
            if echo "$text_preview" | grep -qiE "$FILTER_PATTERNS"; then
                continue
            fi

            # Block social media ops / platform self-reference (流量运营帖)
            if echo "$text_preview" | grep -qiE "阅读量|播放量|点赞|敲空格|发帖|发帖量"; then
                continue
            fi

            # Sentiment emoji
            case "$sentiment" in
                bullish) emoji="🟢" ;;
                bearish) emoji="🔴" ;;
                *) emoji="⚪" ;;
            esac

            # Truncate text
            if [ ${#text_preview} -gt 200 ]; then
                text_preview="${text_preview:0:200}..."
            fi

            TWEET_URL="https://x.com/${author_username}/status/${post_id}"

            MSG="${MSG}${emoji} **${score}分** | @${author_name}（@${author_username}）
${text_preview}
🔗 ${TWEET_URL}

"
            PUSH_COUNT=$((PUSH_COUNT + 1))
        done <<< "$RESULTS"

        # Only send if at least one signal passed all filters
        if [ "$PUSH_COUNT" -gt 0 ]; then
            MSG="${MSG}---
_自动推送：FinAgent Monitor v3 | $(date '+%Y-%m-%d %H:%M')_"

            # Send via slock
            slock message send --target "$TARGET" <<EOF
${MSG}
EOF
        fi
    fi

    # Update last seen signal ID (cursor-based, no time drift)
    echo "$MAX_ID" > "$STATE_FILE"

    sleep $INTERVAL
done
