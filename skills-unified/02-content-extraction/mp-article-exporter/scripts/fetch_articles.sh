#!/bin/bash
# Fetch articles from a WeChat official account

set -e

API_KEY="${MPTEXT_API_KEY}"
API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"
DATA_DIR="${MP_DATA_DIR:-./data/mp-articles}"

if [ -z "$API_KEY" ]; then
    echo "Error: MPTEXT_API_KEY not set"
    exit 1
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <fakeid> [begin] [size]"
    echo "  fakeid: Account fakeid (e.g., MzA3NzAyMzMyMA==)"
    echo "  begin: Start index (default: 0)"
    echo "  size: Return count max 20 (default: 5)"
    exit 1
fi

FAKEID="$1"
BEGIN="${2:-0}"
SIZE="${3:-5}"

mkdir -p "$DATA_DIR"

echo "Fetching articles for account: $FAKEID"

RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/v1/article?fakeid=${FAKEID}&begin=${BEGIN}&size=${SIZE}" \
    -H "X-Auth-Key: ${API_KEY}")

# Check response
RET=$(echo "$RESPONSE" | jq -r '.base_resp.ret // 1')
if [ "$RET" != "0" ]; then
    ERR_MSG=$(echo "$RESPONSE" | jq -r '.base_resp.err_msg // "Unknown error"')
    echo "Error: $ERR_MSG"
    exit 1
fi

# Save response
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
OUTPUT_FILE="${DATA_DIR}/articles_${FAKEID}_${TIMESTAMP}.json"
echo "$RESPONSE" | jq . > "$OUTPUT_FILE"

# Count articles
ARTICLE_COUNT=$(echo "$RESPONSE" | jq '.articles | length')
echo "Found $ARTICLE_COUNT article(s)"
echo "Saved to: $OUTPUT_FILE"
echo ""

# Output article list
echo "$RESPONSE" | jq -r '.articles[] | "
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Title: \(.title)
Author: \(.author_name // "N/A")
Link: \(.link)
AID: \(.aid)
AppMsgID: \(.appmsgid)
Publish: \(.create_time | todate? // .)
Album: \(.appmsg_album_infos[0].title // "N/A")
"'
