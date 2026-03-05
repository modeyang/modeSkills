#!/bin/bash
# Get account info from article URL

set -e

API_KEY="${MPTEXT_API_KEY}"
API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"

if [ -z "$API_KEY" ]; then
    echo "Error: MPTEXT_API_KEY not set"
    exit 1
fi

if [ $# -lt 1 ]; then
    echo "Usage: $0 <article_url>"
    exit 1
fi

URL="$1"

# URL encode the URL
URL_ENCODED=$(printf '%s' "$URL" | jq -sRr @uri)

echo "Getting account info from URL..."

RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/v1/accountbyurl?url=${URL_ENCODED}" \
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
