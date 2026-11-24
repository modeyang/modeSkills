# Changelog

本技能遵循 [Semantic Versioning](https://semver.org/)。首版为 `0.1.0`，是开源发布包版本，接口仍可能小幅调整。

## 未发布 — P0 只读语义底座契约、跨本体索引、持仓穿透与纯度分桶矩阵（#155 / #156–#162 / PR #163）

围绕 [ADR-0001](../../../docs/adr/0001-to-ontology-readonly-contracts.md) 与 [GLOSSARY.md](GLOSSARY.md) 确立的低频静态语义底座红线（零网络、零外部数据库直连、零私人财务数据写盘、非投资建议），完整交付 Spec #155 的 P0 只读契约能力：

- **领域词汇与架构决策**：新增 [GLOSSARY.md](GLOSSARY.md) 统一 `Node Kind`、`Ontology Target`、`Ontology Manifest`、`Security Listing`、`Business Exposure`、`Purity Tier`、`Watchlist Contract`、`Portfolio X-Ray`、`Portfolio Coverage`、`Max Blast Radius`、`Substitution Risk` 等核心术语；新增 `docs/adr/0001-to-ontology-readonly-contracts.md` 锁定跨技能只读脱敏边界。
- **节点类型、证券标识与外部覆盖审计（#156）**：
  - 节点 Schema 新增可选 `node_kind`（`supply`/`sink`/`external`/`bridge`，缺省 `supply`）；`coverage --json` 自动将 `sink`/`bridge` 排除出 `unmappedNodes`，并新增 `externalUnmappedNodes` 单列未映射市场外节点。
  - 公司卡向后兼容新增可选 `market`（`CN-A`/`HK`/`US`/`JP`/`TW`/`KR`/`EU`/`PRIVATE`/`OTHER`）与多地上市 `listings`（禁止 `PRIVATE` 与重复 `(market, normalized_ticker)`）；`market: PRIVATE` 允许省略 `ticker` 以真实记录非上市核心主体。
- **三层硬隔离 `--pure-plays`（#157）**：新增 `ontology/purity.py`，`query <dir> --node <id> --pure-plays [--include-adjacent] [--json]` 按确定性硬隔离输出 `tier_1_verified_quantified`、`tier_2_unverified_estimated` 与 `tier_3_unquantified_or_disputed`；桶内按 `revenue_exposure_pct`（区间取中值降序并保留原区间）→ `profit_contribution_pct` → `supply_tier` → `company_id` → `business_id` 排序，Tier 3 不参与纯度排序；无 `--json` 时输出对齐终端对比表。
- **多本体统一加载器、证券索引与 `lookup`（#158）**：新增 `ontology/targets.py`、`ontology/securities.py`、`ontology/lookup.py`；支持组合加载 `--ontology`、`--investrag-root` + `--registry`（单 YAML 或目录扫描）与 `--manifest`（相对路径且防越界），默认 fail-fast、`--skip-invalid` 透传 `skipped_ontologies`；确定性代码归一（A 股/港股/美股与多地 `listings`），裸码跨市场冲突显式返回 `ambiguous` + `candidates`；`--query` 支持按公司名/`company_id` 检索 `PRIVATE` 实体，`--depth >= 1` 展开上下游邻接；`legacy_only` 卡强制标注 `legacy: true` 与 `verification_status: "unverified"`。
- **离线 HTML `Purity Tier` 竞品对比矩阵（#159）**：`build` 在 `GRAPH_DATA.nodePurityTiers` 中预计算与 CLI 100% 同源的三层分桶数据；`assets/explorer.js` 将节点详情升级为 11 列三层横向对比表，提供「仅看直接业务 / 含相邻」交互开关与 Tier 3 未排序提示。
- **标准只读 `Watchlist Contract` 导出（#160）**：新增 `ontology/watchlist.py` 与 `watchlist` 子命令，输出 `schema_version: 1` 的标准 JSON 契约，支持 `--node`/`--segment`/`--facet`/`--thesis`/`--market`/`--role`/`--include-external` 组合筛选，自动排除 `sink`/`bridge`、隔离 `external_items` 并提供 `by_node`/`by_thesis` 反向索引、非投资建议声明与零宿主路径保证。
- **无状态脱敏持仓穿透与替代风险雷达（#161）**：新增 `ontology/xray.py` 与 `xray` 子命令，兼容脱敏权重 JSON 与 `portfolio-sync` 管道输入（`--input -`），内存中执行严格白名单投影并静默丢弃账户/姓名/股数/成本/价格/绝对金额、零磁盘写入；输出 `weight_basis`（`explicit_weights`/`equity_only_normalized`/`equal_weight_fallback`）、互斥可加总 `coverage`（`Portfolio Coverage`）、6 维 `non_additive: true` 的 `Max Blast Radius`（`by_ontology`/`by_segment`/`by_node`/`by_global_alignment`/`by_customer_anchor`/`by_facet` + 可选 `revenue_weighted_exposure`、`adjacent_reference`）以及扫描 `substitute_for` 边的 `substitution_risks` 替代风险雷达。
- **文档同步与全仓治理闭环（#162）**：同步更新 `SKILL.md`、`README.md`、`LIMITATIONS.md`、`references/{method,visualization,acceptance}.md` 及双层 `CHANGELOG.md`，清理已过时的“独立 facet 筛选未实现”与旧版 `--pure-plays`/`node_kind` 描述，更新 `control-plane/skills.lock.json` 并通过技能全量测试、发布包自检与仓级 harness 校验。

## 未发布

- **第二个真实主题示例**（#133 / #134 / #135 / #136）：新增 `examples/high-speed-interconnect`，AI 服务器与数据中心高速电互连（连接器 / 飞线跳线 / 大 I-O）产业的未核验结构草图。5 环节 / 18 节点 / 18 条低置信度关系 / 4 族正交 facet（`form:` / `arch:` / `rate:` / `medium:`），无来源、无公司映射。节点粒度按**可竞争交付物**展开，与 `examples/pcb-industry` 的工序展开刻意不同。一条 `substitute_for` 边故意不填 `tipping_point`，`coverage.missingTippingPoints` 会显式报出；概念卡含公司候选发现队列（华丰科技 688629.SH 为溯源起点）但不写任何 exposure。测试：`tests/test_interconnect_example.py`，`scripts/acceptance.py` 示例清单扩为四套。
- **完成度分层**：新增结构草图、业务映射版、投资研究版三层判据；交付须声明市场与节点范围。声明面向某市场但零映射属交付异常，海外主体不得充抵。
- **技术证据分开**：业务归属、经济重要性、投资吸引力分别记录；业务成立而收入未单列时保留映射、占比记未知。
- 指数成分可用于候选发现，不得当作业务归属证据。
- 明确图谱独立于知识库：产业结构按外部流程建全，知识库覆盖不足只形成发现队列，不裁剪节点、不阻断发布。
- 发现队列改为知识库补齐清单，而不是公司上图前的等待区。

## Unreleased — 适配器迁移与投资研究字段（issue #28 / #29 / #30）

- `validate`, `coverage` and `build` accept `--config` for configurations outside the knowledge-base root; `build --adapter` verifies the configured adapter. Ten legacy registry configurations are included for migration.
- INVESTRAG reads selected-industry company mappings, legacy edge defaults and optional embedded edges, node table headers `ID`/`节点`, and spaced historical ranges. Production company and rendering parity remain incomplete; the legacy builder remains the supported production path.
- **量化暴露度**（#29）：exposure 新增可选 `revenue_exposure_pct`、`profit_contribution_pct`、`supply_tier`、`customer_anchors`，区间需升序且在 0–100 内。缺失表示未知，并在 `coverage` 新增的 `unquantifiedExposures` 中列为缺口，不填 0。
- **节点经济属性**（#30）：节点新增可选 `bom_share_pct`、`market_size`、`cr3_cr5`、`capex_intensity`；边新增可选 `pricing_power`、`cost_sensitivity`。详情面板展示这些字段，并保留“结构关系不证明利润传导”的声明。

## 未发布 — 结构查询、导出与冲击推演

- 新增可校验的可选 `theses`，以及按有向边、防环和深度限制的查询与冲击推演；关联公司仅反映 exposure，结构可达不代表受损或利润传导。
- 新增 NetworkX node-link JSON、GraphML 和 JSONL 导出；GraphML 以 `data_json` 保存完整节点及边属性。`pure-plays` 明确未量化，按 ID 列示而不按纯度排序。
- PCB 示例中的替代边已有待核实临界条件；其全部关系仍是低置信度且无公司映射。

## 未发布 — 技术生命周期与全球锚点

- 节点支持可选生命周期阶段和全球锚点，公司业务支持可选全球对齐属性；替代边必须填写可观测的替代临界条件。未填写的可选字段不推断。
- 图谱支持阶段筛选，详情展示阶段、全球锚点、替代临界条件和公司全球对齐属性；校验与合成数据行为测试覆盖字段。
- PCB 示例的激光钻孔替代机械钻孔边含待核实的 `tipping_point`，具体阈值仍需来源核定。

## 未发布 — 独立 MVP 与 PCB 示例

- **独立 generic MVP**：`SKILL.md` 明确不依赖已有知识库、旧图谱或旧生成器；补充「已核验 / 未核验 / 来源缺失」三态与人工核验红线，`coverage` 不判断来源真实性。
- **PCB 示例**：新增 `examples/pcb-industry`，真实 PCB 产业主题的未核验结构草图（4 环节、20 节点、17 条低置信度关系、无来源、无公司映射），并在 `references/acceptance.md` 给出可复现验收步骤。
- **可视化语义修复**：详情面板改用「指向此节点 / 从此节点出发」加关系语义，不再把 `uses` 等出边误称「下游」；低置信度边改为橙色（`#a84300`）虚线并在图例与文字中标注；关系筛选按钮显示中文语义而非英文词表 ID；公司业务卡把核验状态显示为中文徽标（如「未核验」），不再只藏在行尾英文。
- **测试**：新增 `tests/test_viewer_semantics.py`（静态断言 + Chromium 行为断言）与 `tests/test_pcb_example.py`；`scripts/acceptance.py` 纳入 PCB 示例。
- **术语边界**：低/中/高置信度与校验通过都不等于已核验，产物不得宣称自动核实的产业事实。
- **审查修复**：删除方向写反的三条应用→功能测试 `uses` 边并在 `concept.md` 记为词表缺口；按「A 的产出是 B 的输入」把 6 条工序先后边由 `processed_into` 改为 `feeds`，只保留材料真正转化的内层→压合；删除 `concept.md` 对受控词表的自行重定义；节点与边新增可选 `evidence`（与公司卡同级路径校验），`coverage` 新增 `missingEvidence` 缺证数与清单；移除无源的「约 30μm」；README/ACCEPTANCE/LIMITATIONS/visualization 按实测规模与入口更新，并声明 PCB 示例不复用旧 PCB 本体。

## 未发布 — 图谱公司列

- 节点右侧直接渲染公司业务映射：`●` 直接业务、`○` 相邻业务，超过三条折叠为「+N 家」，无映射显示「无公司映射」，不再只能进详情面板查看。
- 搜索框同时匹配已映射公司名与代码，输入公司名可定位其所在节点。
- 图谱按 1:1 自然宽度渲染并横向滚动，公司文字不再因缩放而不可读；泳道背景先绘制，避免后一环节遮住前一环节的公司列。

## 0.1.0 — 2026-10（首版开源发布）

首个可独立安装、可复现的版本。覆盖 spec #3 的 T1–T10：

- **T1 离线演示图**（#4）：`ontology.cli build` 输出单文件自包含 HTML；合成示例 `examples/demo-ontology`；无外部资源、无绝对路径、JSON payload 安全转义。
- **T2 节点探索**（#5）：搜索、环节/关系筛选、空态提示、详情面板（定义、上下游、卡点、facet、公司、证据）、键盘 Enter/Space、URL hash 恢复、缩放与重置、390px 响应式。
- **T3 公司 Exposure 与证据**（#6）：一家公司多业务不合并；direct/adjacent 不同徽标；无公司节点显示缺口；证据仅接受本体内相对路径。
- **T4 校验与覆盖**（#7）：`validate` 定位到本体/卡片/节点/证据；`coverage --json` 输出 `unmappedNodes`、`unresolved`、`staleAssignments`、`missingAssignments`、`invalidEvidence`、`unmigratedCards`、`errors`；校验失败不写产物。
- **T5 第二个行业**（#8）：`examples/demo-energy` 仅靠配置与内容新增，不改生成器；两个本体独立构建、节点 ID 不串域。
- **T6 通用 adapter**（#9）：`adapter: generic` 契约，`tests/fixtures/knowledge-base` 为可执行 fixture；路径缺失/越界/证据不存在给出可行动错误。
- **T7 INVESTRAG adapter**（#10）：`adapter: investrag` 复用 `01_sources/*`、`02_knowledge/*` 与 legacy `chain_nodes`/`chain_adjacent`/`chain_grade`；同时存在 exposures 与 legacy 字段时强制对账；仅 legacy 卡只读并标记未迁移。
- **T8 一键脚手架**（#11）：`init` 生成可运行最小本体；非空目标默认拒绝，`--force` 只补缺失文件。
- **T9 安装闭环**（#12）：注册到 `control-plane/registry.json`、纳入 `skills.lock.json` 与项目 profile，deploy plan dry-run 不写用户目录。
- **T10 开源发布包**（#13）：重写 `SKILL.md` 为十步主线（每步带完成判据）+ 四类触发分支 + 不使用场景；新增 `references/{method,visualization,adapters,acceptance}.md`、`QUICKSTART.md`、`LIMITATIONS.md`、`ACCEPTANCE.md`、`DATA-NOTICE.md`、本 CHANGELOG；新增本地发布自检 `scripts/acceptance.py` 与 CI `.github/workflows/to-ontology-ci.yml`。

### 审查后修复

- 公司卡任意字段的宿主绝对路径拒绝；`legacy: true` 不再绕过 exposure 必填字段。
- 节点 ID 的 segment 与第二段强制一致；`init --name` 同步重写 root 与节点前缀。
- `build --out` 必须位于 ontology 目录内。
- harness 树哈希只覆盖 git 可见文件，registry hash 使用相对路径，`git archive` 干净导出可复现 lock check。

### 破坏性变更

无。首版发布，此前形态未对外发布。
