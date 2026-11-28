# mmx vision JSON parse / hithink fallback / YAML corruption（2026-05-17）

三个同批次新陷阱，入库后立即更新至 SKILL.md gotchas section。

---

## 1. `mmx vision describe` JSON parse 失败

**症状**：`mmx vision describe` exit 0，但 `python3 -c "import json,sys; json.load(sys.stdin)"` 抛出 `JSONDecodeError: Expecting value`。

**根因**：stdout 为空（`d.get('content','NO CONTENT')` 返回空），但 JSON 本身是完整有效输出。`json.load()` 读取到空输入时在首字符就失败。

**正确流程**：
```bash
# ❌ 错误：直接 json.load 可能失败
mmx vision describe --image "$img" --prompt "..." 2>&1 | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['content'])"

# ✅ 正确：先用 python 捕获异常再处理
timeout 45 mmx vision describe --image "$img" --prompt "..." 2>&1 | python3 -c "
import json,sys
text = sys.stdin.read()
try:
    d = json.loads(text)
    print(d.get('content','NO CONTENT'))
except:
    print('PARSE_ERROR:', text[:200])
"
```

**判断标准**：exit 0 但无输出 → 直接读取原始文本（不要 json.load），用 `mmx vision describe ... 2>&1` 获取完整输出后逐字符检查。

---

## 2. hithink-basicinfo-query CLI 全部返回"查询失败"时用KB目录替代

**症状**：所有公司的 hithink 查询返回"查询失败"，无法通过 API 验证股票代码。

**根因**：hithink CLI API key 失效或网络问题（CLI 层面而非脚本层面）。

**验证 fallback**：直接扫描 KB 公司卡目录：
```bash
ls ~/INVESTRAG/02_knowledge/companies/ | grep -i "公司简称"
```

**优势**：KB 公司卡目录已有 ~280 个公司卡，常见股票代码均已沉淀，比 hithink 更快且不依赖外部 API。

**使用场景**：Verify 步骤中验证公司代码时，**优先用 KB 目录**而非 hithink CLI。

---

## 3. 艾森股份(688720) YAML frontmatter `|sources:` 块标量损坏

**症状**：`yaml.safe_load()` 抛出 `while scanning a block scalar, expected chomping or indentation indicators`。

**根因**：历史写入时使用了 `|sources:` 语法（YAML 块标量），但 `|` 后立即跟 `sources:` 导致 YAML 解析器把 `sources` 视为标量锚点而非字段名。

**正确 YAML 写法**：`sources:` (行标量) 或 `- ` 列表项，不要用 `|`。

**修复方法**：
```python
# 先字符串替换，再 yaml.safe_load
new_content = content.replace('|sources:', 'sources:')
with open(found, 'w') as f:
    f.write(new_content)
```

**识别脚本**：
```python
import yaml, sys
path = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies/688720_艾森股份.md"
try:
    parts = open(path).read().split('---', 2)
    yaml.safe_load(parts[1])
    print("OK")
except yaml.ParserError as e:
    print(f"CORRUPTED: {e}")
```

**本批次案例**：2026-05-17 处理时，艾森股份(688720)公司卡 patch 失败，日志显示 `while scanning a block scalar, expected chomping or indentation indicators`。修复方式：`content.replace('|sources:', 'sources:')` 后 patch 成功。
