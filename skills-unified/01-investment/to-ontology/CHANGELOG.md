# Changelog

本技能遵循 [Semantic Versioning](https://semver.org/)。首版为 `0.1.0`，是开源发布包版本，接口仍可能小幅调整。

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
