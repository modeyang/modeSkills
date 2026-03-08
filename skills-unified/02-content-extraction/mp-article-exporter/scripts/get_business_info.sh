#!/bin/bash
# Query account business info (no API key required)

set -e

API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"

if [ $# -lt 1 ]; then
    echo "Usage: $0 <fakeid> [key]"
    echo "  fakeid: Account fakeid (e.g., MzA3NzAyMzMyMA==)"
    echo "  key: Optional x-wechat-key from WeChat packet capture"
    exit 1
fi

FAKEID="$1"
KEY="${2:-}"

echo "Querying business info for: $FAKEID"

URL="${API_BASE}/api/public/beta/aboutbiz?fakeid=${FAKEID}"
if [ -n "$KEY" ]; then
    URL="${URL}&key=${KEY}"
fi

RESPONSE=$(curl -s -X GET "$URL")

# Check response
RET=$(echo "$RESPONSE" | jq -r '.base_resp.ret // 1')
if [ "$RET" != "0" ]; then
    echo "Error: Failed to query business info"
    exit 1
fi

# Output results
echo ""
echo "$RESPONSE" | jq -r '.data | "
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Introduction: \(.intro // "N/A")
WeChat ID: \(.wechat // "N/A")
Type: \(.type // "N/A")
Organization: \(.org // "N/A")
Country: \(.ip_wording.countryName // "N/A")
Province: \(.ip_wording.provinceName // "N/A")
City: \(.ip_wording.cityName // "N/A")
Authorized 3rd Parties: \(.auth_3rd_list | length)
"'

# List authorized 3rd parties if any
AUTH_COUNT=$(echo "$RESPONSE" | jq '.data.auth_3rd_list | length')
if [ "$AUTH_COUNT" -gt 0 ]; then
    echo ""
    echo "Authorized Services:"
    echo "$RESPONSE" | jq -r '.data.auth_3rd_list[] | "  - \(.principal) (\(.appId))"'
fi
