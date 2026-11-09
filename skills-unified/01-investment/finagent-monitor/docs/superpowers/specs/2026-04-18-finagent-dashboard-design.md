# FinAgent 信息处理链路 Dashboard — 设计文档

> 版本：v1.0
> 日期：2026-04-18
> 状态：待实现
> Canonical location: `docs/superpowers/specs/`
> Governance: 后续仅以 `docs/superpowers/` 下的 spec/plan 为准；其他目录中的同主题文档仅作为历史参考，不作为当前规范依据

---

## 1. 目标

为 `finagent-monitor` v3 增加一个**只读观察台**，解决当前“内容输入、处理流转、存储、评分、报告输出”链路过于黑盒的问题。

首版目标不是重做一套平台，也不是提供操作能力，而是把现有真实处理结果透明地展示出来，让用户可以从页面上直接看到：

1. 最新内容是如何进入系统的
2. 每条内容在处理中经过了哪些步骤
3. 每一步产出了什么内容证据
4. 最终是否生成 signal、进入 event、出现在报告中

---

## 2. 范围边界

### 2.1 本次要做

- 本地只读 Web Dashboard
- 左侧 `Live Feed` 实时内容流
- 右侧 `Trace Detail` 单条信息处理链路详情
- 页面每 60 秒轮询刷新
- 直接读取现有 SQLite fact-store
- 展示真实 pipeline 结果，而不是额外维护的快照系统

### 2.2 本次明确不做

- 不做写操作
- 不做参数修改
- 不做单条重跑
- 不做评分规则编辑
- 不做 WebSocket 真实时推送
- 不做独立 React 前端工程
- 不做复杂权限/多用户体系

---

## 3. 用户视角与成功标准

### 3.1 用户视角

用户打开 dashboard 后，应当可以按下面的阅读路径完成理解：

1. 在左侧看到最新进入系统的内容流
2. 通过状态标签快速判断一条内容目前走到了哪一步
3. 点开某条内容，在右侧看到完整处理路径
4. 看清楚内容证据，而不是只看到最终分数或报告结果
5. 明确知道这条内容最后去了哪里，或停在了哪里

### 3.2 成功标准

如果以下问题可以在 10-20 秒内通过页面回答，则首版达标：

- “这条内容系统到底收到了什么？”
- “标准化之后变成了什么？”
- “链接摘要 / OCR / 视频转写到底提取出了什么？”
- “这条内容有没有进入 signal / event / report？”
- “如果没有进入最终输出，它停在哪一步？”

---

## 4. 总体方案

采用**轻量 Web 控制台**方案，新增一个很薄的只读 dashboard 层，直接读取现有 v3 SQLite 数据库，不改变现有采集、标准化、富化、评分、报告生成职责。

整体分为三层：

1. **现有 v3 pipeline**
   继续负责采集、标准化、富化、事件归并、评分、报告输出。

2. **dashboard read layer**
   新增只读查询层，把多张表拼接成 dashboard 需要的两个视图：
   - feed list
   - trace detail

3. **dashboard web/ui**
   提供本地页面渲染和 60 秒轮询更新能力。

核心原则：

- Dashboard 不参与任何写入
- Dashboard 不反向控制 pipeline
- 所有展示都以数据库中的真实处理结果为准
- UI 层只关心观察，不承担业务计算

---

## 5. 页面结构

### 5.1 首页结构

首页采用双栏控制台布局：

- 左侧：`Live Feed`
- 右侧：`Trace Detail`

不做复杂导航，不拆成多页面。首版聚焦单条内容链路观察，不以“批次运行页”作为主入口。

### 5.2 左侧 Live Feed

左侧按最新内容倒序展示，每条卡片对应一条 `raw_event`。

每张卡片显示：

- 来源
- 作者
- 内容发布时间
- 抓取时间
- 原文摘要
- 当前处理状态标签

状态标签采用链路式表达，例如：

- `ingested`
- `normalized`
- `enriched`
- `scored`
- `reported`

顶部允许做轻量筛选：

- 来源筛选
- 时间窗口筛选
- 是否已生成 signal
- 是否进入报告

### 5.3 右侧 Trace Detail

点击左侧某条内容后，右侧展示这条内容的完整链路详情。

右侧不是简单字段表，而是**纵向步骤流**。每一步都回答两个问题：

- 系统在这一阶段拿到了什么
- 系统在这一阶段产出了什么

页面刷新后尽量保留当前选中项。如果该条内容仍在当前查询结果中，则继续显示该条详情。

---

## 6. 链路详情结构

右侧固定为 4 个步骤卡。页面上不直接暴露数据库内部命名，但每一步与现有表结构一一对应。

### 6.1 步骤 1：输入

对应：`raw_events`

展示内容：

- 来源
- 抓取时间
- 内容发布时间
- 作者信息
- 原始文本
- 原始链接 / 图片 / 视频数量
- 原始 payload 摘要

目的：
确认系统真正收到的输入是什么。

### 6.2 步骤 2：标准化

对应：`normalized_posts`

展示内容：

- canonical text
- normalized text hash
- 抽取出的 links
- image urls
- video urls
- reply / repost 标记
- referenced post ids

目的：
确认系统如何把原始内容转成标准化结构。

### 6.3 步骤 3：内容富化

对应：`content_enrichments`

展示内容：

- 每个 link 的标题
- 每个 link 的摘要
- 是否 `low_quality_summary`
- OCR 结果
- 视频转写状态与摘录
- enrichment status
- enrichment error

目的：
揭开当前最重的黑盒，也就是“系统到底补充理解了什么内容证据”。

### 6.4 步骤 4：结果映射

对应：`fact_signals` + `events` + reports

展示内容：

- 是否生成 signal
- signal type
- event key
- 是否并入已有 event
- 是否进入 `intraday / premarket / eod` 报告
- 若未进入最终输出，停在哪一步

目的：
让用户明确看到一条内容最终去了哪里，而不是只看到“有没有出现在报告里”。

---

## 7. 数据模型映射

Dashboard 首版不新增业务主表，优先复用现有表：

- `raw_events`
- `normalized_posts`
- `content_enrichments`
- `fact_signals`
- `events`
- `event_members`
- `ingestion_runs`

### 7.1 Feed List 视图

Feed list 需要按“单条内容”聚合出下面的数据：

- raw_event_id
- source
- source_post_id
- author
- created_at
- fetched_at
- raw text excerpt
- has_normalized
- has_enrichment
- has_signal
- has_report_mapping
- latest_signal_score（如有）
- latest_signal_type（如有）

### 7.2 Trace Detail 视图

Trace detail 需要按 `raw_event_id` 拼出完整链路，包括：

- 原始内容
- 标准化结果
- 富化结果
- signal / event / report 映射结果

首版允许以查询拼装结果为主，不强制新增数据库 view；如果查询 SQL 过长或重复，再考虑落成只读 view。

---

## 8. 技术实现

### 8.1 技术选择

首版采用：

- Python
- Server-rendered HTML
- 少量原生 JavaScript
- SQLite 直连查询

不引入 React / Vite / 新前端构建工具。

原因：

- 项目已是 Python + SQLite 主体
- 使用场景以本地单机观察为主
- 目标是尽快把黑盒打开，而不是做复杂前端产品
- 维护成本必须低于收益

### 8.2 建议目录

建议新增：

```text
scripts/dashboard/
├── app.py
├── queries.py
├── templates/
│   ├── index.html
│   └── partials/
├── static/
│   ├── dashboard.css
│   └── dashboard.js
```

职责划分：

- `app.py`
  提供本地 Web 服务与页面路由

- `queries.py`
  负责 dashboard 所需的只读查询与视图拼装

- `templates/`
  负责双栏布局与详情片段渲染

- `static/`
  提供页面样式和 60 秒轮询逻辑

---

## 9. 接口设计

首版只需要两类只读接口。

### 9.1 Feed List

用途：
返回左侧实时内容流。

返回内容至少包括：

- 内容主键
- 来源
- 作者
- 时间
- 原文摘要
- 当前处理状态
- signal / report 命中情况

### 9.2 Trace Detail

用途：
返回右侧单条内容完整链路。

返回内容至少包括：

- 输入阶段信息
- 标准化阶段信息
- 富化阶段信息
- 结果映射阶段信息

接口形式可以是：

- 页面初次加载走 HTML
- 局部刷新走 JSON

无需首版提供公开 API 规范，只要本地页面轮询可用即可。

---

## 10. 刷新与状态保持

刷新策略固定为：

- 前端每 60 秒轮询一次
- 默认只刷新左侧 feed
- 若当前选中项仍然存在，则同步刷新右侧详情

附加规则：

- 页面不强制自动跳到最新内容
- 如果出现更新，用轻提示提醒“有新内容进入”
- 用户当前选中的详情优先保持稳定，避免页面频繁跳动

---

## 11. 首版视觉与交互原则

虽然首版不做重前端，但视觉上不能退化成普通表格页。

要求：

- 左侧 feed 卡片化
- 右侧详情步骤流化
- 状态标签可一眼识别
- 内容证据优先于评分数字
- 布局优先服务“理解链路”，不是服务“罗列字段”

首版交互重点是：

- 快速浏览
- 单击展开
- 轮询更新
- 轻量筛选

不做复杂拖拽、画布、节点连线。

---

## 12. 风险与约束

### 12.1 数据不完整风险

有些内容可能只走到了部分步骤，例如：

- 有 `raw_event`，但没有 `normalized_post`
- 有 `normalized_post`，但 enrichment 失败
- 有 enrichment，但未生成 signal

Dashboard 必须如实展示“停在何处”，不能假设链路完整。

### 12.2 查询复杂度风险

因为展示链路需要跨多表拼装，查询容易变长。首版应将复杂逻辑收敛在 `queries.py`，避免散落到模板和路由中。

### 12.3 数据库实时占用风险

Dashboard 为只读场景，默认不做重查询。轮询频率仅 60 秒，查询窗口也应限制在最近时间范围内，避免给日常跑批带来明显负担。

---

## 13. 未来扩展位

本次不实现，但设计上应预留：

- 评分拆解面板
- 作者可靠度解释
- 命中的主题 / ticker / portfolio 映射解释
- 按 `ingestion_run` 查看批次链路
- 单条重跑 / 人工标注 / 阈值调试

这些能力属于第二阶段，不应污染首版只读观察台的范围。

---

## 14. 最终结论

首版 Dashboard 应当被定义为：

> 一个建立在现有 `finagent-monitor v3` 之上的、本地只读、双栏式信息链路观察台。

它的核心价值不在“更漂亮的报表”，而在于让用户第一次能够直接看到：

- 一条内容如何进入系统
- 系统如何理解和补充它
- 它最终如何影响 signal / event / report

这是对当前黑盒痛点的最短路径解法，也是后续调试台与操作台的基础。
