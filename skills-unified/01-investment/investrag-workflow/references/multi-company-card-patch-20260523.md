# 同公司名多KB卡 patch 场景（2026-05-23）

## 背景

同一公司名在 KB 中存在多个公司卡（不同股票代码），OCR 内容只提到公司名不含代码，导致 patch 时只更新了其中一个。

## 实战案例：福晶科技

KB 中存在两个福晶科技公司卡：
- `002046_福晶科技.md`（高盛研报首推，材料端双核心之一）
- `002222_福晶科技.md`（雪球四剑客引用，旋光片断供逻辑）

今天光隔离器图片提及"福晶科技"，第一次 patch 只更新了 002222 卡，漏掉了 002046 卡。

## 防御流程

### 第一步：Verify 后检查所有匹配

```python
import os

companies_dir = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies"
name = "福晶科技"  # OCR 输出或 extracted 中的公司名

matches = [f for f in os.listdir(companies_dir) if name.lower() in f.lower()]
# 可能返回：['002046_福晶科技.md', '002222_福晶科技.md', '002222_福晶科技_analysis.md']
print(f"Found {len(matches)} cards for '{name}': {matches}")
```

### 第二步：patch 所有匹配卡

```python
new_evidence = "01_sources/extracted/asset_1929_微信图片_20260523192939_172948_2154.md [2026-05-23] 光隔离器弹性首推 - 福晶科技"

for card in matches:
    if card.endswith('_analysis.md'):
        continue  # 跳过分析文件，只 patch 公司卡
    path = os.path.join(companies_dir, card)
    # execute_code 重建完整文件方式 patch
    with open(path) as f:
        content = f.read()
    parts = content.split('---', 2)
    frontmatter = yaml.safe_load(parts[1])
    frontmatter.setdefault('evidence_refs', []).append(new_evidence)
    frontmatter['updated'] = '2026-05-23'
    with open(path, 'w') as f:
        f.write('---\n' + yaml.dump(frontmatter, allow_unicode=True) + '---\n' + parts[2])
    print(f"Patched: {card}")
```

### 第三步：验证所有卡都包含新证据

```python
for card in matches:
    if card.endswith('_analysis.md'):
        continue
    path = os.path.join(companies_dir, card)
    with open(path) as f:
        content = f.read()
    has_evidence = new_evidence in content
    print(f"  {'✅' if has_evidence else '❌'} {card}: {'has' if has_evidence else 'MISSING'} evidence")
```

## 已知同公司名多卡场景

| 公司名 | 代码1 | 代码2 | 原因 |
|--------|-------|-------|------|
| 福晶科技 | 002046 | 002222 | KB历史建卡时期不同，主体为同一公司 |
| 天孚通信 | 300394 | 688383（错读） | OCR 误读导致建错卡，需清理 |
| 中际旭创 | 300308 | - | 正常情况（其他均为误读） |

## 相关 SKILL.md 陷阱

- `investrag-workflow` SKILL.md — "同公司名多个KB卡" 陷阱（2026-05-23 新增）
- `references/ocr-company-name-misread-patterns.md` — OCR 错读模式
- `references/kb-company-naming-two-patterns-20260521.md` — code-first vs name-first 命名规律