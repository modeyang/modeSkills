#!/bin/bash

# 技能清单生成脚本
# 用途：批量扫描 skills 和 tx_skills 目录，提取 SKILL.md 信息

OUTPUT_FILE="/root/modeSkills/skills_raw_list.md"
SKILLS_DIR="/root/modeSkills/skills"
TX_SKILLS_DIR="/root/modeSkills/tx_skills"

echo "# 技能原始清单" > $OUTPUT_FILE
echo "" >> $OUTPUT_FILE
echo "生成时间：$(date '+%Y-%m-%d %H:%M:%S')" >> $OUTPUT_FILE
echo "" >> $OUTPUT_FILE

# 函数：提取技能信息
extract_skill_info() {
    local skill_path=$1
    local source=$2
    local skill_name=$(basename "$skill_path")
    
    # 跳过非目录和 AGENTS.md 等文件
    if [ ! -d "$skill_path" ]; then
        return
    fi
    
    # 跳过 AGENTS.md 等文件
    if [[ "$skill_name" == "AGENTS.md" ]] || [[ "$skill_name" == *.md ]]; then
        return
    fi
    
    echo "### $skill_name" >> $OUTPUT_FILE
    echo "- **来源**: $source" >> $OUTPUT_FILE
    echo "- **路径**: $skill_path" >> $OUTPUT_FILE
    
    # 检查是否有 SKILL.md
    if [ -f "$skill_path/SKILL.md" ]; then
        # 提取功能描述（第一个 # 后的内容）
        local description=$(head -20 "$skill_path/SKILL.md" | grep -A 5 "^#" | tail -n +2 | head -5 | tr '\n' ' ')
        echo "- **描述**: ${description:0:200}..." >> $OUTPUT_FILE
        
        # 提取依赖
        local deps=$(grep -i "依赖\|dependenc\|install\|pip\|npm" "$skill_path/SKILL.md" | head -3 | tr '\n' ' ')
        if [ ! -z "$deps" ]; then
            echo "- **依赖**: ${deps:0:150}..." >> $OUTPUT_FILE
        fi
        
        # 检查是否有 README
        if [ -f "$skill_path/README.md" ]; then
            echo "- **文档**: ✅ README.md" >> $OUTPUT_FILE
        fi
    else
        echo "- **描述**: ⚠️ 无 SKILL.md" >> $OUTPUT_FILE
    fi
    
    # 检查目录结构
    local file_count=$(find "$skill_path" -type f | wc -l)
    echo "- **文件数**: $file_count" >> $OUTPUT_FILE
    
    echo "" >> $OUTPUT_FILE
}

echo "## skills/ 目录" >> $OUTPUT_FILE
echo "" >> $OUTPUT_FILE

# 扫描 skills 目录
for skill in $SKILLS_DIR/*/; do
    skill_name=$(basename "$skill")
    if [[ "$skill_name" != "AGENTS.md" ]] && [[ "$skill_name" != *.md ]]; then
        extract_skill_info "$skill" "skills"
        echo "处理：skills/$skill_name"
    fi
done

echo "" >> $OUTPUT_FILE
echo "## tx_skills/ 目录" >> $OUTPUT_FILE
echo "" >> $OUTPUT_FILE

# 扫描 tx_skills 目录
for skill in $TX_SKILLS_DIR/*/; do
    skill_name=$(basename "$skill")
    if [[ "$skill_name" != "AGENTS.md" ]] && [[ "$skill_name" != *.md ]]; then
        extract_skill_info "$skill" "tx_skills"
        echo "处理：tx_skills/$skill_name"
    fi
done

echo "" >> $OUTPUT_FILE
echo "## 统计" >> $OUTPUT_FILE
echo "" >> $OUTPUT_FILE

skills_count=$(ls -d $SKILLS_DIR/*/ 2>/dev/null | wc -l)
tx_skills_count=$(ls -d $TX_SKILLS_DIR/*/ 2>/dev/null | wc -l)

echo "- skills/ 目录：$skills_count 个技能" >> $OUTPUT_FILE
echo "- tx_skills/ 目录：$tx_skills_count 个技能" >> $OUTPUT_FILE
echo "- 总计：$((skills_count + tx_skills_count)) 个技能" >> $OUTPUT_FILE

echo ""
echo "✅ 技能清单已生成：$OUTPUT_FILE"
echo "   skills/: $skills_count 个技能"
echo "   tx_skills/: $tx_skills_count 个技能"
echo "   总计：$((skills_count + tx_skills_count)) 个技能"
