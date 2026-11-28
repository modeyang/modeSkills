# KB Verify 优先级链 + 公司卡命名规律（2026-05-21 实测）

## 核心教训

本次 OCR 图片入库时，hithink-basicinfo-query 因 IWENCAI_API_KEY 不可用无法核实公司名，被迫使用 KB 公司目录搜索作为 Verify Fallback，结果发现：

1. **KB 公司卡命名不统一**：仕佳光子公司卡文件名为 `仕佳光子.md`（name-first），而非预期的 `688313_仕佳光子.md`（code-first）
2. **code 字段可能为空或错误**：仕佳光子公司卡 frontmatter 中 `code: 未上市（非上市公司）`，但实际为688313上市公司
3. **Verify 通过后应同步修正 KB 公司卡**：将错误 code 字段更新为正确值

## Verify 优先级链（2026-05-21 实测）

| 优先级 | 方法 | 适用场景 |
|--------|------|---------|
| **1. KB公司目录搜索** | `ls \| grep -i "公司简称"` | IWENCAI_API_KEY 不可用时；快速检查公司是否在KB中 |
| **2. KB全文本搜索** | `grep -ri "公司名" ~/INVESTRAG/02_knowledge/companies/` | KB目录无结果时；需要找含公司名的文件 |
| **3. hithink-basicinfo-query** | `python3 scripts/cli.py --query "公司名"` | API key 可用时；需要获取精确股票代码 |

```bash
# 优先级1：KB公司目录搜索（最快，IWENCAI_API_KEY不可用时首选）
ls /Users/yanggenxing/INVESTRAG/02_knowledge/companies/ | grep -i "仕佳光子"
# 输出: 仕佳光子.md ✅（文件存在则公司在KB中）

# 优先级2：KB全文本搜索
grep -ri "688313" /Users/yanggenxing/INVESTRAG/02_knowledge/companies/ | head -3

# 优先级3：hithink-cli
cd ~/agent_knb/skills/hithink-basicinfo-query
python3 scripts/cli.py --query "仕佳光子" --limit 5
```

## KB 公司卡命名规律（易错点）

KB 公司卡文件名存在多种命名模式，验证时必须用公司简称搜索：

| 公司 | 正确文件名 | 错误搜索方式 |
|------|-----------|-------------|
| 仕佳光子 | `仕佳光子.md` | ❌ `ls \| grep 688313` |
| 中际旭创 | `中际旭创_300308.md` 或 `300308_中际旭创.md` | grep 两 |
| 联动科技 | `301369_联动科技.md` | ✅ `ls \| grep -i "联动"` |

**防御原则**：
1. 搜索公司卡时**永远用公司简称 grep**，不要用代码 grep
2. 找到公司卡后，检查 frontmatter 的 `code:` 字段是否正确
3. 如果 code 字段错误（如"未上市"），在 patch evidence_refs 时同步修正

## patch 后同步修正 code 字段

当 Verify 发现 KB 公司卡 code 字段错误时，在 execute_code 重建文件时一并修正：

```python
import yaml

path = "/Users/yanggenxing/INVESTRAG/02_knowledge/companies/仕佳光子.md"
with open(path) as f:
    content = f.read()

parts = content.split('---', 2)
fm = yaml.safe_load(parts[1])

# 修正 code 字段
fm["code"] = "688313.SH"  # 从"未上市（非上市公司）"修正

# 同时追加 evidence_refs
fm.setdefault("evidence_refs", []).append("01_sources/extracted/asset_2357S_微信图片_20260520235754_170842_2154.png.md [2026-05-20] ...")
fm.setdefault("sources", []).append("微信图片_20260520235754_170842_2154.png [2026-05-20] ...")
fm["updated"] = "2026-05-21"

with open(path, 'w') as f:
    f.write('---\n' + yaml.dump(fm, allow_unicode=True) + '---\n' + parts[2])
```

## 本次验证结果

| 公司 | KB文件名 | 原code字段 | 验证结果 | 修正值 |
|------|---------|-----------|---------|--------|
| 仕佳光子 | 仕佳光子.md | 未上市（非上市公司）| ✅ 688313.SH | 688313.SH |
| 联动科技 | 301369_联动科技.md | 301369.SZ | ✅ 核实通过 | 无需修正 |
| 卓胜微 | 300782_卓胜微_芯卓.md | 300782.SZ | ✅ 核实通过 | 无需修正 |
| 中微公司 | 688012_中微公司.md | 688012.SH | ✅ 核实通过 | 无需修正 |
