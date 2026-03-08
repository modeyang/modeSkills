#!/bin/bash
# 财联社文章监控 - 获取新文章并保存

set -e

API_KEY="${MPTEXT_API_KEY:-4ff09fe8eab54fcfbcbcb6be88862d8a}"
API_BASE="${MPTEXT_API_BASE:-https://down.mptext.top}"
DATA_DIR="/root/clawd/data/mp-articles"
STATE_FILE="${DATA_DIR}/.cailianshe_last_check"
FAKEID="Mzg5MzEyNzEwNQ=="

mkdir -p "$DATA_DIR"

TIMESTAMP=$(date +%Y%m%d_%H%M%S)
DATE_STR=$(date +%Y-%m-%d)
TIME_STR=$(date +%H:%M)

# 获取上次检查的最新文章ID
LAST_AID=""
if [ -f "$STATE_FILE" ]; then
    LAST_AID=$(cat "$STATE_FILE")
fi

# 获取最新文章
RESPONSE=$(curl -s -X GET "${API_BASE}/api/public/v1/article?fakeid=${FAKEID}&begin=0&size=20" \
    -H "X-Auth-Key: ${API_KEY}")

RET=$(echo "$RESPONSE" | jq -r '.base_resp.ret // 1')
if [ "$RET" != "0" ]; then
    echo "[$(date)] 错误: 获取文章失败 - $(echo "$RESPONSE" | jq -r '.base_resp.err_msg // "Unknown"')"
    exit 1
fi

# 保存原始数据
echo "$RESPONSE" | jq . > "${DATA_DIR}/cailianshe_${TIMESTAMP}.json"

# 筛选新文章（基于AID）
if [ -n "$LAST_AID" ]; then
    NEW_ARTICLES=$(echo "$RESPONSE" | jq --arg last_aid "$LAST_AID" '
        .articles 
        | map(select(.aid > $last_aid))
    ')
else
    # 首次运行，获取最近5篇
    NEW_ARTICLES=$(echo "$RESPONSE" | jq '.articles[:5]')
fi

ARTICLE_COUNT=$(echo "$NEW_ARTICLES" | jq 'length')

if [ "$ARTICLE_COUNT" -eq 0 ]; then
    echo "[$(date)] 没有新文章"
    exit 0
fi

echo "[$(date)] 发现 $ARTICLE_COUNT 篇新文章"

# 更新最新AID
LATEST_AID=$(echo "$RESPONSE" | jq -r '.articles[0].aid')
echo "$LATEST_AID" > "$STATE_FILE"

# 生成文章摘要文件
SUMMARY_FILE="${DATA_DIR}/summary_${TIMESTAMP}.txt"
echo "$NEW_ARTICLES" | jq -r '
    .[] | "标题: \(.title)\n作者: \(.author_name // "财联社")\n时间: \(.create_time | strftime("%Y-%m-%d %H:%M"))\n链接: \(.link)\n---"
' > "$SUMMARY_FILE"

echo "$SUMMARY_FILE"
