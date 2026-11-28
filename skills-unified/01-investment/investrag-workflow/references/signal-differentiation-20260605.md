# A- Signal 边际增量定位: 与现有 Signal 差异化方法（2026-06-05 实测）

## 场景

当 KB 中已有 5+ 个同主题历史 Signal（光通信/AI 算力/CPO 链），新内容（如北美巨头官方 Capex 指引）是否值得创建新 Signal？如何定位差异化避免重复？

## 三问决策法

### 问 1：新视角存在？

| 情况 | 决策 |
|------|------|
| 视频/文章提供历史 Signal 未覆盖的角度 | ✅ 继续问题 2 |
| 与现有 Signal 同质化（同样的逻辑、同样的标的） | ❌ 整合到最近同主题 Signal 的 evidence_refs，不创建新 Signal |

### 问 2：角度是否可验证？

| 情况 | 决策 |
|------|------|
| 含具体公司/数据/逻辑 | ✅ 创建新 Signal |
| 纯定性讨论、缺乏可验证数据点 | ❌ 标注"待观察"，不创建 Signal |

### 问 3：时间窗口是否清晰？

| 情况 | 决策 |
|------|------|
| 1-6 个月明确时间窗口 | ✅ 创建新 Signal（信号可操作） |
| 1 年以上远期展望 | ⚠️ 创建但 timeframe 标记为"观察期" |

## Signal 边际增量定位的四象限

```
                    [官方权威背书]
                         ↑
                         |
        现有:产业链/涨价  |   本次:官方Capex
        (6-04沪电PCB)    |   (6-05 Alphabet)
                         |
    工艺/生态 ←----------+--------→ 资本结构/股权
                         |
        现有:技术路线    |   待挖掘:产业链估值
        (5-30韬定律h公司) |   (如海光/寒武纪估值)
                         |
                         ↓
                   [工艺/技术细节]
```

**核心原则**：新 Signal 必须在 ① 官方权威 ② 资本结构 ③ 工艺/技术 ④ 估值/资金流 四个维度中至少提供一个"现有 Signal 未覆盖"的视角。

## 本次案例（2026-06-05 Alphabet）

### 现有 KB Signal 调研
- `5-30 韬定律h公司局` — 工艺/生态视角（H公司主导生态战车 vs 摩尔定律开放广场）
- `6-04 沪电股份 PCB 价值重估` — PCB 涨价链视角
- `6-04 光模块组合投资 5 只核心标的` — 光模块三角对冲视角
- `6-04 容量电价火电价值重塑` — 电力视角
- `6-04 存储芯片DRAM涨价95模组厂资产重估` — 存储视角

### 边际增量定位
- **官方权威背书维度**：✅ 现有 Signal 多以 KOL/卖方/产业链分析为主
- **资本结构维度**：✅ Alphabet 同步宣布**股权融资**（自 2004 年首次重大股权融资）= 市场预期不足
- **量化数据维度**：✅ Capex 1800-1900 亿 = 2022 年 6 倍 = 2025 年 2 倍（最权威边际数据）

### 决策
- 三个维度均通过 → 创建 A- Signal
- frontmatter 必含字段 `differentiator_from_history` 注明差异化来源

## Signal 必备字段

```yaml
---
title: <简洁标题，凸显差异化>
signal_id: signal_2026-MM-DD_<作者>_<主题>_<tier>
date: YYYY-MM-DD
signal_tier: A- | B+ | B
signal_push_allowed: true
pushed: false  # 推送后改 true
source:
  platform: xueqiu | douyin | wechat | ...
  url: ...
  event_date: YYYY-MM-DD
related_themes:
  - theme_xxx
related_companies:
  - company_xxx
evidence_refs:
  - 01_sources/extracted/xxx.md
signal_targets:
  tier1_core: [...]  # 核心 3-6 只
  tier2_secondary: [...]  # 次核心 5-8 只
  tier3_tertiary: [...]  # 间接/间接受益 10+ 只
  signal_targets_reason: |
    <N 只 A 股分三梯队覆盖的核心逻辑>
  differentiator_from_history: |
    <与现有 KB Signal 的差异化定位，必填>
    1. 官方权威背书：北美巨头官方 Capex（vs 现有 KOL 视角）
    2. 新变量：股权融资（vs 现有产业链/涨价逻辑）
    3. 量化数据：1800-1900 亿 = 2022 年 6 倍（vs 现有定性分析）
content_quality: 高
verification: <验证方式>
---
```

## 飞书推送策略

**必含**（避免信息过载）：
1. 核心边际信息（1-2 个数字）
2. 标的分层（3 梯队，每梯队列代表标的）
3. 时间窗口 + 短期催化
4. 与现有 Signal 的差异化（1 句话）
5. 操作建议（超配/加仓/观察/长线）

**避免**：
- 表格（飞书不渲染 `|---|`）
- 超过 10 条标的
- 重复 KB 已有逻辑

## 与 investrag-signal-compliance 的关系

`investrag-signal-compliance` 关注 **"是否必须创建 Signal"**（B+/A 级内容必须创建）。
本 reference 关注 **"如何创建有差异化的 Signal"**（避免 KB 中出现重复/同质化 Signal）。

两者配合使用：
1. 先用 `investrag-signal-compliance` 判断"必不必须"
2. 再用本 reference 判断"必不必要"

## 反例：不应该创建 Signal 的情况

| 情况 | 例子 | 决策 |
|------|------|------|
| 与现有 Signal 同质化 | 另一篇光模块涨价文章，逻辑/标的与 6-04 光模块组合完全一致 | ❌ 不创建，整合到现有 |
| 缺乏具体标的 | 纯定性讨论"AI 是未来" | ❌ 不创建 |
| 时间窗口模糊 | "未来 5 年 AI 算力会爆发" | ❌ 不创建 |
| 一次性事件 | 财报前瞻、大选前瞻（2026-05-20 教训）| ❌ 不创建 Signal，改用 Event Card |

## 量化收益（Alphabet 案例）

- 边际增量定位让用户清楚知道：为什么这篇与现有 5+ Signal 不重复
- 三梯队标的分层（25 只）确保持仓覆盖广度
- 1-6 月时间窗口确保可操作性
- 飞书推送后用户能立即识别"A- Signal vs B+ Signal" 的区别

## 验证清单

创建 Signal 前必须回答：
- [ ] 现有 KB Signal 调研结果（用 grep/搜索统计）？
- [ ] 本次内容的边际维度（官方/资本/工艺/估值 四选一）？
- [ ] 时间窗口是否 1-6 个月？
- [ ] frontmatter 必含 `differentiator_from_history`？
- [ ] signal_targets 三梯队覆盖 20+ 标的？
