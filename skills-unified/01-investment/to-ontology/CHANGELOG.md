# Changelog

本技能遵循 [Semantic Versioning](https://semver.org/)。首版为 `0.1.0`，是开源发布包版本，接口仍可能小幅调整。

## Unreleased — issue #28 in progress

- `validate`, `coverage` and `build` accept `--config` for configurations outside the knowledge-base root; `build --adapter` verifies the configured adapter. Ten legacy registry configurations are included for migration.
- INVESTRAG reads selected-industry company mappings, legacy edge defaults and optional embedded edges, node table headers `ID`/`节点`, and spaced historical ranges. Production company and rendering parity remain incomplete; the legacy builder remains the supported production path.

## 0.2.0 — 未发布：投资研究字段

- **量化暴露度**（#29）：exposure 新增可选 `revenue_exposure_pct`、`profit_contribution_pct`、`supply_tier`、`customer_anchors`，区间需升序且在 0–100 内。缺失表示未知，并在 `coverage` 新增的 `unquantifiedExposures` 中列为缺口，不填 0。
- **节点经济属性**（#30）：节点新增可选 `bom_share_pct`、`market_size`、`cr3_cr5`、`capex_intensity`；边新增可选 `pricing_power`、`cost_sensitivity`。详情面板展示这些字段，并保留“结构关系不证明利润传导”的声明。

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
