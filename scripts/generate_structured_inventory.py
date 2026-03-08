#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
技能清单生成器 - 结构化版本
从 skills_raw_list.md 提取信息，生成结构化的 CSV 和 Markdown 表格
"""

import re
import csv
from pathlib import Path
from datetime import datetime

def parse_raw_list(raw_file):
    """解析原始技能清单文件"""
    skills = []
    current_skill = {}
    
    with open(raw_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # 分割技能块
    skill_blocks = re.split(r'\n### ', content)
    
    for block in skill_blocks[1:]:  # 跳过第一个标题
        lines = block.strip().split('\n')
        skill_name = lines[0].strip()
        
        current_skill = {
            'name': skill_name,
            'source': '',
            'path': '',
            'description': '',
            'dependencies': '',
            'has_readme': False,
            'file_count': 0,
            'category': '待分类'
        }
        
        for line in lines[1:]:
            if '**来源**:' in line:
                current_skill['source'] = line.split('**来源**:')[1].strip()
            elif '**路径**:' in line:
                current_skill['path'] = line.split('**路径**:')[1].strip()
            elif '**描述**:' in line:
                desc = line.split('**描述**:')[1].strip()
                current_skill['description'] = desc[:150] + '...' if len(desc) > 150 else desc
            elif '**依赖**:' in line:
                deps = line.split('**依赖**:')[1].strip()
                current_skill['dependencies'] = deps[:100] + '...' if len(deps) > 100 else deps
            elif '**文档**:' in line and 'README.md' in line:
                current_skill['has_readme'] = True
            elif '**文件数**:' in line:
                try:
                    current_skill['file_count'] = int(line.split('**文件数**:')[1].strip())
                except:
                    current_skill['file_count'] = 0
        
        if current_skill['name']:
            skills.append(current_skill)
    
    return skills

def auto_categorize(skill_name, description):
    """自动分类技能"""
    name_lower = skill_name.lower()
    desc_lower = description.lower()
    
    # 投资分析类
    invest_keywords = ['stock', 'invest', 'trade', 'market', 'portfolio', 'risk', 'finance', 'a 股', '股票', '投资', '交易', '量化', '板块', '行情', '资金', '财务']
    if any(kw in name_lower or kw in desc_lower for kw in invest_keywords):
        return '01-投资分析'
    
    # 内容提取类
    extract_keywords = ['douyin', 'tiktok', 'wechat', 'weixin', 'article', 'extract', 'parser', 'video', 'youtube', 'bilibili', 'xiaohongshu', 'ocr', 'watermark', '抖音', '微信', '文章', '视频', '解析', '去水印']
    if any(kw in name_lower or kw in desc_lower for kw in extract_keywords):
        return '02-内容提取'
    
    # Agent 框架类
    agent_keywords = ['agent', 'multi-agent', 'proactive', 'self-improv', 'planning', 'browser', 'orchestrat']
    if any(kw in name_lower or kw in desc_lower for kw in agent_keywords):
        return '03-Agent 框架'
    
    # 内容创作类
    creation_keywords = ['design', 'frontend', 'image', 'generation', 'flashcard', 'writer', 'creation', 'publisher', 'design', 'canvas', 'TTS', 'ASR']
    if any(kw in name_lower or kw in desc_lower for kw in creation_keywords):
        return '04-内容创作'
    
    # MCP 工具类
    mcp_keywords = ['mcp', 'builder', 'tool']
    if any(kw in name_lower or kw in desc_lower for kw in mcp_keywords):
        return '05-MCP 工具'
    
    # 工具类
    tool_keywords = ['skill', 'manager', 'search', 'reader', 'notebooklm', 'obsidian', 'getnote', 'zlibrary', 'bird', 'cli', 'tavily', 'jina', 'web', 'json', 'huagong', 'evomap', 'tikhub', 'find', 'qmd']
    if any(kw in name_lower or kw in desc_lower for kw in tool_keywords):
        return '06-工具类'
    
    return '07-其他'

def generate_csv(skills, output_file):
    """生成 CSV 文件"""
    with open(output_file, 'w', newline='', encoding='utf-8-sig') as f:
        fieldnames = ['序号', '技能名称', '来源目录', '分类', '功能描述', '依赖', '是否有 README', '文件数', '评分', '等级', '状态', '备注']
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        
        writer.writeheader()
        for i, skill in enumerate(skills, 1):
            category = auto_categorize(skill['name'], skill['description'])
            writer.writerow({
                '序号': i,
                '技能名称': skill['name'],
                '来源目录': skill['source'],
                '分类': category,
                '功能描述': skill['description'],
                '依赖': skill['dependencies'],
                '是否有 README': '✅' if skill['has_readme'] else '❌',
                '文件数': skill['file_count'],
                '评分': '-',
                '等级': '-',
                '状态': '待评估',
                '备注': ''
            })

def generate_markdown_table(skills, output_file):
    """生成 Markdown 表格"""
    # 按分类分组
    categories = {}
    for skill in skills:
        category = auto_categorize(skill['name'], skill['description'])
        if category not in categories:
            categories[category] = []
        categories[category].append(skill)
    
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write("# 技能清单 - 结构化版本\n\n")
        f.write(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"**总计**: {len(skills)} 个技能\n\n")
        
        # 统计
        f.write("## 统计概览\n\n")
        f.write("| 分类 | 技能数量 | 有 README | 无 README |\n")
        f.write("|------|---------|----------|----------|\n")
        for cat in sorted(categories.keys()):
            cat_skills = categories[cat]
            has_readme = sum(1 for s in cat_skills if s['has_readme'])
            f.write(f"| {cat} | {len(cat_skills)} | {has_readme} | {len(cat_skills) - has_readme} |\n")
        f.write("\n")
        
        # 详细列表
        f.write("## 详细清单\n\n")
        for cat in sorted(categories.keys()):
            f.write(f"### {cat}\n\n")
            f.write("| # | 技能名称 | 来源 | 功能描述 | 依赖 | README | 文件数 | 状态 |\n")
            f.write("|---|---------|------|---------|------|--------|--------|------|\n")
            
            for i, skill in enumerate(categories[cat], 1):
                desc = skill['description'][:50] + '...' if len(skill['description']) > 50 else skill['description']
                deps = skill['dependencies'][:30] + '...' if len(skill['dependencies']) > 30 else skill['dependencies']
                readme = '✅' if skill['has_readme'] else '❌'
                f.write(f"| {i} | {skill['name']} | {skill['source']} | {desc} | {deps} | {readme} | {skill['file_count']} | 待评估 |\n")
            
            f.write("\n")
        
        # 重复技能标记
        f.write("## 重复技能识别\n\n")
        f.write("以下技能在两个目录中重复存在：\n\n")
        
        # 查找重复
        name_sources = {}
        for skill in skills:
            name = skill['name'].lower()
            if name not in name_sources:
                name_sources[name] = []
            name_sources[name].append(skill['source'])
        
        duplicates = {name: sources for name, sources in name_sources.items() if len(sources) > 1}
        
        if duplicates:
            f.write("| 技能名称 | skills/ | tx_skills/ | 处理建议 |\n")
            f.write("|---------|---------|------------|---------|\n")
            for name, sources in duplicates.items():
                f.write(f"| {name} | {'✅' if 'skills' in sources else '❌'} | {'✅' if 'tx_skills' in sources else '❌'} | 需对比合并 |\n")
        else:
            f.write("未发现重复技能。\n")

def main():
    raw_file = '/root/modeSkills/skills_raw_list.md'
    csv_file = '/root/modeSkills/skills_inventory_structured.csv'
    md_file = '/root/modeSkills/skills_inventory_structured.md'
    
    print("🔍 解析原始技能清单...")
    skills = parse_raw_list(raw_file)
    print(f"✅ 解析完成，共 {len(skills)} 个技能")
    
    print("\n📊 生成 CSV 文件...")
    generate_csv(skills, csv_file)
    print(f"✅ CSV 已生成：{csv_file}")
    
    print("\n📝 生成 Markdown 表格...")
    generate_markdown_table(skills, md_file)
    print(f"✅ Markdown 已生成：{md_file}")
    
    # 统计
    categories = {}
    for skill in skills:
        cat = auto_categorize(skill['name'], skill['description'])
        categories[cat] = categories.get(cat, 0) + 1
    
    print("\n📊 分类统计:")
    for cat in sorted(categories.keys()):
        print(f"  {cat}: {categories[cat]} 个技能")
    
    # 查找重复
    name_sources = {}
    for skill in skills:
        name = skill['name'].lower()
        if name not in name_sources:
            name_sources[name] = []
        name_sources[name].append(skill['source'])
    
    duplicates = {name: sources for name, sources in name_sources.items() if len(sources) > 1}
    if duplicates:
        print(f"\n⚠️  发现 {len(duplicates)} 个重复技能:")
        for name in duplicates:
            print(f"  - {name}")

if __name__ == '__main__':
    main()
