#!/usr/bin/env python3
"""
闪卡数据校验与修复工具
用法: python validate_data.py <json_file_path>
返回: 
  - 成功: 输出 "VALID" 并返回 exit code 0
  - 失败: 输出错误详情并返回 exit code 1
"""

import json
import re
import sys
import os

# 必需字段定义
REQUIRED_FIELDS = {
    "id": (int, "整数序号"),
    "category": (str, "分类名称"),
    "source": (str, "来源标签"),
    "question": (str, "问题内容"),
    "answer": (str, "答案内容"),
    "color": (str, "Hex颜色码"),
    "icon": (str, "Emoji图标")
}

LANGUAGE_FIELDS = {
    "hint": (str, "中文提示"),
    "word": (str, "英文单词")
}

DEFAULT_VALUES = {
    "color": "#3182ce",
    "icon": "📝",
    "source": "闪卡",
    "category": "Concept"
}

def clean_json_string(raw_str):
    """清洗 JSON 字符串，修复常见格式问题"""
    s = raw_str.strip()
    
    # 1. 移除 Markdown 代码块标记
    if s.startswith("```"):
        s = re.sub(r'^```[a-zA-Z]*\n?', '', s)
        s = re.sub(r'\n?```$', '', s)
    
    # 2. 尝试提取 JSON 数组部分 (处理前后有多余文字的情况)
    match = re.search(r'\[[\s\S]*\]', s)
    if match:
        s = match.group(0)
    
    # 3. 修复尾部逗号 (如 [{"a":1},] → [{"a":1}])
    s = re.sub(r',\s*]', ']', s)
    s = re.sub(r',\s*}', '}', s)
    
    # 4. 处理字符串值内部的真实换行符 (在双引号内的换行转为 \n)
    def fix_newlines_in_strings(match):
        content = match.group(1)
        # 将真实换行符替换为 \n 转义序列
        content = content.replace('\r\n', '\\n').replace('\r', '\\n').replace('\n', '\\n')
        return '"' + content + '"'
    
    # 匹配双引号包裹的字符串内容 (非贪婪，处理转义引号)
    s = re.sub(r'"((?:[^"\\]|\\.)*)(?:\n|\r\n|\r)((?:[^"\\]|\\.)*)"', 
               lambda m: '"' + m.group(1) + '\\n' + m.group(2) + '"', s)
    # 多次执行以处理多个换行
    for _ in range(5):
        new_s = re.sub(r'"((?:[^"\\]|\\.)*)(?:\n|\r\n|\r)((?:[^"\\]|\\.)*)"', 
                       lambda m: '"' + m.group(1) + '\\n' + m.group(2) + '"', s)
        if new_s == s:
            break
        s = new_s
    
    return s.strip()

def diagnose_json_error(raw_str):
    """诊断 JSON 错误的具体原因，给出修复建议"""
    hints = []
    
    # 检查是否有未转义的 ASCII 双引号在字符串值中
    # 模式: "xxx"yyy" - 引号后紧跟非 JSON 结构字符
    if re.search(r':\s*"[^"]*"[^",\}\]\s]', raw_str):
        hints.append('内容中可能包含未转义的英文双引号 "，请改用中文单引号 \u2018\u2019')
    
    # 检查未转义的反斜杠 (如 \U, \n 不是换行而是路径)
    if re.search(r'\\[^"\\\/bfnrtu]', raw_str):
        hints.append('内容中可能包含未转义的反斜杠 \\，请使用 \\\\ 双反斜杠')
    
    # 检查真实换行符在字符串内
    if re.search(r'"[^"]*\n[^"]*"', raw_str.replace('\\n', '')):
        hints.append('字符串内包含真实换行符，请使用 \\n 代替')
    
    return hints

def try_parse_json(raw_str):
    """尝试多种方式解析 JSON"""
    # 第一次尝试：直接解析
    cleaned = clean_json_string(raw_str)
    try:
        return json.loads(cleaned), None
    except json.JSONDecodeError as e:
        first_error = str(e)
    
    # 第二次尝试：替换单引号为双引号
    try:
        fixed = re.sub(r"(?<!\\)'", '"', cleaned)
        return json.loads(fixed), None
    except json.JSONDecodeError:
        pass
    
    # 第三次尝试：更激进的修复
    try:
        # 尝试修复未转义的换行符
        fixed = cleaned.replace('\n', '\\n').replace('\r', '')
        # 但保留 JSON 结构中的换行
        fixed = re.sub(r'\\n\s*(["\[\]\{\},:])', lambda m: '\n' + m.group(1), fixed)
        return json.loads(fixed), None
    except json.JSONDecodeError:
        pass
    
    # 所有尝试都失败，进行诊断
    hints = diagnose_json_error(raw_str)
    if hints:
        error_msg = first_error + "\n\n可能的原因:\n" + "\n".join(f"  - {h}" for h in hints)
        return None, error_msg
    
    return None, first_error

def normalize_quotes(text):
    """将中文双引号替换为单引号，避免与 JSON 引号混淆"""
    if not isinstance(text, str):
        return text
    # 中文双引号 → 中文单引号
    # U+201C " → U+2018 '
    # U+201D " → U+2019 '
    text = text.replace('\u201c', '\u2018').replace('\u201d', '\u2019')
    # 全角双引号 U+FF02 → 中文单引号
    text = text.replace('\uff02', '\u2019')
    return text

def normalize_newlines(text):
    """将字面量 \\n 转换为真实换行符"""
    if not isinstance(text, str):
        return text
    # 字面量 \n (两个字符: 反斜杠+n) → 真实换行符
    # 注意: JSON 解析后, \\n 变成字面量 \n
    text = text.replace('\\n', '\n')
    return text

def validate_card(card, index):
    """校验并修复单张卡片"""
    errors = []
    warnings = []
    
    if not isinstance(card, dict):
        return None, [f"卡片 {index+1}: 不是有效的 JSON 对象"], []
    
    # 预处理：规范化所有字符串字段的引号和换行符
    for field in ['question', 'answer', 'hint', 'source']:
        if field in card and isinstance(card[field], str):
            original = card[field]
            # 1. 修复引号
            card[field] = normalize_quotes(card[field])
            # 2. 修复换行符 (字面量 \n → 真实换行)
            card[field] = normalize_newlines(card[field])
            if card[field] != original:
                if '\\n' in original:
                    warnings.append(f"卡片 {index+1}: 字段 '{field}' 中的字面量 \\\\n 已转换为真实换行")
                else:
                    warnings.append(f"卡片 {index+1}: 字段 '{field}' 中的中文双引号已替换为单引号")
    
    # 检查并修复必需字段
    for field, (field_type, desc) in REQUIRED_FIELDS.items():
        if field not in card or card[field] is None:
            if field in DEFAULT_VALUES:
                card[field] = DEFAULT_VALUES[field]
                warnings.append(f"卡片 {index+1}: 字段 '{field}' 缺失，已填充默认值")
            else:
                errors.append(f"卡片 {index+1}: 缺少必需字段 '{field}' ({desc})")
        elif isinstance(card[field], str) and card[field].strip() == "":
            if field in DEFAULT_VALUES:
                card[field] = DEFAULT_VALUES[field]
                warnings.append(f"卡片 {index+1}: 字段 '{field}' 为空，已填充默认值")
            else:
                errors.append(f"卡片 {index+1}: 字段 '{field}' 不能为空")
    
    # 确保 id 是整数
    if "id" in card:
        try:
            card["id"] = int(card["id"])
        except (ValueError, TypeError):
            card["id"] = index + 1
            warnings.append(f"卡片 {index+1}: id 格式错误，已修复为 {index+1}")
    
    # 语言类卡片额外校验
    if card.get("category") == "Language":
        for field, (field_type, desc) in LANGUAGE_FIELDS.items():
            if field not in card or not card[field]:
                errors.append(f"卡片 {index+1}: 语言类卡片缺少 '{field}' ({desc})")
    
    # 校验 color 格式
    if "color" in card and card["color"]:
        if not re.match(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$', card["color"]):
            card["color"] = DEFAULT_VALUES["color"]
            warnings.append(f"卡片 {index+1}: color 格式错误，已修复为默认颜色")
    
    return card, errors, warnings

def validate_and_fix(json_file_path):
    """主校验函数"""
    # 读取文件
    try:
        with open(json_file_path, 'r', encoding='utf-8') as f:
            raw_data = f.read()
    except FileNotFoundError:
        return False, f"文件不存在: {json_file_path}", None
    except Exception as e:
        return False, f"文件读取错误: {e}", None
    
    # 解析 JSON
    data, parse_error = try_parse_json(raw_data)
    if data is None:
        return False, f"JSON 解析失败: {parse_error}", None
    
    # 校验数据结构
    if not isinstance(data, list):
        return False, "数据格式错误: 应为 JSON 数组 []", None
    
    if len(data) == 0:
        return False, "数据为空: 至少需要 1 张闪卡", None
    
    # 逐张校验并修复
    all_errors = []
    all_warnings = []
    fixed_cards = []
    
    for i, card in enumerate(data):
        fixed_card, errors, warnings = validate_card(card, i)
        if fixed_card:
            fixed_cards.append(fixed_card)
        all_errors.extend(errors)
        all_warnings.extend(warnings)
    
    # 输出警告
    for w in all_warnings:
        print(f"[WARN] {w}")
    
    # 如果有错误
    if all_errors:
        error_msg = "数据校验失败:\n" + "\n".join(f"  - {e}" for e in all_errors)
        return False, error_msg, None
    
    # 校验通过，写回修复后的数据
    if all_warnings:
        with open(json_file_path, 'w', encoding='utf-8') as f:
            json.dump(fixed_cards, f, ensure_ascii=False, indent=2)
        print(f"[INFO] 已自动修复 {len(all_warnings)} 处问题")
    
    return True, f"校验通过: {len(fixed_cards)} 张闪卡", fixed_cards

def main():
    if len(sys.argv) < 2:
        print("用法: python validate_data.py <json_file_path>")
        sys.exit(1)
    
    json_file_path = sys.argv[1]
    success, message, data = validate_and_fix(json_file_path)
    
    print(message)
    
    if success:
        print("VALID")
        sys.exit(0)
    else:
        print("INVALID")
        sys.exit(1)

if __name__ == "__main__":
    main()
