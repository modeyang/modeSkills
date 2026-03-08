#!/bin/bash

# 技能迁移脚本
# 用途：将 skills 和 tx_skills 目录中的技能迁移到统一的 skills-unified 目录

SKILLS_DIR="/root/modeSkills/skills"
TX_SKILLS_DIR="/root/modeSkills/tx_skills"
UNIFIED_DIR="/root/modeSkills/skills-unified"

# 分类映射
declare -A CATEGORY_MAP

# 投资分析类
CATEGORY_MAP["adata"]="01-investment"
CATEGORY_MAP["analyze"]="01-investment"
CATEGORY_MAP["china-stock-analysis"]="01-investment"
CATEGORY_MAP["stock-analyst"]="01-investment"
CATEGORY_MAP["stock-txapi"]="01-investment"
CATEGORY_MAP["technical-analysis"]="01-investment"
CATEGORY_MAP["TechnicalAnalysisSkill"]="01-investment"
CATEGORY_MAP["TradePatternAnalysisSkill"]="01-investment"
CATEGORY_MAP["xueqiu-extractor"]="01-investment"
CATEGORY_MAP["pywencai-skill"]="01-investment"
CATEGORY_MAP["invest-master"]="01-investment"
CATEGORY_MAP["jvquant"]="01-investment"
CATEGORY_MAP["sector-hotness-analysis"]="01-investment"
CATEGORY_MAP["MarketSentimentSkill"]="01-investment"
CATEGORY_MAP["MarketTimingAnalyzer"]="01-investment"
CATEGORY_MAP["PortfolioOptimizationSkill"]="01-investment"
CATEGORY_MAP["RiskManagementSkill"]="01-investment"
CATEGORY_MAP["a-stock-news-analyzer"]="01-investment"
CATEGORY_MAP["a-stock-test-framework"]="01-investment"
CATEGORY_MAP["brief"]="01-investment"
CATEGORY_MAP["committee"]="01-investment"
CATEGORY_MAP["review"]="01-investment"
CATEGORY_MAP["scan"]="01-investment"
CATEGORY_MAP["trade"]="01-investment"
CATEGORY_MAP["huagong-price"]="01-investment"
CATEGORY_MAP["xtdata"]="01-investment"
CATEGORY_MAP["xtquant"]="01-investment"
CATEGORY_MAP["stock_analysis_skill"]="01-investment"
CATEGORY_MAP["stock-finance-analyze"]="01-investment"

# 内容提取类
CATEGORY_MAP["douyin-extractor"]="02-content-extraction"
CATEGORY_MAP["douyin"]="02-content-extraction"
CATEGORY_MAP["douyin-monitor"]="02-content-extraction"
CATEGORY_MAP["douyin-parser"]="02-content-extraction"
CATEGORY_MAP["wanyi-watermark"]="02-content-extraction"
CATEGORY_MAP["mp-article-exporter"]="02-content-extraction"
CATEGORY_MAP["wechat-article-extractor"]="02-content-extraction"
CATEGORY_MAP["wechat-article-fetcher"]="02-content-extraction"
CATEGORY_MAP["bilibili-parser"]="02-content-extraction"
CATEGORY_MAP["youtube-parser"]="02-content-extraction"
CATEGORY_MAP["youtube-ai-digest"]="02-content-extraction"
CATEGORY_MAP["xiaohongshu-parser"]="02-content-extraction"
CATEGORY_MAP["ocr-document-processor"]="02-content-extraction"
CATEGORY_MAP["video-parser-universal"]="02-content-extraction"
CATEGORY_MAP["video-generation"]="02-content-extraction"

# Agent 框架类
CATEGORY_MAP["multi-agent"]="03-agent-framework"
CATEGORY_MAP["proactive-agent-1-2-4"]="03-agent-framework"
CATEGORY_MAP["self-improving-agent"]="03-agent-framework"
CATEGORY_MAP["agent-browser"]="03-agent-framework"
CATEGORY_MAP["planning-with-files"]="03-agent-framework"

# 内容创作类
CATEGORY_MAP["frontend-design"]="04-content-creation"
CATEGORY_MAP["image-generation"]="04-content-creation"
CATEGORY_MAP["flashcard-generator"]="04-content-creation"
CATEGORY_MAP["geo-article-writer"]="04-content-creation"
CATEGORY_MAP["markdown-to-wechat"]="04-content-creation"
CATEGORY_MAP["md2wechat"]="04-content-creation"
CATEGORY_MAP["huashu-wechat-creation"]="04-content-creation"
CATEGORY_MAP["x-article-publisher"]="04-content-creation"
CATEGORY_MAP["TTS"]="04-content-creation"
CATEGORY_MAP["ASR"]="04-content-creation"
CATEGORY_MAP["canvas-design"]="04-content-creation"

# MCP 工具类
CATEGORY_MAP["mcp-builder"]="05-mcp-tools"
CATEGORY_MAP["mcp-add"]="05-mcp-tools"
CATEGORY_MAP["mcp-del"]="05-mcp-tools"

# 工具类
CATEGORY_MAP["find-skills"]="06-utilities"
CATEGORY_MAP["qmd"]="06-utilities"
CATEGORY_MAP["tavily-search"]="06-utilities"
CATEGORY_MAP["jina-reader"]="06-utilities"
CATEGORY_MAP["web-reader"]="06-utilities"
CATEGORY_MAP["web-search"]="06-utilities"
CATEGORY_MAP["bird-cli"]="06-utilities"
CATEGORY_MAP["json-canvas"]="06-utilities"
CATEGORY_MAP["obsidian-manager"]="06-utilities"
CATEGORY_MAP["obsidian-bases"]="06-utilities"
CATEGORY_MAP["obsidian-markdown"]="06-utilities"
CATEGORY_MAP["getnote-knowledge-base"]="06-utilities"
CATEGORY_MAP["notebooklm"]="06-utilities"
CATEGORY_MAP["zlibrary-to-notebooklm"]="06-utilities"
CATEGORY_MAP["LLM"]="06-utilities"
CATEGORY_MAP["gemini"]="06-utilities"
CATEGORY_MAP["deep-reading"]="06-utilities"
CATEGORY_MAP["tikhub-api"]="06-utilities"
CATEGORY_MAP["evomap"]="06-utilities"
CATEGORY_MAP["skill-creator"]="06-utilities"
CATEGORY_MAP["skill-manager"]="06-utilities"
CATEGORY_MAP["skill-add"]="06-utilities"
CATEGORY_MAP["skills-updater"]="06-utilities"
CATEGORY_MAP["skill-vetter"]="06-utilities"

# 其他
CATEGORY_MAP["weixin-article"]="07-other"

# 迁移函数
migrate_skill() {
    local skill_name=$1
    local source_dir=$2
    local category=$3
    
    local src_path="$source_dir/$skill_name"
    local dest_path="$UNIFIED_DIR/$category/$skill_name"
    
    if [ -d "$src_path" ]; then
        cp -r "$src_path" "$dest_path"
        echo "✅ 迁移：$skill_name -> $category/"
        return 0
    else
        echo "⚠️  跳过：$skill_name (不存在)"
        return 1
    fi
}

echo "========================================"
echo "技能迁移脚本"
echo "开始时间：$(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"
echo ""

# 统计
total=0
success=0
failed=0

# 从 skills/ 目录迁移
echo "📦 从 skills/ 目录迁移..."
echo ""

for skill_dir in $SKILLS_DIR/*/; do
    skill_name=$(basename "$skill_dir")
    
    # 跳过非目录
    if [ ! -d "$skill_dir" ]; then
        continue
    fi
    
    # 获取分类
    category=${CATEGORY_MAP[$skill_name]}
    
    if [ -n "$category" ]; then
        migrate_skill "$skill_name" "$SKILLS_DIR" "$category"
        ((total++))
        ((success++))
    else
        echo "⚠️  未分类：$skill_name"
        ((total++))
        ((failed++))
    fi
done

echo ""
echo "从 skills/ 迁移完成：$success/$total"
echo ""

# 从 tx_skills/ 目录迁移（仅独有技能）
echo "📦 从 tx_skills/ 目录迁移（独有技能）..."
echo ""

tx_success=0
tx_total=0

for skill_dir in $TX_SKILLS_DIR/*/; do
    skill_name=$(basename "$skill_dir")
    
    # 跳过非目录
    if [ ! -d "$skill_dir" ]; then
        continue
    fi
    
    # 获取分类
    category=${CATEGORY_MAP[$skill_name]}
    
    if [ -n "$category" ]; then
        # 检查是否已存在
        if [ ! -d "$UNIFIED_DIR/$category/$skill_name" ]; then
            migrate_skill "$skill_name" "$TX_SKILLS_DIR" "$category"
            ((tx_success++))
        else
            echo "⏭️  已存在：$skill_name"
        fi
        ((tx_total++))
    fi
done

echo ""
echo "从 tx_skills/ 迁移完成：$tx_success/$tx_total (独有新技能)"
echo ""

# 总结
echo "========================================"
echo "迁移总结"
echo "========================================"
echo ""
echo "总技能数：$((total + tx_total))"
echo "成功迁移：$((success + tx_success))"
echo "失败/未分类：$failed"
echo ""
echo "完成时间：$(date '+%Y-%m-%d %H:%M:%S')"
echo ""

# 统计各分类技能数
echo "各分类技能统计:"
echo ""
for category in 01-investment 02-content-extraction 03-agent-framework 04-content-creation 05-mcp-tools 06-utilities 07-other; do
    count=$(ls -d $UNIFIED_DIR/$category/*/ 2>/dev/null | wc -l)
    echo "  $category: $count 个技能"
done
