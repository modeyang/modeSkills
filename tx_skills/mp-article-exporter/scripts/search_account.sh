#!/bin/bash
# Search WeChat official accounts by keyword

set -e

API_KEY="${MPTEXT_API_KEY}"
API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"

if [ -z "$API_KEY" ]; then
    echo "Error: MPTEXT_API_KEY not set"
    exit 1
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <keyword> [begin] [size]"
    echo "  keyword: Search keyword"
    echo "  begin: Start index (default: 0)"
    echo "  size: Return count max 20 (default: 5)"
    exit 1
fi

KEYWORD="$1"
BEGIN="${2:-0}"
SIZE="${3:-5}"

# URL encode the keyword
KEYWORD_ENCODED=$(printf '%s' "$KEYWORD" | jq -sRr @uri)

echo "Searching accounts for: $KEYWORD"

RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/v1/account?keyword=${KEYWORD_ENCODED}&begin=${BEGIN}&size=${SIZE}" \
    -H "X-Auth-Key: ${API_KEY}")

# Check response
RET=$(echo "$RESPONSE" | jq -r '.base_resp.ret // 1')
if [ "$RET" != "0" ]; then
    ERR_MSG=$(echo "$RESPONSE" | jq -r '.base_resp.err_msg // "Unknown error"')
    echo "Error: $ERR_MSG"
    exit 1
fi

# Output results
TOTAL=$(echo "$RESPONSE" | jq -r '.total // 0')
echo "Found $TOTAL account(s):"
echo ""

echo "$RESPONSE" | jq -r '.list[] | "
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Name: \(.nickname)
Alias: \(.alias // "N/A")
FakeID: \(.fakeid)
Type: \(.service_type)
Verify: \(.verify_status)
Signature: \(.signature // "N/A")
"'
