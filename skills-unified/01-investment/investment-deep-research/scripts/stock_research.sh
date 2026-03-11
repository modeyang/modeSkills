#!/bin/bash
# Investment Deep Research - 个股研究脚本
# 用法: ./stock_research.sh "股票代码" [深度级别]

set -e

CODE="${1:-600519}"
DEPTH="${2:-standard}"
OUTPUT_DIR="./research/stock/$(date +%Y%m%d_%H%M%S)"

# 格式化股票代码
if [[ $CODE =~ ^[0-9]{6}$ ]]; then
  if [[ $CODE =~ ^6 ]]; then
    FULL_CODE="sh$CODE"
  else
    FULL_CODE="sz$CODE"
  fi
else
  FULL_CODE="$CODE"
fi

mkdir -p "$OUTPUT_DIR"

echo "=== 个股深度研究: $CODE ==="
echo "深度级别: $DEPTH"
echo "输出目录: $OUTPUT_DIR"
echo ""

# Phase 1: Tavily 搜索
echo "[Phase 1] Tavily 搜索..."

# 公司概况
node ~/clawd/skills/tavily-search/scripts/search.mjs "$CODE 股票 公司简介 主营业务" --deep -n 10 > "$OUTPUT_DIR/01_overview.txt"

# 财务数据
node ~/clawd/skills/tavily-search/scripts/search.mjs "$CODE 财报 业绩 2025" --deep -n 10 > "$OUTPUT_DIR/02_finance.txt"

# 研报
node ~/clawd/skills/tavily-search/scripts/search.mjs "$CODE 研报 目标价" --deep -n 10 > "$OUTPUT_DIR/03_research.txt"

# 新闻
node ~/clawd/skills/tavily-search/scripts/search.mjs "$CODE 新闻" --topic news --days 30 > "$OUTPUT_DIR/04_news.txt"

# Phase 2: Browser 采集
echo "[Phase 2] Browser 采集..."

# 东方财富 F10
agent-browser open "https://emweb.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code=$FULL_CODE" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/05_f10.png" 2>/dev/null || true

# 行情页面
agent-browser open "https://quote.eastmoney.com/$FULL_CODE.html" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/06_quote.png" 2>/dev/null || true

# 获取实时数据
agent-browser get text ".quote-info" > "$OUTPUT_DIR/07_quote_data.txt" 2>/dev/null || true

echo "[完成] 结果已保存到 $OUTPUT_DIR"
echo ""
echo "下一步: 运行 LLM 分析"
echo "  sessions_spawn({ agentId: 'nex-alpha', task: '分析 $OUTPUT_DIR 数据' })"