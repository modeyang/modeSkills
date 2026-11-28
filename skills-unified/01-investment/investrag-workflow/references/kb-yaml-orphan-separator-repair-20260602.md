# KB 公司卡 YAML 结构性畸形：Orphan `---` 分隔符（2026-06-02 亨通光电 case）

**症状**：`yaml.safe_load(parts[1])` 报 "expected <block end> but found <scalar>" 或 "while scanning a block scalar"，但手动看 frontmatter 似乎没问题。

**根因**：文件存在 orphan `---` 分隔符，导致 body 内容被错误地纳入 frontmatter 解析范围，body 内的 markdown 语法（如 `> 来源：xxx`）被 YAML 解析器当作 block scalar。

## 实际案例

`600487_亨通光电.md` 文件结构（修复前）：

```
Line  1: ---
Line  2: summary: ""
Line  3-29: 正常 YAML frontmatter（含 confidence: S / confidence_reason）
Line 30: (空)
Line 31: ## Q1 2026 经营数据（2026-04-27更新）
Line 32: (空)
Line 33: > 来源：抖音@蛇口费雪和不二家 2026-04-27    ← body 内容
Line 34: (空)
... (大量 markdown body 内容)
Line 74: - **逻辑升级**：从"周期涨价"→...
Line 75: ---    ← 孤立分隔符！原本该在 line 30
Line 76: (空)
Line 77: # 亨通光电 (600487.SH)    ← 另一段 body
...
```

**为什么损坏**：
1. 第一次用 `split('---', 2)` 拆出 parts[1] = lines 2-74
2. parts[1] 末尾的 `> 来源：抖音@蛇口费雪和不二家 2026-04-27` 在 markdown body 中是引用块，但在 YAML 解析中 `>` 触发 block scalar 语法
3. yaml.safe_load 抛 `ScannerError: while scanning a block scalar ... expected a comment or a line break, but found '来'`

## 识别脚本

```python
def check_kb_yaml(path):
    with open(path, encoding='utf-8') as f:
        content = f.read()
    # 数 --- 出现次数
    sep_count = content.count('---')
    # 标准结构：开头 --- + 结尾 ---，总 2 个
    if sep_count > 2:
        print(f"⚠️ {path}: {sep_count} --- separators (suspect orphan)")
    try:
        parts = content.split('---', 2)
        yaml.safe_load(parts[1])
    except yaml.YAMLError as e:
        print(f"❌ {path}: YAML error: {str(e)[:120]}")
```

## 修复流程

### 方案 1：在正确位置插入 `---`（推荐）

在 frontmatter 真正结束处插入 `---`：

```python
old = '''confidence_reason: A股主板上市+行业龙头+集采限价上调+G.654.1卡位+多源证据链，今日涨停验证

## Q1 2026 经营数据（2026-04-27更新）'''

new = '''confidence_reason: A股主板上市+行业龙头+集采限价上调+G.654.1卡位+多源证据链，今日涨停验证
---

## Q1 2026 经营数据（2026-04-27更新）'''

content = content.replace(old, new)
with open(path, 'w', encoding='utf-8') as f:
    f.write(content)
```

### 方案 2：删除 orphan `---`

如果 `---` 出现在 line 75（已在 markdown body 中），删除它：

```python
old = '''- **逻辑升级**：从"周期涨价"→"切入AI算力基础设施长期供应链"
---

# 亨通光电 (600487.SH)'''

new = '''- **逻辑升级**：从"周期涨价"→"切入AI算力基础设施长期供应链"

# 亨通光电 (600487.SH)'''
```

## 防御

1. **写入 frontmatter 时，文件结尾的 `---` 必须紧跟 frontmatter 内容**，不要让 body 内容（如 `> 来源`、`- bullet`）出现在两个 `---` 之间
2. **用 execute_code + yaml.safe_load 全量验证**：每个公司卡 patch 后立即验证 `yaml.safe_load(parts[1])` 不抛异常
3. **批量 patch 前先扫描全部 `02_knowledge/companies/*.md`**，找出所有 `content.count('---') != 2` 的文件
4. **修复后立即重新 yaml.safe_load 验证**：`yaml.safe_load(parts[1])` 必须返回 dict 而非抛异常

## 实战场景

- **亨通光电(600487)**: 本次 cron 批次中，从 2026-06-02 久韭究财更新中新增证据时触发
- 原因：早期内容创建时未严格遵守 frontmatter 结构，body 第一段实际位于第二个 `---` 之前
- 修复：在 line 29 后插入 `---`（方案 1），消除 75 行的 orphan `---`
- 验证：`yaml.safe_load(parts[1])` 返回 dict 含 12 evidence_refs ✅

## 相关陷阱

- `references/yaml-frontmatter-corruption-sources-20260515.md` — `sources:` 数组含 markdown link 触发 ParserError
- `references/yaml-frontmatter-inline-array-corruption-20260521.md` — `- sources:` 孤立 key 混入 frontmatter
- `references/yaml-frontmatter-two-new-corruption-patterns-20260519.md` — wikilink / **bold** 损毁
