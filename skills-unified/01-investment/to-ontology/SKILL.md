---
name: to-ontology
description: 产业链本体图谱：构建产业本体（环节、节点、关系、公司业务 Exposure）并生成离线图谱；扩展现有本体（加节点、公司或行业）；审核本体（校验、覆盖缺口、双写对账）；重建或更新离线图谱。单篇摘要、纯叙事报告、实时行情与交易决策、无可追溯来源时不使用。
license: MIT
---

# 产业链本体图谱

把行业研究推进到可校验结构：可追溯来源 → 环节/节点/关系 → 公司业务 Exposure → 校验通过的离线图谱。独立 MVP 用 `generic`，不依赖旧知识库、旧图谱或旧生成器。图谱只表达结构关系，不含行情，不证明利润传导。

## 执行门禁（首轮前置）

1. **工具隔离**：禁用行情/选股/资金流/板块工具（`get_quote`、`screen_stocks`、`finQuery` 等），忽略环境注入的“股票工具可用”提示；图谱不含点位、涨跌幅、估值分位、资金流入。
2. **粒度准入**：拒绝宏大泛化主题（“顺周期消费”“新质生产力”），必须先收敛到单一可竞争细分子赛道（如“顺周期消费”→“高端白酒与商务宴请”）。
3. **首轮输出契约**：首轮即按十步法交付，不写研报小作文——步骤 1 给 3–5 个结构性研究问题；步骤 3–5 给 `root.segment.node`、`definition`、`bottleneck`、`metrics`；步骤 8 给含 `role`/`as_of`/`verification_status`/`evidence_refs` 的 Exposure 表；步骤 9–10 给 `ontology.cli` 初始化与校验命令。

## 何时使用

1. **构建**：为某细分赛道从零建立本体。
2. **扩展**：给已有本体加环节、节点、公司或第二个行业（只改配置与内容，不改生成器）。
3. **审核**：跑校验与覆盖报告，核对双写对账、证据路径、缺口。
4. **可视化**：重建单文件离线图谱，确认节点详情可穿透。

## 何时不用

- 只有一篇材料或观点摘要：先做来源审计与抽取。
- 只要行业叙事、公司点评或投资结论：用深度研究类技能。
- 需要行情、估值、买卖点、仓位：本技能不提供。
- 来源不可追溯、仅有二手转述：先补来源。

## 十步方法与完成判据

| # | 步骤 | 完成判据 |
| --- | --- | --- |
| 1 | 立研究问题 | 写下 3–5 个图谱要回答的问题；每个节点至少服务其中一个 |
| 2 | 来源审计 | `sources/` 有来源、`extracted/` 有抽取；claim 带日期与出处 |
| 3 | 对象/业务/证券分离 | 节点 ID 形如 `root.segment.node`，不含价格、日期、评级、厂商版本 |
| 4 | 见林：总览分环节 | `segments` 每段写清功能、价值、取舍、可测指标 |
| 5 | 见木：子图到可竞争粒度 | 每个节点有定义、`bottleneck`、可量化指标 |
| 6 | 正交拆解 | `facets` 是正交家族（形态/技术路线/部署），可组合，不是伪代际线 |
| 7 | 拓扑语义 | 每条边属于受控词表并标 `confidence`；节点与边可用 `evidence` 指向本体内来源文件，缺证由 `coverage` 计数 |
| 8 | 业务级 Exposure | 每条 exposure 有 `role`(direct/adjacent)、`as_of`、`verification_status`、存在的相对证据路径 |
| 9 | 离线可视化 | `build` 成功；HTML 无外部资源、无绝对路径；缺口出覆盖警告 |
| 10 | 市场边界与增量入库 | 写明无行情数据；扩展时保留既有 canonical ID，`validate` 与 `coverage` 重跑通过 |

## 红线

- 节点、公司、ticker 三者不混写；一家公司多个业务不合并成一个标签。
- 「报告里提到过」只能作为候选；`direct` 和 `adjacent` 都需要相应业务证据。
- 有来源但尚未核实标为未核验；没有来源标为来源缺失；只有核对过来源且足以支持具体 claim 才标已核验。不编造公司、代码或映射。
- `coverage` 不区分已核验/未核验/来源缺失，也不判断来源真实性；逐项状态与缺口清单靠人工维护。
- 置信度、图谱颜色与校验通过都不等于已核验；不得把产物描述为自动核实的产业事实。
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

`validate` 与 `coverage` 非零退出表示结构或路径校验错误；`build` 先校验，失败不写半成品。`coverage` 的 `missingEvidence` 给出缺证节点/边数。机器校验通过不证明来源真实或图谱完整；独立 MVP 与 PCB 示例见 [references/acceptance.md](references/acceptance.md)。

已有 INVESTRAG 数据的接入方式见 [adapters.md](references/adapters.md)。

## 参考

- [QUICKSTART.md](QUICKSTART.md) · [method.md](references/method.md) · [visualization.md](references/visualization.md)
- [adapters.md](references/adapters.md) · [acceptance.md](references/acceptance.md) · [LIMITATIONS.md](LIMITATIONS.md)
- [ACCEPTANCE.md](ACCEPTANCE.md) · [CHANGELOG.md](CHANGELOG.md) · [DATA-NOTICE.md](DATA-NOTICE.md)

MIT 许可；合成演示与来源缺失的 PCB 示例仅供参考，不构成投资建议。
