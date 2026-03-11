#!/bin/bash
# 标准化个股深度调研流程
# 用法: ./stock_deep_research.sh <股票代码> [股票名称]

set -e

CODE="${1:-603618}"
NAME="${2:-杭电股份}"
OUTPUT_DIR="./research/$(date +%Y-%m-%d)_${NAME}_深度调研"
TAVILY_KEY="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"

mkdir -p "$OUTPUT_DIR"

echo "========================================"
echo "  个股深度调研流程"
echo "  股票: $NAME ($CODE)"
echo "  时间: $(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"
echo ""

# ============================================
# Phase 1: 基础数据获取 (5分钟)
# ============================================
echo "[Phase 1/5] 基础数据获取..."
echo ""

# 1.1 行情快照
echo "  [1.1] 获取行情快照..."
python3 ~/clawd/skills/a-share-stock-dossier/scripts/a_share_snapshot.py \
  --codes $CODE \
  --with-indices \
  --with-kline \
  --kline-days 60 \
  --pretty > "$OUTPUT_DIR/01_quote_snapshot.json" 2>&1 || true

# 1.2 格式化股票代码
if [[ $CODE =~ ^[0-9]{6}$ ]]; then
  if [[ $CODE =~ ^6 ]]; then
    FULL_CODE="sh$CODE"
  else
    FULL_CODE="sz$CODE"
  fi
else
  FULL_CODE="$CODE"
fi

echo "  ✅ Phase 1 完成"
echo ""

# ============================================
# Phase 2: 多源信息搜索 (10分钟)
# ============================================
echo "[Phase 2/5] 多源信息搜索..."
echo ""

# 2.1 公司概况
echo "  [2.1] 搜索公司概况..."
TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
  "$NAME $CODE 公司简介 主营业务" \
  --deep -n 10 > "$OUTPUT_DIR/02_overview.txt" 2>&1 || echo "  ⚠️ Tavily 搜索失败，跳过"

# 2.2 财务数据
echo "  [2.2] 搜索财务数据..."
TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
  "$NAME $CODE 财报 业绩 2025 2026" \
  --deep -n 10 > "$OUTPUT_DIR/03_finance.txt" 2>&1 || echo "  ⚠️ Tavily 搜索失败，跳过"

# 2.3 研报观点
echo "  [2.3] 搜索研报观点..."
TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
  "$NAME $CODE 研报 目标价 评级" \
  --deep -n 10 > "$OUTPUT_DIR/04_research.txt" 2>&1 || echo "  ⚠️ Tavily 搜索失败，跳过"

# 2.4 最新新闻
echo "  [2.4] 搜索最新新闻..."
TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
  "$NAME $CODE" \
  --topic news --days 30 > "$OUTPUT_DIR/05_news.txt" 2>&1 || echo "  ⚠️ Tavily 搜索失败，跳过"

# 2.5 行业分析
echo "  [2.5] 搜索行业分析..."
TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
  "$NAME 所属行业 竞争格局 2025" \
  --deep -n 10 > "$OUTPUT_DIR/06_industry.txt" 2>&1 || echo "  ⚠️ Tavily 搜索失败，跳过"

echo "  ✅ Phase 2 完成"
echo ""

# ============================================
# Phase 3: 深度数据采集 (10分钟)
# ============================================
echo "[Phase 3/5] 深度数据采集..."
echo ""

# 3.1 东方财富行情页
echo "  [3.1] 采集东方财富行情页..."
agent-browser open "https://quote.eastmoney.com/${FULL_CODE}.html" 2>&1 || true
sleep 3
agent-browser wait --load networkidle 2>&1 || true
agent-browser screenshot --full "$OUTPUT_DIR/07_eastmoney_quote.png" 2>&1 || true

# 3.2 F10 财务分析
echo "  [3.2] 采集 F10 财务分析..."
agent-browser open "https://emweb.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code=${FULL_CODE}" 2>&1 || true
sleep 3
agent-browser wait --load networkidle 2>&1 || true
agent-browser screenshot --full "$OUTPUT_DIR/08_f10_finance.png" 2>&1 || true

# 3.3 同花顺页面
echo "  [3.3] 采集同花顺页面..."
agent-browser open "https://stockpage.10jqka.com.cn/${CODE}/" 2>&1 || true
sleep 3
agent-browser wait --load networkidle 2>&1 || true
agent-browser screenshot --full "$OUTPUT_DIR/09_10jqka.png" 2>&1 || true

# 3.4 关闭浏览器
agent-browser close 2>&1 || true

echo "  ✅ Phase 3 完成"
echo ""

# ============================================
# Phase 4: 本地数据整合 (5分钟)
# ============================================
echo "[Phase 4/5] 本地数据整合..."
echo ""

# 4.1 查找本地已有报告
echo "  [4.1] 查找本地已有报告..."
find ~/ClawdInvestment -name "*${NAME}*" -o -name "*${CODE}*" 2>/dev/null > "$OUTPUT_DIR/10_local_reports.txt" || true

# 4.2 复制相关报告
if [ -s "$OUTPUT_DIR/10_local_reports.txt" ]; then
  echo "  发现本地报告："
  cat "$OUTPUT_DIR/10_local_reports.txt"
fi

echo "  ✅ Phase 4 完成"
echo ""

# ============================================
# Phase 5: 生成综合报告
# ============================================
echo "[Phase 5/5] 生成综合报告..."
echo ""

# 创建报告索引
cat > "$OUTPUT_DIR/README.md" << EOF
# $NAME ($CODE) 深度调研

**调研时间**: $(date '+%Y-%m-%d %H:%M:%S')

## 数据文件清单

| 文件 | 说明 | 来源 |
|------|------|------|
| 01_quote_snapshot.json | 行情快照 + K线数据 | Python 脚本 |
| 02_overview.txt | 公司概况搜索结果 | Tavily |
| 03_finance.txt | 财务数据搜索结果 | Tavily |
| 04_research.txt | 研报观点搜索结果 | Tavily |
| 05_news.txt | 最新新闻搜索结果 | Tavily |
| 06_industry.txt | 行业分析搜索结果 | Tavily |
| 07_eastmoney_quote.png | 东方财富行情截图 | Browser |
| 08_f10_finance.png | F10 财务分析截图 | Browser |
| 09_10jqka.png | 同花顺页面截图 | Browser |
| 10_local_reports.txt | 本地已有报告列表 | 本地搜索 |

## 下一步

1. 运行 LLM 综合分析：
   \`\`\`bash
   sessions_spawn({
     agentId: "nex-alpha",
     task: "分析 $OUTPUT_DIR 数据，生成深度调研报告"
   })
   \`\`\`

2. 生成最终报告：
   \`\`\`bash
   # 使用 a-share-stock-dossier 模板
   \`\`\`
EOF

echo "========================================"
echo "  ✅ 调研流程完成"
echo "  输出目录: $OUTPUT_DIR"
echo "========================================"
echo ""
echo "下一步操作："
echo "  1. 查看数据: ls -la $OUTPUT_DIR"
echo "  2. 运行 LLM 分析生成最终报告"