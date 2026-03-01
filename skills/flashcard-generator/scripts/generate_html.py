import json
import re
import sys
import os

# 必需字段定义
REQUIRED_FIELDS = ["id", "category", "source", "question", "answer", "color", "icon"]
LANGUAGE_REQUIRED_FIELDS = ["hint", "word"]  # 语言类额外必需字段

def validate_flashcard(card, index):
    """校验单张闪卡数据格式，返回错误列表"""
    errors = []
    
    # 检查必需字段
    for field in REQUIRED_FIELDS:
        if field not in card:
            errors.append(f"卡片 {index+1}: 缺少必需字段 '{field}'")
        elif card[field] is None or (isinstance(card[field], str) and card[field].strip() == ""):
            errors.append(f"卡片 {index+1}: 字段 '{field}' 不能为空")
    
    # 语言类卡片额外校验
    if card.get("category") == "Language":
        for field in LANGUAGE_REQUIRED_FIELDS:
            if field not in card:
                errors.append(f"卡片 {index+1}: 语言类卡片缺少必需字段 '{field}'")
            elif card[field] is None or (isinstance(card[field], str) and card[field].strip() == ""):
                errors.append(f"卡片 {index+1}: 语言类卡片字段 '{field}' 不能为空")
    
    # 校验 color 格式 (Hex)
    if "color" in card and card["color"]:
        color = card["color"]
        if not re.match(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$', color):
            errors.append(f"卡片 {index+1}: color 格式错误，应为 Hex 颜色码 (如 #e53e3e)")
    
    return errors

def validate_flashcards(data):
    """校验整个闪卡数组，返回所有错误"""
    all_errors = []
    
    if not isinstance(data, list):
        return ["数据格式错误: 应为 JSON 数组 []"]
    
    if len(data) == 0:
        return ["数据为空: 至少需要 1 张闪卡"]
    
    for i, card in enumerate(data):
        if not isinstance(card, dict):
            all_errors.append(f"卡片 {i+1}: 应为 JSON 对象 {{}}")
            continue
        errors = validate_flashcard(card, i)
        all_errors.extend(errors)
    
    return all_errors

def generate_html(topic, count, json_file_path):
    # 1. 路径配置
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    template_path = os.path.join(base_dir, 'assets', 'card.html')
    
    output_dir = "user-data"
    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "flashcards.html")

    # 2. 读取 JSON 数据文件
    try:
        with open(json_file_path, 'r', encoding='utf-8') as f:
            raw_data = f.read().strip()
            
        # 3. 数据清洗: 移除 Markdown 代码块标记
        if raw_data.startswith("```"):
            raw_data = re.sub(r'^```[a-zA-Z]*\n?', '', raw_data)
            raw_data = re.sub(r'\n?```$', '', raw_data)
        
        json_data_str = raw_data.strip()
        
    except FileNotFoundError:
        print(f"Error: JSON data file not found at {json_file_path}")
        sys.exit(1)

    # 4. 读取模板
    try:
        with open(template_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        print(f"Error: Template file not found at {template_path}")
        sys.exit(1)

    # 5. 替换 Title (固定为"闪卡")
    content = re.sub(r'<title>.*?</title>', '<title>闪卡</title>', content)

    # 6. 解析并校验 JSON
    try:
        json_obj = json.loads(json_data_str)
        
        # 数据格式校验
        validation_errors = validate_flashcards(json_obj)
        
        if validation_errors:
            print("数据格式校验失败:")
            for err in validation_errors:
                print(f"  - {err}")
            
            # 生成错误提示卡片
            error_detail = "\\n".join(validation_errors[:5])  # 最多显示5条错误
            if len(validation_errors) > 5:
                error_detail += f"\\n...还有 {len(validation_errors) - 5} 条错误"
            
            error_data = [{
                "id": 1, 
                "category": "Error", 
                "source": "数据校验", 
                "question": "闪卡数据格式不完整", 
                "answer": f"请检查以下问题:\\n{error_detail}", 
                "color": "#e53e3e", 
                "icon": "⚠️"
            }]
            safe_json_str = json.dumps(error_data, ensure_ascii=False, indent=4)
        else:
            safe_json_str = json.dumps(json_obj, ensure_ascii=False, indent=4)
            print(f"数据校验通过: {len(json_obj)} 张闪卡")
            
    except json.JSONDecodeError as e:
        print(f"Error: JSON 解析失败. {e}")
        print(f"原始内容片段: {json_data_str[:200]}...")
        
        error_data = [{
            "id": 1, 
            "category": "Error", 
            "source": "JSON解析", 
            "question": "数据解析失败", 
            "answer": f"JSON 格式错误:\\n{str(e)}\\n\\n请确保生成的数据是合法的 JSON 数组。", 
            "color": "#e53e3e", 
            "icon": "⚠️"
        }]
        safe_json_str = json.dumps(error_data, ensure_ascii=False, indent=4)

    # 7. 执行替换
    placeholder = "const flashcards = {{FLASHCARDS_DATA}};"
    replacement = f"const flashcards = {safe_json_str};"
    
    if placeholder in content:
        content = content.replace(placeholder, replacement)
    else:
        print("Warning: Placeholder not found, trying regex fallback...")
        pattern2 = r"const\s+flashcards\s*=\s*\{\{FLASHCARDS_DATA\}\};"
        pattern = r"const\s+flashcards\s*=\s*\[.*?\];"
        
        if re.search(pattern2, content):
            content = re.sub(pattern2, replacement, content)
        elif re.search(pattern, content, re.DOTALL):
            content = re.sub(pattern, replacement, content, flags=re.DOTALL)
        else:
            print("Error: Could not find data injection point in template.")
            sys.exit(1)

    # 8. 写入结果文件
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(content)

    print(f"Successfully generated: {output_path}")
    return output_path

if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python generate_html.py <topic> <count> <json_file_path>")
        sys.exit(1)
    
    topic = sys.argv[1]
    count = sys.argv[2]
    json_file_path = sys.argv[3]
    
    generate_html(topic, count, json_file_path)
