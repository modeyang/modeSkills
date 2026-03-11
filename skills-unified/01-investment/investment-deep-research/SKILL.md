---
name: investment-deep-research
description: 投资深度研究综合技能。结合 Tavily 搜索、浏览器自动化、深度阅读和 LLM 分析，提供行业深度分析、个股深度调研、市场行情分析和量化选股工具。触发词："深度研究"、"行业分析"、"个股调研"、"投资报告"、"全面分析"。
allowed-tools: Bash(agent-browser:*), Bash(node:*tavily*), Bash(python:*)
---

# Investment Deep Research Skill

投资领域的深度研究技能，整合多源数据采集、智能分析和证据驱动报告生成。

## 🎯 核心能力

| 能力 | 说明 | 工具 |
|------|------|------|
| **广度搜索** | 多源信息发现 | Tavily Search |
| **深度采集** | 动态页面数据获取 | agent-browser |
| **结构分析** | 思维模型分析 | deep-reading |
| **智能综合** | 多源信息整合 | kimi-k2.5 (128K) |
| **证据报告** | 来源绑定报告 | a-share-stock-dossier |

## 📋 研究类型

### 类型 1：行业深度分析

```markdown
输入：行业名称/主题（如"AI算力"、"新能源车"）
输出：
├─ 产业链图谱（上游/中游/下游）
├─ 竞争格局（龙头/挑战者/跟随者）
├─ 政策影响（利好/利空/中性）
├─ 技术趋势（成熟/成长/衰退）
└─ 投资建议（配置/观望/回避）
```

### 类型 2：个股深度调研

```markdown
输入：股票代码/名称
输出：
├─ 公司业务与定位
├─ 财务数据与趋势
├─ 估值分析（PE/PB/PEG/DCF）
├─ 技术面分析（趋势/关键位）
├─ 舆情与事件
├─ 产业逻辑判断
├─ 交易逻辑判断
└─ 操作建议（买入/持有/卖出）
```

### 类型 3：市场行情分析

```markdown
输入：市场范围（A股/港股/美股）+ 时间框架
输出：
├─ 大盘情绪（多空/震荡）
├─ 板块轮动（强势/弱势/反转）
├─ 资金流向（主力/散户/外资）
├─ 热点主题（持续/消退/新生）
└─ 策略建议（进攻/防守/观望）
```

### 类型 4：量化选股深度

```markdown
输入：选股条件（因子组合）
输出：
├─ 筛选结果（股票池）
├─ 因子分析（有效性/相关性）
├─ 回测验证（历史表现）
├─ 风险评估（最大回撤/波动）
└─ 组合建议（权重配置）
```

---

## 🔄 标准工作流

### Phase 1：范围确定（2分钟）

```
用户请求 → 分析意图 → 确定研究类型 → 设定深度级别
```

**询问清单**：
1. 研究类型？（行业/个股/市场/量化）
2. 深度级别？（快速/标准/深度/研究）
3. 输出格式？（报告/摘要/执行单）
4. 时间范围？（日内/短线/中线/长线）

### Phase 2：广度搜索（5-10分钟）

使用 Tavily Search 快速发现信息源：

```bash
# 行业研究
node ~/clawd/skills/tavily-search/scripts/search.mjs "AI算力产业链 2025 行业分析" --deep -n 10
node ~/clawd/skills/tavily-search/scripts/search.mjs "AI算力 竞争格局 龙头" --deep -n 10

# 个股研究
node ~/clawd/skills/tavily-search/scripts/search.mjs "600519 茅台 研报 2025" --deep -n 10
node ~/clawd/skills/tavily-search/scripts/search.mjs "茅台 财报 业绩" --topic news --days 30

# 市场分析
node ~/clawd/skills/tavily-search/scripts/search.mjs "A股 2025年3月 行情分析" --topic news --days 7
```

### Phase 3：深度采集（10-20分钟）

使用 agent-browser 采集动态数据：

```bash
# 东方财富 F10
agent-browser open "https://emweb.eastmoney.com/PC_HSF10/NewFinanceAnalysis/Index?type=web&code=sh600519"
agent-browser wait --load networkidle
agent-browser snapshot -i
agent-browser screenshot --full ./research/f10_600519.png

# 腾讯行情
agent-browser open "https://gu.qq.com/sh600519"
agent-browser wait --load networkidle
agent-browser get text ".stock-info" > ./research/quote_600519.txt

# 同花顺研报
agent-browser open "https://stockpage.10jqka.com.cn/600519/"
agent-browser snapshot -i
agent-browser click @research_tab  # 点击研报标签
agent-browser wait --load networkidle
agent-browser screenshot ./research/research_600519.png
```

### Phase 4：结构化分析（15-30分钟）

调用 kimi-k2.5 进行综合分析：

```javascript
// 使用 sessions_spawn 调用分析
sessions_spawn({
  agentId: "nex-alpha",
  runtime: "subagent",
  cwd: "/Users/yanggenxing/agent_knb",
  label: "Deep Research Analysis",
  mode: "run",
  task: `
基于以下数据源进行深度分析：
1. Tavily 搜索结果：[搜索结果]
2. Browser 采集数据：[采集数据]
3. 财务数据：[财务数据]

请按照以下框架输出：
- 产业逻辑分析
- 交易逻辑分析
- 风险评估
- 操作建议
`,
  model: "dashscope/kimi-k2.5"  // 使用 128K 上下文模型
})
```

### Phase 5：证据绑定报告（10分钟）

使用 a-share-stock-dossier 模板生成报告：

```markdown
## 检索过程纪要

### S1: Tavily 搜索
- 目标：发现AI算力产业链相关资料
- 查询："AI算力产业链 2025 行业分析"
- 来源：[来源列表]
- 关键发现：[发现摘要]

### S2: Browser 采集
- 目标：获取龙头公司F10数据
- 页面：东方财富F10
- 数据：[关键数据]
- 来源等级：官方/主流

## 证据绑定

### E1: 产业逻辑
- 来源：[S1 搜索结果]
- 内容：[具体内容]
- 可信度：⭐⭐⭐⭐

### E2: 财务数据
- 来源：[S2 Browser采集]
- 内容：[具体数据]
- 可信度：⭐⭐⭐⭐⭐

## 结论

基于 E1-E4 证据，产业逻辑[在/弱化/失效]...
```

---

## 🛠️ 配置要求

### 环境变量

```bash
# Tavily API
TAVILY_API_KEY=tvly-xxx

# Kimi K2.5 模型（在 openclaw.json 中配置）
# contextWindow: 128000
# maxTokens: 8192
```

### 模型配置

```json
{
  "model": {
    "primary": "dashscope/kimi-k2.5",
    "fallbacks": ["dashscope/qwen3.5-plus", "zhipu/glm-4.7"]
  }
}
```

---

## 📊 输出模板

### 行业分析报告

```markdown
# [行业名称]深度分析报告

## 1. 行业概览
- 定义与范围
- 市场规模与增速
- 发展阶段

## 2. 产业链分析
- 上游：[供应商/原材料]
- 中游：[制造商/服务商]
- 下游：[客户/应用]

## 3. 竞争格局
- 龙头企业：[公司A、公司B]
- 市场份额：[数据]
- 竞争态势：[描述]

## 4. 政策环境
- 相关政策：[政策列表]
- 影响评估：[利好/利空]

## 5. 技术趋势
- 核心技术：[技术A、技术B]
- 发展方向：[趋势]

## 6. 投资建议
- 配置方向：[推荐领域]
- 重点关注：[公司列表]
- 风险提示：[风险点]

## 附录：证据来源
- E1: [来源1]
- E2: [来源2]
```

### 个股调研报告

```markdown
# [股票代码] [股票名称]深度调研报告

## 1. 公司概况
- 主营业务
- 收入结构
- 核心竞争力

## 2. 财务分析
- 营收趋势
- 利润水平
- 现金流状况
- 负债情况

## 3. 估值分析
- PE/PB历史分位
- PEG水平
- DCF估值（如有）

## 4. 技术面分析
- 趋势判断
- 关键支撑/阻力
- 量价关系

## 5. 舆情与事件
- 近期新闻
- 市场情绪
- 风险事件

## 6. 双逻辑判断
- 产业逻辑：[在/弱化/失效]
- 交易逻辑：[在/弱化/失效]

## 7. 操作建议
- 评级：[买入/持有/卖出]
- 目标价：[价格区间]
- 止损位：[价格]
- 时间框架：[短线/中线/长线]

## 附录：证据来源
- E1: [来源1]
- E2: [来源2]
```

---

## 🔧 高级用法

### 并行研究模式

```bash
# 同时启动多个研究方向
sessions_spawn({ agentId: "nex-rag", task: "行业搜索" })
sessions_spawn({ agentId: "nex-rag", task: "公司搜索" })
sessions_spawn({ agentId: "nex-rag", task: "新闻搜索" })
# 聚合结果后统一分析
```

### 增量更新模式

```bash
# 检查上次研究时间
# 只更新变化部分
agent-browser open "https://quote.eastmoney.com/sh600519.html"
agent-browser wait --load networkidle
agent-browser diff snapshot  # 对比上次快照
```

### 定期监控模式

```bash
# 设置定时任务
# crontab: 0 9 * * * ~/clawd/skills/investment-deep-research/scripts/daily_monitor.sh
```

---

## 📁 文件结构

```
investment-deep-research/
├── SKILL.md                      # 本文件
├── scripts/
│   ├── industry_research.sh      # 行业研究脚本
│   ├── stock_research.sh         # 个股研究脚本
│   ├── market_analysis.sh        # 市场分析脚本
│   └── quant_screen.sh           # 量化选股脚本
├── templates/
│   ├── industry_report.md        # 行业报告模板
│   ├── stock_report.md           # 个股报告模板
│   ├── market_report.md          # 市场报告模板
│   └── quant_report.md           # 量化报告模板
└── references/
    ├── source_checklist.md       # 来源检查清单
    ├── evidence_binding.md       # 证据绑定指南
    └── quality_standards.md      # 质量标准
```

---

## ⚠️ 注意事项

1. **数据来源**：优先使用官方数据源（交易所、上市公司公告）
2. **时效性**：注意数据时间戳，过期数据需更新
3. **交叉验证**：关键结论需多个独立来源支持
4. **风险提示**：所有投资建议需附带风险提示
5. **合规性**：遵守相关法律法规，不传播内幕信息

---

**创建时间**: 2026-03-08  
**版本**: v1.0  
**依赖**: tavily-search, agent-browser, deep-reading, kimi-k2.5