# Signal 创建决策矩阵

> 关联步骤：Step 6 Decide Signal 创建

## YES 条件（必须同时满足 4 条）

1. ✅ 有明确投资逻辑
2. ✅ 有具体 A 股标的
3. ✅ 有明确时间窗口（1-6 月）
4. ✅ 有预期差/边际变化

## NO 条件（满足任一即不创建）

- 竞争格局信息（无具体标的+时间窗口）
- 盘面复盘（无投资逻辑变化）
- 一次性事件预分析（财报前瞻等，事件落地后逻辑终结）
- 总览普及/整理型（无新增边际变化）

## 同主题多源 Signal 决策三问

当 KB 已有同主题 Signal 时：

1. **新视角存在？** → NO：整合到已有 Signal 的 evidence_refs
2. **角度可验证？** → NO：标注"待观察"
3. **时间窗口清晰？** → PARTIAL：创建但标记"观察期"

> 历史 Signal 多时必须加 `differentiation_from_history` 字段。

## Signal 文件模板

```yaml
---
title: <标题>
rating: <B+/A>
tickers: [<代码列表>]
time_window: <YYYY-MM-DD ~ YYYY-MM-DD>
differentiation: <与历史 Signal 的差异>
differentiation_from_history: <如适用>
evidence_refs:
  - <extracted 文件路径>
  - <source_index 路径>
created: <YYYY-MM-DD>
---
```
