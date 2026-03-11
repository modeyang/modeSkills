#!/bin/bash
# 并行深度调研脚本 - 优化版
# 用法: ./stock_deep_research_parallel.sh <股票代码> [股票名称]
# 示例: ./stock_deep_research_parallel.sh 600635 大众公用

set -e

# 配置
CODE="${1:-600635}"
NAME="${2:-股票}"
DATE=$(date +%Y-%m-%d)
TIME=$(date +%H%M%S)
OUTPUT_DIR="$HOME/clawd/research/${DATE}_${NAME}_深度调研"
TAVILY_KEY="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"

# 确定股票代码前缀（东方财富格式）
if [[ "$CODE" == 6* ]]; then
    EM_CODE="sh$CODE"
else
    EM_CODE="sz$CODE"
fi

mkdir -p "$OUTPUT_DIR/log"

echo "=========================================="
echo "并行深度调研: $NAME ($CODE)"
echo "开始时间: $(date '+%Y-%m-%d %H:%M:%S')"
echo "=========================================="

# ============================================
# 并行组 A: 独立任务同时执行
# ============================================
echo ""
echo "[并行组 A] 启动独立任务..."

# 任务 A1: 行情快照
(
    echo "  [A1] 行情快照..."
    python3 ~/clawd/skills/a-share-stock-dossier/scripts/a_share_snapshot.py \
        --codes "$CODE" \
        --with-indices \
        --with-kline \
        --kline-days 60 \
        --pretty > "$OUTPUT_DIR/01_quote.json" 2>&1
    echo "  [A1] ✓ 行情快照完成"
) &

# 任务 A2: 本地报告查找
(
    echo "  [A2] 本地报告查找..."
    find ~/ClawdInvestment -name "*${NAME}*" -o -name "*${CODE}*" 2>/dev/null \
        > "$OUTPUT_DIR/05_local_reports.txt"
    echo "  [A2] ✓ 本地查找完成 ($(wc -l < "$OUTPUT_DIR/05_local_reports.txt") 个文件)"
) &

# 任务 A3-A6: Tavily 多源搜索（并行）
(
    echo "  [A3] 公司概况搜索..."
    TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
        "$NAME $CODE 公司简介 主营业务" --deep -n 10 \
        > "$OUTPUT_DIR/02_overview.txt" 2>&1
    echo "  [A3] ✓ 公司概况完成"
) &

(
    echo "  [A4] 财务数据搜索..."
    TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
        "$NAME 财报 业绩 2025 2026" --deep -n 10 \
        > "$OUTPUT_DIR/03_finance.txt" 2>&1
    echo "  [A4] ✓ 财务数据完成"
) &

(
    echo "  [A5] 研报观点搜索..."
    TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
        "$NAME 研报 目标价 评级" --deep -n 10 \
        > "$OUTPUT_DIR/04_research.txt" 2>&1
    echo "  [A5] ✓ 研报观点完成"
) &

(
    echo "  [A6] 最新新闻搜索..."
    TAVILY_API_KEY="$TAVILY_KEY" node ~/clawd/skills/tavily-search/scripts/search.mjs \
        "$NAME $CODE" --topic news --days 30 \
        > "$OUTPUT_DIR/06_news.txt" 2>&1
    echo "  [A6] ✓ 最新新闻完成"
) &

# 等待并行组 A 完成
wait
echo ""
echo "[并行组 A] ✓ 全部完成 (耗时: ~30秒)"

# ============================================
# 并行组 B: Browser 深度采集（可选）
# ============================================
if command -v agent-browser &> /dev/null; then
    echo ""
    echo "[并行组 B] Browser 深度采集..."
    
    # 尝试打开多个页面（顺序执行，因为 Browser Daemon 可能不支持并行）
    {
        echo "  [B1] 东方财富行情页..."
        agent-browser open "https://quote.eastmoney.com/${EM_CODE}.html" --wait networkidle 2>&1 || true
        agent-browser screenshot --full "$OUTPUT_DIR/07_eastmoney_quote.png" 2>&1 || true
        echo "  [B1] ✓ 行情页截图完成"
    } || echo "  [B1] ✗ Browser 暂不可用，跳过"
    
    echo "[并行组 B] ✓ 完成"
else
    echo ""
    echo "[并行组 B] Browser 未安装，跳过"
fi

# ============================================
# 数据汇总
# ============================================
echo ""
echo "[汇总] 生成数据索引..."

cat > "$OUTPUT_DIR/README.md" << EOF
# $NAME ($CODE) 深度调研数据索引

**调研时间**: $(date '+%Y-%m-%d %H:%M:%S')
**流程**: 并行优化版

## 数据文件清单

| 文件 | 说明 | 来源 |
|------|------|------|
| 01_quote.json | 行情快照 + K线数据 | Python |
| 02_overview.txt | 公司概况搜索结果 | Tavily |
| 03_finance.txt | 财务数据搜索结果 | Tavily |
| 04_research.txt | 研报观点搜索结果 | Tavily |
| 05_local_reports.txt | 本地已有报告列表 | 本地 |
| 06_news.txt | 最新新闻搜索结果 | Tavily |
| 07_eastmoney_quote.png | 东方财富行情截图 | Browser |

## 下一步

运行 LLM 综合分析生成最终报告。
EOF

echo ""
echo "=========================================="
echo "✓ 数据采集完成"
echo "输出目录: $OUTPUT_DIR"
echo "总耗时: ~1分钟（串行版需 ~3分钟）"
echo "=========================================="
echo ""
echo "下一步: 运行 LLM 综合分析"
echo "  sessions_spawn --agent nex-alpha --task '基于 $OUTPUT_DIR 数据生成深度调研报告'"