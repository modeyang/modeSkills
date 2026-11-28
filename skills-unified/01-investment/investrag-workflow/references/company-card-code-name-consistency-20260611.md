# 公司卡 code-first 之后仍需 name-consistency 校验（2026-06-11）

## 背景

抖音视频「制约内存的上游材料」入库时，Derive/Verify 已通过 hithink 核实：

- 江化微 = `603078.SH`

批量 patch 公司卡时，逻辑使用“股票代码优先定位公司卡”，但 INVESTRAG 公司目录中存在历史错误卡：

- `603078_江化微.md`（正确）
- `603078_合邦生物.md`（历史错误/陈旧卡，代码与公司名不一致）

仅按 code 命中会把江化微证据误写入 `603078_合邦生物.md`。

## 持久化规则

`code-first` 不是终点。公司卡 patch 必须满足：

1. hithink 核实后的 `code` 匹配。
2. 文件名或 frontmatter/body 中的公司简称也必须与核实公司名一致。
3. 如果同一 code 命中多个不同公司名卡：
   - 只 patch `code + name` 同时一致的卡。
   - 对 name 冲突卡视为历史错误/陈旧卡，禁止写入本次 evidence。
   - 若已误写，立即移除新增 evidence section。
4. 验证时不仅检查目标公司是否覆盖，还要全局搜索 evidence basename，确认没有出现在错误卡中。

## 推荐验证脚本片段

```python
import os, re
companies_dir = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies"
evidence = "douyin_7647775619018689838_storage_upstream_materials_extracted.md"
expected = {"603078": "江化微"}

wrong = []
for fn in os.listdir(companies_dir):
    if not fn.endswith(".md"):
        continue
    path = os.path.join(companies_dir, fn)
    txt = open(path, encoding="utf-8", errors="ignore").read()
    if evidence not in txt:
        continue
    m = re.match(r"(\d{6})_", fn)
    code = m.group(1) if m else None
    if code in expected and expected[code] not in fn and expected[code] not in txt[:5000]:
        wrong.append(fn)

assert not wrong, f"Evidence written to wrong company cards: {wrong}"
```

## 修复模式

用 regex 移除误写的当日 evidence section：

```python
pattern = r"\n\n## 2026-06-11 新增证据：存储上游材料涨价链\n\n- 来源：`01_sources/extracted/" + re.escape(evidence) + r"`.*?(?=\n\n## |\Z)"
new = re.sub(pattern, "", txt, flags=re.S)
```

不要删除历史错误卡本身；删除/迁移公司卡属于单独治理任务，需用户确认。