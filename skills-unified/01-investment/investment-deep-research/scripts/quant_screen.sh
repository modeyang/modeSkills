#!/bin/bash
# Investment Deep Research - 量化选股脚本
# 用法: ./quant_screen.sh "选股条件" [因子组合]

set -e

CONDITION="${1:-市值大于100亿 PE小于30 营收增长大于20%}"
FACTORS="${2:-value,growth,quality}"
OUTPUT_DIR="./research/quant/$(date +%Y%m%d_%H%M%S)"

mkdir -p "$OUTPUT_DIR"

echo "=== 量化选股深度研究 ==="
echo "选股条件: $CONDITION"
echo "因子组合: $FACTORS"
echo "输出目录: $OUTPUT_DIR"
echo ""

# Phase 1: Tavily 搜索
echo "[Phase 1] Tavily 搜索..."

# 选股策略
node ~/clawd/skills/tavily-search/scripts/search.mjs "量化选股 $CONDITION 2025" --deep -n 10 > "$OUTPUT_DIR/01_strategy.txt"

# 因子研究
node ~/clawd/skills/tavily-search/scripts/search.mjs "股票因子 $FACTORS 有效性" --deep -n 10 > "$OUTPUT_DIR/02_factors.txt"

# 回测方法
node ~/clawd/skills/tavily-search/scripts/search.mjs "量化回测 方法 2025" --deep -n 10 > "$OUTPUT_DIR/03_backtest.txt"

# Phase 2: Browser 采集（选股器）
echo "[Phase 2] Browser 采集..."

# 东方财富选股器
agent-browser open "https://data.eastmoney.com/xg/strategy/" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/04_screener.png" 2>/dev/null || true

# 同花顺选股器
agent-browser open "https://stockpage.10jqka.com.cn/" 2>/dev/null || true
agent-browser wait --load networkidle 2>/dev/null || true
agent-browser screenshot --full "$OUTPUT_DIR/05_10jqka.png" 2>/dev/null || true

echo "[完成] 结果已保存到 $OUTPUT_DIR"
echo ""
echo "下一步: 运行 LLM 分析"
echo "  sessions_spawn({ agentId: 'nex-alpha', task: '分析 $OUTPUT_DIR 数据，生成选股报告' })"