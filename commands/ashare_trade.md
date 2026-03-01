---
description: "A股交易智能体 - 使用Wave编排器执行交易指令"
---

请使用Wave编排器执行A股交易指令。

## 使用方法

在Wave编排器目录中执行:

```bash
cd ~/.claude/wave-orchestrator && python orchestrator.py "卖出200股贵州茅台"
```

## Wave流程

系统将自动执行以下3个Wave:

**Wave 1: Review (数据验证)**
- data-steward: 验证持仓、查询当前价格
- market-watcher: 检查大盘状态
- 输出: 验证结果

**Wave 3: Validation (风控审核)**
- risk-controller: 审核卖出操作
- 检查: 持仓充足、集中度优化
- 输出: 通过/拒绝决定

**Wave 4: Execution (精确执行)**
- trade-executor: 下单、查询状态
- 输出: 执行确认（订单号、价格、状态）

## 输出报告

最终报告包含:
1. 订单信息（股票、数量、价格）
2. 订单号和成交状态
3. 持仓变化
4. 执行时间戳

## 预计时间

30-60秒（Wave 1: 10秒 → Wave 3: 10秒 → Wave 4: 10-30秒）

## 风控规则

- 单只股票占比不能>20%
- 行业占比不能>30%
- 大盘红警时暂停买入（卖出不受影响）
