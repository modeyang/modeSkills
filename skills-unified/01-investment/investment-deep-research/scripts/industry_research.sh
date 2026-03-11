#!/bin/bash
# Investment Deep Research - 行业研究脚本
# 用法: ./industry_research.sh "行业名称" [深度级别]

set -e

INDUSTRY="${1:-AI算力}"
DEPTH="${2:-standard}"
OUTPUT_DIR="./research/industry/$(date +%Y%m%d_%H%M%S)"

mkdir -p "$OUTPUT_DIR"

echo "=== 行业深度研究: $INDUSTRY ==="
echo "深度级别: $DEPTH"
echo "输出目录: $OUTPUT_DIR"
echo ""

# Phase 1: Tavily 搜索
echo "[Phase 1] Tavily 搜索..."

# 行业概况
node ~/clawd/skills/tavily-search/scripts/search.mjs "$INDUSTRY 行业分析 2025" --deep -n 10 > "$OUTPUT_DIR/01_overview.txt"

# 产业链
node ~/clawd/skills/tavily-search/scripts/search.mjs "$INDUSTRY 产业链 上中下游" --deep -n 10 > "$OUTPUT_DIR/02_chain.txt"

# 竞争格局
node ~/clawd/skills/tavily-search/scripts/search.mjs "$INDUSTRY 竞争格局 龙头企业" --deep -n 10 > "$OUTPUT_DIR/03_competition.txt"

# 政策
node ~/clawd/skills/tavily-search/scripts/search.mjs "$INDUSTRY 政策 2025" --topic news --days 90 > "$OUTPUT_DIR/04_policy.txt"

# Phase 2: Browser 采集
echo "[Phase 2] Browser 采集..."

# 东方财富行业页面
agent-browser open "https://quote.eastmoney.com/center/boardlist.html#board-BK04000" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/05_board.png" 2>/dev/null || true

echo "[完成] 结果已保存到 $OUTPUT_DIR"
echo ""
echo "下一步: 运行 LLM 分析"
echo "  sessions_spawn({ agentId: 'nex-alpha', task: '分析 $OUTPUT_DIR 数据' })"