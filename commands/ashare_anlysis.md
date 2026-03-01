---
description: "A股交易智能体 - 使用Wave编排器分析持仓并生成交易建议"
---

请使用Wave编排器分析A股投资组合并生成交易建议。

## 使用方法

在Wave编排器目录中执行:

```bash
cd ~/.claude/wave-orchestrator && python orchestrator.py "分析我的持仓并生成交易建议"
```

## Wave流程

系统将自动执行以下5个Wave:

**Wave 1: Review (数据收集)**
- data-steward: 查询持仓、资金、行情
- market-watcher: 检查市场状态
- 输出: 原始数据集

**Wave 2: Planning (分析判断)**
- trading-analyst: 技术分析、模式识别、组合优化
- market-watcher: 新闻情绪分析
- 输出: 交易建议集

**Wave 3: Validation (风控审核)**
- risk-controller: 集中度、市场风险、资金检查
- 输出: 风控决定（通过/拒绝）

## 输出报告

最终报告包含:
1. 持仓概览（股票数量、市值、盈亏）
2. 技术分析与建议（RSI/MACD/MA信号）
3. 风控审核结果
4. 可执行操作清单

## 预计时间

3-4分钟（Wave 1: 30秒 → Wave 2: 2-3分钟 → Wave 3: 30秒）
