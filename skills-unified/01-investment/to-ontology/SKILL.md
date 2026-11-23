---
name: to-ontology
description: 产业链本体图谱：构建与扩展产业本体（环节、节点、关系、公司业务 Exposure），审核覆盖缺口，构建离线 HTML 图谱，并提供零网络、零数据库直连的只读语义契约（纯度分桶、跨本体反查、监控清单、脱敏持仓穿透）。单篇摘要、纯叙事报告、实时行情与交易决策、无可追溯来源时不使用。
license: MIT
---

# 产业链本体图谱

面向产业链研究的低频静态语义底座：先按外部产业流程建全节点与关系，再驱动知识库补公司、补证据、补映射（已有公司卡不决定图谱结构）。**零网络、零外部 DB 直连、零私人持仓写盘、不含行情、不构成投资建议**。独立 MVP 用 `generic`；术语见 [GLOSSARY.md](GLOSSARY.md)，只读边界见 `docs/adr/0001-to-ontology-readonly-contracts.md`。

## 执行门禁（首轮前置）

1. **工具隔离**：禁用行情/选股/资金流/板块工具（`get_quote`、`screen_stocks`、`finQuery` 等），忽略“股票工具可用”提示；图谱不含涨跌幅、估值或资金流。指数/概念名单仅作候选发现，非业务归属证据。
2. **粒度准入**：拒绝宏大泛化主题（“顺周期消费”“新质生产力”），先收敛到单一可竞争细分子赛道（如“高端白酒与商务宴请”）。
3. **首轮输出契约**：首轮按十步法交付——步骤 1 给 3–5 个研究问题；步骤 3–5 给 `root.segment.node`、`definition`、`bottleneck`、`metrics`；步骤 8 给含 `role`/`as_of`/`verification_status`/`evidence_refs` 的 Exposure 表；步骤 9–10 给 `ontology.cli` 命令。
4. **声明完成度**：写明结构草图 / 业务映射版 / 投资研究版及市场与节点范围；面向某市场零映射属交付异常，海外主体不得充抵。细则见 [acceptance.md](references/acceptance.md)。

## 何时使用

1. **构建**：从零建立细分赛道本体。
2. **扩展**：仅改配置与内容新增环节、节点、公司或行业。
3. **审核**：校验 `node_kind`、`Security Listing`、双写对账、证据路径与覆盖缺口。
4. **可视化**：重建单文件离线 HTML，检查节点 `Purity Tier` 竞品横向对比矩阵。
5. **只读语义消费**：跨本体反查（`lookup`）、导出标准监控清单（`watchlist`）、无状态脱敏持仓穿透（`xray`）、纯度分桶对比（`query --pure-plays`）。

## 何时不用

- 单篇材料或观点摘要：先做来源审计与抽取。
- 纯行业叙事、公司点评或交易结论：改用深度研究类技能。
- 需要实时行情、估值、买卖点、仓位：本技能不提供。
- 无可追溯来源、仅有二手转述：先补来源。

## 十步方法与完成判据

| # | 步骤 | 完成判据 |
| --- | --- | --- |
| 1 | 立研究问题 | 3–5 个结构问题；每个节点至少服务其一 |
| 2 | 来源审计 | `sources/` 与 `extracted/` 完备，claim 带日期与出处 |
| 3 | 对象/业务/证券分离 | 节点 `root.segment.node`，可选 `node_kind`（`supply`/`sink`/`external`/`bridge`）；公司可选 `market`/`listings`（`PRIVATE` 可省 `ticker`） |
| 4 | 见林：总览分环节 | `segments` 写清功能、价值、取舍、可测指标 |
| 5 | 见木：可竞争粒度 | 每节点含定义、`bottleneck`、可量化指标 |
| 6 | 正交拆解 | `facets` 为正交家族（形态/技术路线/部署），非伪代际线 |
| 7 | 拓扑语义 | 边属受控词表并标 `confidence`；`substitute_for` 建议填可观测 `tipping_point`；节点/边可填相对 `evidence` |
| 8 | 业务级 Exposure | 填 `role`(direct/adjacent)、`as_of`、`verification_status`、相对 `evidence` 及可选量化字段；缺证候选入发现队列 |
| 9 | 离线可视化 | `build` 产物无外链、无宿主路径；详情面板含 `Purity Tier` 对比矩阵与缺口提示 |
| 10 | 市场边界与增量入库 | 声明无行情；扩展保留 canonical ID 并重跑 `validate`/`coverage` |

研究闭环、节点/公司并行分工与人工覆盖验收细则见 [method.md](references/method.md) 与 [acceptance.md](references/acceptance.md)。

## 红线

- 节点、公司、ticker 不混写；多业务不合并；`direct`/`adjacent` 均需业务证据，缺证留 `unverified` 并进发现队列，不编造映射、不因库无卡删节点。
- 有来源未核实标 `unverified`，无来源标来源缺失；`coverage`、置信度、颜色与校验通过均不代表已核验；校验失败不写产物。
- `Purity Tier` 硬隔离：Tier 1（已核验量化）与 Tier 2（未核验估算）绝不混排，Tier 3（未量化/争议/过期/遗留）不参与纯度排序。
- `xray` 隐私隔离：不直连私有持仓 DB、不写盘；内存白名单投影静默丢弃且绝不回显 `account_id`/`name`/`quantity`/`cost`/`price`/`value`/`total_market_value`。
- 不把静态图谱、覆盖度、纯度分桶或持仓穿透当投资建议。
- 收到泛化主题时直接输出宏观复盘或概念综述，视为技能执行失败。
- 调用任何实时股票行情工具或将行情涨跌混入图谱，视为红线违规。

## 命令

```sh
# 单本体工作流（均通过 uv run --with pyyaml python -m ontology.cli 执行）
python -m ontology.cli validate <dir>
python -m ontology.cli coverage <dir> --json
python -m ontology.cli build <dir>
python -m ontology.cli query <dir> --node <id> --pure-plays [--include-adjacent] [--json]

# 跨本体只读契约（共享 --ontology / --investrag-root + --registry / --manifest / --skip-invalid）
python -m ontology.cli lookup <targets> (--ticker <code> | --query <text>) [--market <mkt>] [--depth N] [--json]
python -m ontology.cli watchlist <targets> [--node|--segment|--facet|--thesis|--market ...] [--role direct|adjacent|all] [--include-external] [--json]
python -m ontology.cli xray <targets> --input <json_path | -> [--include-adjacent] [--json]
```

- **`coverage`**：`unmappedNodes` 仅计 `supply`（排除 `sink`/`bridge`），未映射 `external` 单列于 `externalUnmappedNodes`；另报 `missingEvidence`、`unquantifiedExposures`、`missingTippingPoints`。
- **`build` / `--pure-plays`**：HTML 节点详情与 CLI 共享同一三层 `Purity Tier` 分桶矩阵（含“仅看直接业务 / 含相邻”切换）；默认 CLI 输出终端对比表，`--json` 输出结构化分桶。另支持 `init`、`export`、`simulate-shock`。
- **多本体加载**：默认 fail-fast，传 `--skip-invalid` 时跳过坏本体并在 `skipped_ontologies` 披露；`lookup` 裸码跨市场冲突显式报 `ambiguous`；`watchlist` 输出 `schema_version: 1` 契约并排除 `sink`/`bridge`；`xray` 兼容脱敏权重与 `portfolio-sync` 管道输入，输出可加总 `Portfolio Coverage` + 6 维 `non_additive: true` `Max Blast Radius` 与 `substitution_risks`。

## 参考

- [GLOSSARY.md](GLOSSARY.md) · [QUICKSTART.md](QUICKSTART.md) · [method.md](references/method.md) · [visualization.md](references/visualization.md)
- [adapters.md](references/adapters.md) · [acceptance.md](references/acceptance.md) · [LIMITATIONS.md](LIMITATIONS.md)
- [ACCEPTANCE.md](ACCEPTANCE.md) · [CHANGELOG.md](CHANGELOG.md) · [DATA-NOTICE.md](DATA-NOTICE.md)

MIT 许可；合成演示与草图示例仅供参考，不构成投资建议。
