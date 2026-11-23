---
status: accepted
date: 2026-11-22
---

# `to-ontology` 仅通过无状态脱敏只读契约与下游行情/持仓技能集成

## Context

在现实投资工作流中，`to-ontology` 需要赋能盘中行情监控（`a-share-intraday-analysis`）、舆情预警（`finagent-monitor`）和持仓风控（`portfolio-sync` / `invest-review`）。如果为每个下游技能直接接入行情采集、私有持仓数据库或定制私有输出格式，会污染静态产业本体的真值边界并引入私人财务字段泄露风险。

## Decision

我们决定让 `to-ontology` 严格保持为**低频静态语义底座**：绝不引入实时行情采集、绝不直连 `portfolio-sync` 私有 SQLite 数据库、绝不落盘任何私人持仓数据，也不为单个下游技能硬编码私有输出格式；所有跨技能协作统一通过无状态、带 `schema_version` 的只读契约（`watchlist` 导出、`lookup` 反查与纯内存脱敏 `xray` 持仓穿透）完成。

## Considered Options

- **选项 A（采用）：只读契约 + 纯内存脱敏输入**。`to-ontology` 输出标准 `watchlist` JSON 契约，`xray` 仅从 stdin/临时文件读取脱敏权重（或兼容 `portfolio-sync` JSON 管道但只提取代码与相对权重、静默丢弃数量/成本/账户 ID 等隐私字段且不写盘）。
- **选项 B（拒绝）：直接耦合下游数据源与私有格式**。在 `to-ontology` 内集成 `--from-portfolio-sync` 直连本地私有 SQLite，或为每个下游行情/监控技能定制输出格式、内嵌实时报价。

## Consequences

- **正向收益**：守住静态产业真值与高频市场噪音的物理隔离，避免“涨了就追认龙头”的事后偏误；杜绝私人财务字段（成本、股数、账户标识、绝对金额）经由本体工具链或构建产物意外泄露；`to-ontology` 保持零网络、零外部数据库依赖，完全符合本仓自闭环打包与合成数据独立测试准则。
- **需要承担的代价**：下游技能（或编排 Agent）需承担极薄的管道胶水调用（例如将 `get_latest_holdings.py --format json` 管道输入 `ontology.cli xray --input -`），且离线静态 HTML 图谱本身不具备自动刷新实时行情的能力（后续如需可视化叠加，仅能通过临时只读 overlay 注入）。
