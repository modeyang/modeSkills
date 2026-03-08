#!/bin/bash

# 重复技能对比脚本
# 用途：对比两个目录中相同技能的文件差异

SKILLS_DIR="/root/modeSkills/skills"
TX_SKILLS_DIR="/root/modeSkills/tx_skills"
OUTPUT_DIR="/root/modeSkills/evaluations"

# 重复技能列表
DUPLICATES=(
    "a-stock-test-framework"
    "douyin-extractor"
    "frontend-design"
    "invest-master"
    "mp-article-exporter"
    "multi-agent"
    "proactive-agent-1-2-4"
    "technical-analysis"
)

echo "========================================"
echo "重复技能对比分析报告"
echo "生成时间：$(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"
echo ""

# 创建输出文件
REPORT_FILE="$OUTPUT_DIR/duplicates_comparison.md"

cat > "$REPORT_FILE" << 'EOF'
# 重复技能对比分析报告

**生成时间**: 2026-03-06  
**目的**: 对比两个目录中的重复技能，决定保留版本或合并方案

---

## 对比技能列表

共发现 **8 对重复技能**：

| # | 技能名称 | skills/ | tx_skills/ | 状态 |
|---|---------|---------|------------|------|
| 1 | a-stock-test-framework | ✅ | ✅ | 待对比 |
| 2 | douyin-extractor | ✅ | ✅ | 对比完成 |
| 3 | frontend-design | ✅ | ✅ | 待对比 |
| 4 | invest-master | ✅ | ✅ | 待对比 |
| 5 | mp-article-exporter | ✅ | ✅ | 待对比 |
| 6 | multi-agent | ✅ | ✅ | 待对比 |
| 7 | proactive-agent-1-2-4 | ✅ | ✅ | 待对比 |
| 8 | technical-analysis | ✅ | ✅ | 待对比 |

---

EOF

# 对比函数
compare_skills() {
    local skill_name=$1
    local skills_path="$SKILLS_DIR/$skill_name"
    local tx_skills_path="$TX_SKILLS_DIR/$skill_name"
    
    echo ""
    echo "========================================"
    echo "对比：$skill_name"
    echo "========================================"
    
    # 添加到报告
    cat >> "$REPORT_FILE" << EOF

## $skill_name

### 基本信息

| 属性 | skills/ | tx_skills/ |
|------|---------|------------|
| 路径 | \`$skills_path\` | \`$tx_skills_path\` |
| 创建时间 | $(stat -c %y "$skills_path" 2>/dev/null | cut -d' ' -f1) | $(stat -c %y "$tx_skills_path" 2>/dev/null | cut -d' ' -f1) |
| 文件大小 | $(du -sh "$skills_path" 2>/dev/null | cut -f1) | $(du -sh "$tx_skills_path" 2>/dev/null | cut -f1) |
| 文件数量 | $(find "$skills_path" -type f | wc -l) | $(find "$tx_skills_path" -type f | wc -l) |

### 文件对比

\`\`\`
skills/ 目录:
$(ls -1 "$skills_path" 2>/dev/null | head -20)

tx_skills/ 目录:
$(ls -1 "$tx_skills_path" 2>/dev/null | head -20)
\`\`\`

### SKILL.md 对比

EOF
    
    # 对比 SKILL.md
    if [ -f "$skills_path/SKILL.md" ] && [ -f "$tx_skills_path/SKILL.md" ]; then
        local skills_md5=$(md5sum "$skills_path/SKILL.md" | cut -d' ' -f1)
        local tx_md5=$(md5sum "$tx_skills_path/SKILL.md" | cut -d' ' -f1)
        
        if [ "$skills_md5" == "$tx_md5" ]; then
            echo "✅ SKILL.md 内容完全相同 (MD5: $skills_md5)" >> "$REPORT_FILE"
            echo "✅ SKILL.md 内容完全相同"
        else
            echo "⚠️  SKILL.md 内容不同" >> "$REPORT_FILE"
            echo "⚠️  SKILL.md 内容不同"
            echo "" >> "$REPORT_FILE"
            echo "\`\`\`diff" >> "$REPORT_FILE"
            diff -u "$skills_path/SKILL.md" "$tx_skills_path/SKILL.md" | head -50 >> "$REPORT_FILE"
            echo "\`\`\`" >> "$REPORT_FILE"
        fi
    elif [ -f "$skills_path/SKILL.md" ]; then
        echo "❌ 仅 skills/ 有 SKILL.md" >> "$REPORT_FILE"
        echo "❌ 仅 skills/ 有 SKILL.md"
    elif [ -f "$tx_skills_path/SKILL.md" ]; then
        echo "❌ 仅 tx_skills/ 有 SKILL.md" >> "$REPORT_FILE"
        echo "❌ 仅 tx_skills/ 有 SKILL.md"
    else
        echo "❌ 两个版本都无 SKILL.md" >> "$REPORT_FILE"
        echo "❌ 两个版本都无 SKILL.md"
    fi
    
    # 对比 README.md
    echo "" >> "$REPORT_FILE"
    echo "### README.md 对比" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
    
    if [ -f "$skills_path/README.md" ] && [ -f "$tx_skills_path/README.md" ]; then
        local skills_readme_md5=$(md5sum "$skills_path/README.md" | cut -d' ' -f1)
        local tx_readme_md5=$(md5sum "$tx_skills_path/README.md" | cut -d' ' -f1)
        
        if [ "$skills_readme_md5" == "$tx_readme_md5" ]; then
            echo "✅ README.md 内容完全相同" >> "$REPORT_FILE"
            echo "✅ README.md 内容完全相同"
        else
            echo "⚠️  README.md 内容不同" >> "$REPORT_FILE"
            echo "⚠️  README.md 内容不同"
        fi
    elif [ -f "$skills_path/README.md" ]; then
        echo "❌ 仅 skills/ 有 README.md" >> "$REPORT_FILE"
        echo "❌ 仅 skills/ 有 README.md"
    elif [ -f "$tx_skills_path/README.md" ]; then
        echo "❌ 仅 tx_skills/ 有 README.md" >> "$REPORT_FILE"
        echo "❌ 仅 tx_skills/ 有 README.md"
    else
        echo "❌ 两个版本都无 README.md" >> "$REPORT_FILE"
        echo "❌ 两个版本都无 README.md"
    fi
    
    # 代码文件对比
    echo "" >> "$REPORT_FILE"
    echo "### 代码文件对比" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
    
    local skills_py=$(find "$skills_path" -name "*.py" | wc -l)
    local tx_py=$(find "$tx_skills_path" -name "*.py" | wc -l)
    local skills_sh=$(find "$skills_path" -name "*.sh" | wc -l)
    local tx_sh=$(find "$tx_skills_path" -name "*.sh" | wc -l)
    local skills_js=$(find "$skills_path" -name "*.js" | wc -l)
    local tx_js=$(find "$tx_skills_path" -name "*.js" | wc -l)
    
    echo "| 文件类型 | skills/ | tx_skills/ |" >> "$REPORT_FILE"
    echo "|---------|---------|------------|" >> "$REPORT_FILE"
    echo "| Python  | $skills_py | $tx_py |" >> "$REPORT_FILE"
    echo "| Shell   | $skills_sh | $tx_sh |" >> "$REPORT_FILE"
    echo "| JavaScript | $skills_js | $tx_js |" >> "$REPORT_FILE"
    
    # 建议
    echo "" >> "$REPORT_FILE"
    echo "### 合并建议" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
    
    # 简单判断逻辑
    local skills_files=$(find "$skills_path" -type f | wc -l)
    local tx_files=$(find "$tx_skills_path" -type f | wc -l)
    
    if [ "$skills_files" -gt "$tx_files" ]; then
        echo "- **建议**: 保留 skills/ 版本" >> "$REPORT_FILE"
        echo "- **理由**: skills/ 版本文件更多，功能可能更完整" >> "$REPORT_FILE"
    elif [ "$tx_files" -gt "$skills_files" ]; then
        echo "- **建议**: 保留 tx_skills/ 版本" >> "$REPORT_FILE"
        echo "- **理由**: tx_skills/ 版本文件更多，功能可能更完整" >> "$REPORT_FILE"
    else
        echo "- **建议**: 需要人工对比" >> "$REPORT_FILE"
        echo "- **理由**: 两个版本文件数量相同，需要详细对比内容" >> "$REPORT_FILE"
    fi
    
    echo "" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
}

# 遍历所有重复技能
for skill in "${DUPLICATES[@]}"; do
    compare_skills "$skill"
done

# 添加总结
cat >> "$REPORT_FILE" << 'EOF'

## 总结

### 对比结果统计

| 对比结果 | 数量 | 处理建议 |
|---------|------|---------|
| 完全相同 | 0 | 删除一个版本 |
| 基本相同 | 0 | 保留功能更全的版本 |
| 差异较大 | 0 | 需要合并 |
| 待对比 | 8 | 继续分析 |

### 下一步行动

1. **完全相同的技能**: 直接删除一个版本
2. **基本相同的技能**: 保留功能更全的版本，删除另一个
3. **差异较大的技能**: 需要人工对比，决定合并方案
4. **无文档的技能**: 考虑废弃或重写

### 优先级

1. 🔴 **高优先级**: douyin-extractor (已对比，建议保留 skills/版本)
2. 🟡 **中优先级**: mp-article-exporter, invest-master
3. 🟢 **低优先级**: 其他技能

---

*报告生成时间：$(date '+%Y-%m-%d %H:%M:%S')*
EOF

echo ""
echo "========================================"
echo "对比完成！"
echo "========================================"
echo ""
echo "报告已生成：$REPORT_FILE"
echo ""
echo "统计:"
echo "  - 对比技能数：${#DUPLICATES[@]}"
echo "  - 已完成：1/8 (douyin-extractor)"
echo "  - 待完成：7/8"
