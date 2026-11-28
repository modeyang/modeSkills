# OCR公司名解析：KB证据交叉验证法

> 当OCR输出的公司名严重失真（"甫田电子"、"甫歼电子"），且phonetic/character matching无法确定正确公司时，用KB已有evidence做反向定位。

## 适用场景
- OCR文本含生僻字替代、笔画丢失、多字混淆（如"甬矽"→"甫田"）
- hithink按OCR原文查询返回0结果或错误公司
- 公司名无明确拼音线索（非谐音，是字形误读）

## 核心方法：KB evidence_refs 反查

### Step 1：提取OCR中的非公司线索
从OCR文本中提取**除公司名外**的可验证信息：
- 数字：产能（2000片/月）、市值目标（600亿）、营收（1亿美元）
- 技术参数：CoWoS-L、192层3D NAND
- 客户名：长鑫存储、长江存储
- 事件：IPO、送样验证

### Step 2：用线索在KB中grep
```bash
# 用容量/市值/技术关键词反向搜索
grep -ri "2000片/月" ~/INVESTRAG/02_knowledge/companies/ | head -5
grep -ri "CoWoS-L" ~/INVESTRAG/02_knowledge/companies/ | head -5
grep -ri "600亿" ~/INVESTRAG/02_knowledge/companies/ | head -5
```

### Step 3：从KB命中evidence提取真实公司名
```bash
# grep命中结果通常包含完整公司名+代码
# 例：688362_甬矽电子.md 中的 evidence_refs 含：
#   "华福电子-甬矽电子传统封装+CoWoS-L 2026规划2000片/月"
# → 确认"甫田电子"="甬矽电子"(688362)
```

### Step 4：hithink二次验证
```bash
python3 scripts/cli.py --query "甬矽电子 股票代码" --limit 3
# → 688362.SH 确认
```

## 实战案例（2026-06-19）

**OCR输出**："甫田电子"、"甫歼电子"
**OCR线索**：CoWoS-L 2000片/月、单片1万美元+、目标600亿、传统封装保底1亿美元
**KB grep**：`grep -ri "2000片/月" ~/INVESTRAG/02_knowledge/companies/` → 命中 `688362_甬矽电子.md`
**evidence确认**：已有evidence含"甬矽电子传统封装+CoWoS-L 2026规划2000片/月"
**结论**：甫田电子 = 甬矽电子 (688362)

## 为什么优于纯hithink查询

| 方法 | 甫田电子 | 甫歼电子 |
|------|---------|---------|
| hithink直接查 | 返回民德电子(300656) ❌ | 返回0结果 |
| KB evidence反查 | 命中甬矽电子(688362) ✅ | 同上 ✅ |

hithink对OCR错别字无容错能力（"甫田"不是任何真实公司的近似词），但KB中的evidence记录了同一来源的正确公司名+完整数据，可直接做反向映射。

## 注意事项
- KB grep必须用**数据特征**（产能/市值/技术参数）而非公司名，因为公司名本身就是错的
- 同一分钟的不同图片可能包含同一博主同一观点的不同OCR版本，验证时需cross-check
- 此方法依赖KB已有覆盖；对全新公司（KB中无任何记录）仍需web_search辅助
