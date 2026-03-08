#!/bin/bash

# 技能验证脚本
# 用途：验证 skills-unified/ 所有技能的完整性和可用性

UNIFIED_DIR="/root/modeSkills/skills-unified"
REPORT_FILE="/root/modeSkills/reports/skills_verification_report.md"

echo "========================================"
echo "技能验证脚本"
echo "开始时间：$(date '+%Y-%m-%d %H:%M:%S')"
echo "========================================"
echo ""

# 创建报告文件
cat > "$REPORT_FILE" << 'EOF'
# 技能验证报告

**验证时间**: 2026-03-06  
**验证范围**: skills-unified/ 所有技能  
**验证目的**: 检查技能完整性和可用性

---

## 验证标准

### 必需文件
- [ ] SKILL.md - 技能主文档
- [ ] 至少 1 个代码文件 (.py/.js/.sh)

### 推荐文件
- [ ] README.md - 使用说明
- [ ] requirements.txt / package.json - 依赖文件
- [ ] examples/ - 示例代码
- [ ] tests/ - 测试代码

### 文档质量
- [ ] SKILL.md 包含功能描述
- [ ] SKILL.md 包含安装依赖
- [ ] SKILL.md 包含使用方法
- [ ] README.md (如有) 内容完整

---

## 验证结果

EOF

# 统计
total_skills=0
valid_skills=0
warning_skills=0
error_skills=0

# 遍历所有分类
for category_dir in $UNIFIED_DIR/*/; do
    category_name=$(basename "$category_dir")
    
    echo ""
    echo "========================================"
    echo "验证分类：$category_name"
    echo "========================================"
    echo ""
    
    echo "### $category_name" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
    echo "| 技能名称 | SKILL.md | README.md | 代码文件 | 依赖文件 | 状态 |" >> "$REPORT_FILE"
    echo "|---------|---------|----------|---------|---------|------|" >> "$REPORT_FILE"
    
    # 遍历该分类下的所有技能
    for skill_dir in $category_dir*/; do
        if [ ! -d "$skill_dir" ]; then
            continue
        fi
        
        skill_name=$(basename "$skill_dir")
        ((total_skills++))
        
        # 检查必需文件
        has_skill_md=false
        has_readme_md=false
        has_code=false
        has_deps=false
        
        # 检查 SKILL.md
        if [ -f "$skill_dir/SKILL.md" ]; then
            has_skill_md=true
        fi
        
        # 检查 README.md
        if [ -f "$skill_dir/README.md" ]; then
            has_readme_md=true
        fi
        
        # 检查代码文件
        py_count=$(find "$skill_dir" -maxdepth 2 -name "*.py" | wc -l)
        js_count=$(find "$skill_dir" -maxdepth 2 -name "*.js" | wc -l)
        sh_count=$(find "$skill_dir" -maxdepth 2 -name "*.sh" | wc -l)
        
        if [ $py_count -gt 0 ] || [ $js_count -gt 0 ] || [ $sh_count -gt 0 ]; then
            has_code=true
        fi
        
        # 检查依赖文件
        if [ -f "$skill_dir/requirements.txt" ] || [ -f "$skill_dir/package.json" ] || [ -f "$skill_dir/pyproject.toml" ]; then
            has_deps=true
        fi
        
        # 确定状态
        status="✅ 正常"
        if [ "$has_skill_md" = true ] && [ "$has_code" = true ]; then
            ((valid_skills++))
        elif [ "$has_skill_md" = false ] && [ "$has_code" = false ]; then
            status="❌ 错误"
            ((error_skills++))
        else
            status="⚠️ 警告"
            ((warning_skills++))
        fi
        
        # 输出到报告
        skill_md_mark=$([ "$has_skill_md" = true ] && echo "✅" || echo "❌")
        readme_md_mark=$([ "$has_readme_md" = true ] && echo "✅" || echo "❌")
        code_mark=$([ "$has_code" = true ] && echo "✅" || echo "❌")
        deps_mark=$([ "$has_deps" = true ] && echo "✅" || echo "❌")
        
        echo "| $skill_name | $skill_md_mark | $readme_md_mark | $code_mark | $deps_mark | $status |" >> "$REPORT_FILE"
        
        # 输出到终端
        echo "  $skill_name: $status"
    done
    
    echo "" >> "$REPORT_FILE"
done

# 统计摘要
echo "" >> "$REPORT_FILE"
echo "## 统计摘要" >> "$REPORT_FILE"
echo "" >> "$REPORT_FILE"
echo "| 指标 | 数量 | 百分比 |" >> "$REPORT_FILE"
echo "|------|------|--------|" >> "$REPORT_FILE"
echo "| 总技能数 | $total_skills | 100% |" >> "$REPORT_FILE"
echo "| 验证通过 | $valid_skills | $(echo "scale=1; $valid_skills * 100 / $total_skills" | bc)% |" >> "$REPORT_FILE"
echo "| 警告 | $warning_skills | $(echo "scale=1; $warning_skills * 100 / $total_skills" | bc)% |" >> "$REPORT_FILE"
echo "| 错误 | $error_skills | $(echo "scale=1; $error_skills * 100 / $total_skills" | bc)% |" >> "$REPORT_FILE"
echo "" >> "$REPORT_FILE"

# 问题技能列表
echo "## 问题技能列表" >> "$REPORT_FILE"
echo "" >> "$REPORT_FILE"

if [ $error_skills -gt 0 ] || [ $warning_skills -gt 0 ]; then
    echo "### 需要关注的技能" >> "$REPORT_FILE"
    echo "" >> "$REPORT_FILE"
    
    for category_dir in $UNIFIED_DIR/*/; do
        category_name=$(basename "$category_dir")
        
        for skill_dir in $category_dir*/; do
            if [ ! -d "$skill_dir" ]; then
                continue
            fi
            
            skill_name=$(basename "$skill_dir")
            
            # 检查是否有问题
            if [ ! -f "$skill_dir/SKILL.md" ] || [ ! -f "$skill_dir/README.md" ]; then
                echo "- **$category_name/$skill_name**" >> "$REPORT_FILE"
                
                if [ ! -f "$skill_dir/SKILL.md" ]; then
                    echo "  - ❌ 缺少 SKILL.md" >> "$REPORT_FILE"
                fi
                
                if [ ! -f "$skill_dir/README.md" ]; then
                    echo "  - ❌ 缺少 README.md" >> "$REPORT_FILE"
                fi
            fi
        done
    done
else
    echo "所有技能验证通过！✅" >> "$REPORT_FILE"
fi

echo "" >> "$REPORT_FILE"
echo "---" >> "$REPORT_FILE"
echo "*报告生成时间：$(date '+%Y-%m-%d %H:%M:%S')*" >> "$REPORT_FILE"

# 输出总结
echo ""
echo "========================================"
echo "验证完成！"
echo "========================================"
echo ""
echo "总技能数：$total_skills"
echo "验证通过：$valid_skills ($(echo "scale=1; $valid_skills * 100 / $total_skills" | bc)%)"
echo "警告：$warning_skills ($(echo "scale=1; $warning_skills * 100 / $total_skills" | bc)%)"
echo "错误：$error_skills ($(echo "scale=1; $error_skills * 100 / $total_skills" | bc)%)"
echo ""
echo "报告已生成：$REPORT_FILE"
echo ""
