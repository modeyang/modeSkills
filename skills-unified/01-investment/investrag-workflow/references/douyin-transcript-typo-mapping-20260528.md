# 抖音语音转写错别字映射（2026-05-28 新增）

## 与OCR错读的区分

| 类型 | 来源 | 错误模式 | 发现场景 |
|------|------|---------|---------|
| **语音转写错别字** | 抖音视频转写 | 同音字替代（奇→齐、盛→圣） | Derive/Verify 阶段 |
| **OCR错读** | 微信图片OCR | 字符识别错误（宇→字、创→仓） | 抽取笔记阶段 |

## 已确认的抖音语音转写错别字

| 转写稿名称 | 正确名称 | 正确代码 | 发现场景 |
|-----------|---------|---------|---------|
| 天奇锂业 | 天齐锂业 | 002466.SZ | 久韭究财_津巴布韦锂矿政策_20260528 |
| 圣新锂能 | 盛新锂能 | 002240.SZ | 久韭究财_津巴布韦锂矿政策_20260528 |

## 正确流程

每个从抖音转写稿中提取的公司名都必须过 hithink 核实：

```python
# Derive 后，Verify 前，所有公司名逐一 hithink 核实
companies_raw = ["天奇锂业", "圣新锂能", "雅化集团", "华友钴业", "中矿资源", "盐湖股份"]
verified = {}
for name in companies_raw:
    result = subprocess.run(
        ["python3", "scripts/cli.py", "--query", name, "--limit", "5"],
        capture_output=True, text=True,
        cwd="~/agent_knb/skills/hithink-basicinfo-query"
    )
    data = json.loads(result.stdout)
    if data["code_count"] > 0:
        verified[name] = data["datas"][0]  # {"股票代码": "002466.SZ", "股票简称": "天齐锂业"}
    else:
        print(f"❌ {name} — 未找到对应股票")
```

## 验证检查清单

- Derive 后、Verify 前：所有从转写稿提取的公司名逐一过 hithink
- 不能只验证"看起来可能有错的"公司 — 转写稿无错字不代表公司存在
- 所有公司必须 hithink 核实通过才能用于 Signal 标的分层
- 未核实通过的公司：标注"❓待核实"，不写入 Signal

> 📝 发现新的语音转写错别字时，同步更新至此文件