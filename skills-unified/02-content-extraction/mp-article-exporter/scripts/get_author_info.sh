#!/bin/bash
# Query account author info (no API key required)

set -e

API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"

if [ $# -lt 1 ]; then
    echo "Usage: $0 <fakeid>"
    echo "  fakeid: Account fakeid (e.g., MzA3NzAyMzMyMA==)"
    exit 1
fi

FAKEID="$1"

echo "Querying author info for: $FAKEID"

RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/beta/authorinfo?fakeid=${FAKEID}")

# Check response
RET=$(echo "$RESPONSE" | jq -r '.base_resp.ret // 1')
if [ "$RET" != "0" ]; then
    echo "Error: Failed to query author info"
    exit 1
fi

# Output results
echo ""
echo "$RESPONSE" | jq -r '"
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Identity Name: \(.identity_name // "N/A")
Verify Status: \(.is_verify)
Original Articles: \(.original_article_count)
"'
