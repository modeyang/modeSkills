#!/bin/bash
# Download article content in various formats

set -e

API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"
OUTPUT_DIR="${MP_OUTPUT_DIR:-./output/mp-articles}"

if [ $# -lt 1 ]; then
    echo "Usage: $0 <article_url> [format]"
    echo "  article_url: Full WeChat article URL"
    echo "  format: Output format (html|markdown|text|json), default: html"
    exit 1
fi

URL="$1"
FORMAT="${2:-html}"

mkdir -p "$OUTPUT_DIR"

# URL encode the URL
URL_ENCODED=$(printf '%s' "$URL" | jq -sRr @uri)

echo "Downloading article..."
echo "URL: $URL"
echo "Format: $FORMAT"

# Generate filename from URL
URL_HASH=$(echo "$URL" | md5sum | cut -d' ' -f1 | cut -c1-8)
OUTPUT_FILE="${OUTPUT_DIR}/article_${URL_HASH}.${FORMAT}"

# Download content
curl -s -X GET "${API_BASE}/api/public/v1/download?url=${URL_ENCODED}&format=${FORMAT}" \
    -o "$OUTPUT_FILE"

if [ -f "$OUTPUT_FILE" ] && [ -s "$OUTPUT_FILE" ]; then
    FILE_SIZE=$(stat -c%s "$OUTPUT_FILE" 2>/dev/null || stat -f%z "$OUTPUT_FILE" 2>/dev/null)
    echo "✓ Saved: $OUTPUT_FILE (${FILE_SIZE} bytes)"
    
    # If JSON format, pretty print
    if [ "$FORMAT" = "json" ]; then
        jq . "$OUTPUT_FILE" > "${OUTPUT_FILE}.tmp" 2>/dev/null && mv "${OUTPUT_FILE}.tmp" "$OUTPUT_FILE"
    fi
else
    echo "✗ Failed to download article"
    exit 1
fi
