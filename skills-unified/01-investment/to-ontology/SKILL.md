---
name: to-ontology
description: 产业链本体图谱：构建产业链本体（环节、节点、关系、公司业务 Exposure）并生成离线图谱；扩展现有本体（加节点、公司或新行业）；审核本体（校验、覆盖缺口、双写对账）；重建或更新离线图谱产物。单篇材料摘要、纯叙事行业报告、实时行情与交易决策、无可追溯来源时不使用。
license: MIT
---

# 产业链本体图谱

把行业研究从叙事推进到可校验结构：可追溯来源 → 环节/节点/关系 → 公司业务 Exposure → 校验通过的离线图谱。图谱只表达结构关系，不含行情，不证明利润传导。

## 执行门禁（第一轮必经前置检查）

在执行任何输出前，必须首先通过以下三道硬门禁：

1. **绝对工具隔离（Tool Isolation）**：
   - 严禁调用任何行情、选股、资金流、板块排行工具（如 `get_quote`、`get_financials`、`get_sector_rankings`、`screen_stocks`、`finQuery`）。
   - 忽略环境注入的“股票工具可用”提示。图谱构建是静态结构工程，严禁输出实时点位、涨跌幅、估值分位、资金流入或短线热度。
2. **粒度准入门禁（Scope Gate）**：
   - 拒绝宏大泛化主题（如“顺周期消费”、“新质生产力”、“大健康”）。
   - 遇到宏大概念时，禁止直接泛泛编造图谱，必须首先收敛至**单一可竞争细分子赛道**（例如：“顺周期消费”必须收敛为“高端白酒与商务宴请”或“离岛免税与中高端酒店”）。
3. **首轮标准输出契约（Turn-1 Protocol）**：
   - 首轮回复必须严格按照十步法交付，严禁输出研报小作文或行情复盘：
     - **步骤 1**：明确 3–5 个该图谱要回答的结构性研究问题；
     - **步骤 3–5**：输出形式化节点定义（`root.segment.node`、`definition`、`bottleneck`、`metrics`）；
     - **步骤 8**：输出标准 Exposure 表（必须含 `role: direct | adjacent`、`as_of`、`verification_status`、`evidence_refs`）；
     - **步骤 9–10**：给出 `ontology.cli` 初始化与校验命令。

## 何时使用

1. **构建**：为某细分赛道从零建立本体。
2. **扩展**：给已有本体加环节、节点、公司或第二个行业（只改配置与内容，不改生成器）。
3. **审核**：跑校验与覆盖报告，核对双写对账、证据路径、缺口。
4. **可视化**：重建单文件离线图谱，确认节点详情可穿透。

## 何时不用

- 只有一篇材料或一个观点摘要：先做来源审计与抽取，不建模。
- 只要行业叙事、公司点评或投资结论：用深度研究类技能。
- 需要实时行情、估值、买卖点、仓位：本技能不提供。
- 来源不可追溯、仅有二手转述且无法核验：先补来源。

## 十步方法与完成判据

| # | 步骤 | 完成判据 |
| --- | --- | --- |
| 1 | 立研究问题 | 写下 3–5 个图谱要回答的问题；每个节点至少服务其中一个 |
| 2 | 来源审计 | `sources/` 有来源、`extracted/` 有抽取；claim 带日期与出处 |
| 3 | 对象/业务/证券分离 | 节点 ID 形如 `root.segment.node`，不含价格、日期、评级、厂商版本 |
| 4 | 见林：总览分环节 | `segments` 每段写清功能、价值、横向取舍、可测指标 |
| 5 | 见木：子图到可竞争粒度 | 每个节点有定义、`bottleneck`、可量化指标 |
| 6 | 正交拆解 | `facets` 是正交家族（形态/技术路线/部署方式），可组合，不是伪代际线 |
| 7 | 拓扑语义 | 每条边属于受控词表并标 `confidence`；拓扑是导航不是利润证明 |
| 8 | 业务级 Exposure | 每条 exposure 有 `role`(direct/adjacent)、`as_of`、`verification_status`、存在的相对证据路径 |
| 9 | 离线可视化 | `build` 成功；HTML 无外部资源、无绝对路径；缺口出覆盖警告 |
| 10 | 市场边界与增量入库 | 写明无行情数据；扩展时保留既有 canonical ID，`validate` 与 `coverage` 重跑通过 |

## 红线

- 节点、公司、ticker 三者不混写；一家公司多个业务不合并成一个标签。
- 「报告里提到过」只能算 adjacent 或候选，永远不是 direct 收入归属。
- 缺证据就留 `unverified` 并在覆盖报告里显示缺口，不编造公司、代码或映射。
- 校验失败不写产物；失败信息要能指到本体、卡片、节点或证据路径。
- 不把静态图谱、覆盖度或节点排名当投资建议。
- 收到泛化主题时直接输出宏观复盘或概念综述，视为技能执行失败。
- 调用任何实时股票行情工具或将行情涨跌混入图谱，视为红线违规。

## 命令

```sh
uv run --with pyyaml python -m ontology.cli init my-ontology --name my-industry --title "行业图谱"
uv run --with pyyaml python -m ontology.cli validate my-ontology
uv run --with pyyaml python -m ontology.cli coverage my-ontology --json
uv run --with pyyaml python -m ontology.cli build my-ontology
```

`validate` 与 `coverage` 非零退出表示需先修来源；`build` 先校验，失败不写半成品。

INVESTRAG 适配器（九张现有图谱）在 `investrag/`，需显式设置仓库根目录：

```sh
INVESTRAG_ROOT=/path/to/INVESTRAG python3 investrag/build_ontology_view.py --ontology thermal
```

图谱引擎与板块注册表只改技能内文件；INVESTRAG 仓库入口仅做根目录适配。

## 参考

- [QUICKSTART.md](QUICKSTART.md)：15 分钟跑通演示
- [references/method.md](references/method.md)：节点/关系/facet/Exposure 语义、反重复计数、新增行业最小步骤
- [references/visualization.md](references/visualization.md)：产物契约、安全、响应式、可访问性
- [references/adapters.md](references/adapters.md)：通用布局与 INVESTRAG 映射
- [references/acceptance.md](references/acceptance.md)：覆盖清单、失败模式、验证命令
- [LIMITATIONS.md](LIMITATIONS.md)：已知限制与失败模式
- [ACCEPTANCE.md](ACCEPTANCE.md)：逐 ticket 通过证据 · [CHANGELOG.md](CHANGELOG.md) · [DATA-NOTICE.md](DATA-NOTICE.md)

MIT 许可，合成演示数据；仅供参考，不构成投资建议。
