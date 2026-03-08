#!/bin/bash
# 下载并保存文章内容

API_BASE="https://down.mptext.top"
OUTPUT_DIR="/root/clawd/data/mp-articles/articles"

if [ $# -lt 2 ]; then
    echo "Usage: $0 <article_url> <article_id>"
    exit 1
fi

URL="$1"
ARTICLE_ID="$2"

mkdir -p "$OUTPUT_DIR"

# URL encode
URL_ENCODED=$(printf '%s' "$URL" | jq -sRr @uri)

# 下载 markdown 格式
RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/v1/download?url=${URL_ENCODED}&format=markdown")

# 保存文章
OUTPUT_FILE="${OUTPUT_DIR}/${ARTICLE_ID}.md"
echo "$RESPONSE" > "$OUTPUT_FILE"

# 提取摘要（前500字符）
SUMMARY=$(echo "$RESPONSE" | head -c 500 | sed 's/#//g' | tr '\n' ' ')
echo "$SUMMARY"
