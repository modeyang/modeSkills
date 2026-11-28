# KB Pull/Research Mode — 知识库研究查询模式（2026-05-26 新增）

## 触发条件

用户提问属于以下类型时，走 Pull 模式（而非 Ingest workflow）：

- "分析XXX的投资逻辑"
- "XXX现在能买吗"
- "给我一个持仓/自选股的分析"
- "基于知识库分析YYY"
- 任何要求**从已有KB内容推导投资建议**的请求

## 与 Ingest Mode 的区别

| 维度 | Ingest Mode（入库模式） | Pull Mode（研究模式） |
|------|----------------------|---------------------|
| 输入 | 新内容（推文/微信/视频） | 用户直接提问 |
| 方向 | 内容 → KB | KB+数据 → 回答 |
| 目标 | 抽取+入库 | 综合+建议 |
| 产出 | raw/extracted/信号 | 投资观点+建议 |
| 工具 | 转写/OCR/parse | KB搜索+hithink |

## Pull Mode 标准流程

### 第一步：KB 内容检索

```
1. grep KB 已有公司卡（companies/）
2. grep KB 已有主题卡（themes/）
3. grep KB 已有信号（03_memory/signals/）
4. 读取相关 extracted 笔记
```

```bash
# 公司卡优先
ls ~/INVESTRAG/02_knowledge/companies/ | grep -i "永和股份"

# 主题卡次之
ls ~/INVESTRAG/02_knowledge/themes/ | grep -i "氟化工"

# Signal 文件全文搜索
grep -ri "永和股份" ~/INVESTRAG/03_memory/signals/ | head -5
```

### 第二步：Verify 标的代码

即使 KB 中有提及，仍需用 hithink-basicinfo-query 验证公司代码是否正确。

```bash
cd ~/agent_knb/skills/hithink-basicinfo-query
python3 scripts/cli.py --query "永和股份" --limit 3
```

### 第三步：补充实时数据

- **行情**：hithink-market-query（价格、涨跌幅、成交量）
- **财务**：hithink-finance-query（营收、净利润、ROE）
- **事件**：hithink-event-query（近期重大事项）
- **研报观点**：hithink-insresearch-query（券商评级）

### 第四步：综合输出

整合 KB 历史积累 + 实时数据，给出结构化分析：

```
## 公司名 (代码) 投资分析

### 一、核心定位
（从 KB 公司卡提取）

### 二、两条投资主线
（从 KB Signal / extracted 笔记提取）

### 三、当前价格与估值
（hithink 实时数据）

### 四、投资建议
（综合 KB 逻辑 + 实时数据 + 风险）
```

### 第五步：自动存档

用户明确要求深度分析时（如"深度分析"、"全面分析"），分析报告自动保存：

```
~/INVESTRAG/01_sources/deep_companies/{公司名}_{代码}/五维分析报告.md
~/INVESTRAG/01_sources/deep_themes/{主题}/相关分析_YYYYMMDD.md
```

> ⚠️ 注意：Pull Mode 的产出是**分析报告**而非 **Signal**。Signal 是入库流程产生的主动推送信号；Pull Mode 回答的是用户已有持仓/自选股的研究需求。

## 常见模式

### 模式A：持仓分析
- 用户说"帮我分析持仓的XXX"
- → KB公司卡 + 实时行情 + 异动检测
- → 输出：持仓逻辑是否still valid + 关键价位

### 模式B：候选标的研究
- 用户说"XXX能买吗"
- → KB公司卡（无则新建）+ 实时数据 + 五维分析
- → 输出：买入/持有/观望 + 理由 + 风险

### 模式C：主题机会挖掘
- 用户说"我想找XXX主题的机会"
- → KB主题卡 + Signal过滤 + 相关公司
- → 输出：主题逻辑 + 分层标的 + 催化剂

## 关键原则

1. **KB已有内容优先**：先充分检索 KB，不重复入库已有内容
2. **不触发 Signal 创建**：Pull Mode 回答问题，不创建新的主动推送信号
3. **Verify 仍必须**：KB 中的公司简称须与 hithink 交叉验证代码
4. **实时数据补充**：KB 内容有时效性，必须补充最新行情/财务
5. **自动存档**：深度分析后保存到 deep_companies/，不散落在对话中

## 勿用 Ingest Workflow 的场景

- ❌ 用户只是问"这个视频说了什么" → 直接回答，不用入库
- ❌ 用户只是问"有没有关于XXX的信息" → KB检索+回答，不用入库
- ❌ 用户只是问"帮我查一下YYY的股价" → 直接hithink查询，不用入库

这些场景如果内容质量高（A/B级），可以**顺带入库**（告知用户），但不是主流程。
