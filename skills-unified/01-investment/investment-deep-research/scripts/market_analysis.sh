#!/bin/bash
# Investment Deep Research - 市场分析脚本
# 用法: ./market_analysis.sh [市场范围] [时间框架]

set -e

MARKET="${1:-A股}"
TIMEFRAME="${2:-短线}"
OUTPUT_DIR="./research/market/$(date +%Y%m%d_%H%M%S)"

mkdir -p "$OUTPUT_DIR"

echo "=== 市场行情分析: $MARKET ==="
echo "时间框架: $TIMEFRAME"
echo "输出目录: $OUTPUT_DIR"
echo ""

# Phase 1: Tavily 搜索
echo "[Phase 1] Tavily 搜索..."

# 大盘分析
node ~/clawd/skills/tavily-search/scripts/search.mjs "$MARKET 行情分析 2025年3月" --topic news --days 7 > "$OUTPUT_DIR/01_market.txt"

# 板块轮动
node ~/clawd/skills/tavily-search/scripts/search.mjs "$MARKET 板块轮动 热点" --topic news --days 7 > "$OUTPUT_DIR/02_sectors.txt"

# 资金流向
node ~/clawd/skills/tavily-search/scripts/search.mjs "$MARKET 资金流向 北向资金" --topic news --days 7 > "$OUTPUT_DIR/03_capital.txt"

# 市场情绪
node ~/clawd/skills/tavily-search/scripts/search.mjs "$MARKET 市场情绪 多空" --topic news --days 3 > "$OUTPUT_DIR/04_sentiment.txt"

# Phase 2: Browser 采集
echo "[Phase 2] Browser 采集..."

# 东方财富行情中心
agent-browser open "https://quote.eastmoney.com/center/gridlist.html#hs_a_board" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/05_a_board.png" 2>/dev/null || true

# 板块排行
agent-browser open "https://quote.eastmoney.com/center/boardlist.html" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/06_sectors.png" 2>/dev/null || true

# 北向资金
agent-browser open "https://quote.eastmoney.com/center/gridlist.html#north_money" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/07_north.png" 2>/dev/null || true

echo "[完成] 结果已保存到 $OUTPUT_DIR"
echo ""
echo "下一步: 运行 LLM 分析"
echo "  sessions_spawn({ agentId: 'nex-alpha', task: '分析 $OUTPUT_DIR 数据' })"