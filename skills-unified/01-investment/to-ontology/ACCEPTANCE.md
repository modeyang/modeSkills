# 最终验收记录（T1–T10，#4–#13）

本表只记录可重复的证据与当前限制；“通过”表示该 ticket 的验收点有对应实现和验证，并非功能无缺陷。`examples/demo-*` 为合成数据，`examples/pcb-industry` 与 `examples/high-speed-interconnect` 为真实主题的未核验草图；静态图谱不含行情，不构成投资建议。

| Ticket | 范围 | 状态 | 验收证据 |
| --- | --- | --- | --- |
| [#4](https://github.com/modeyang/modeSkills/issues/4) T1 | 离线演示图 | 通过 | `tests/test_cli.py::test_build_and_validate` 检查 3 节点、2 关系、单 HTML、无外部资源与宿主路径；`test_safe_json` 检查转义；合成标识见 `examples/demo-ontology/`。 |
| [#5](https://github.com/modeyang/modeSkills/issues/5) T2 | 节点探索 | 通过（有条件） | `test_browser_explorer` 使用 Chromium + `tests/browser-assertions.js` 验证筛选、重置、hash、390px 与脚本错误；`test_explorer_controls_are_present_in_built_document` 检查 DOM。没有 Chromium 时浏览器测试跳过，必须另行在浏览器复核。 |
| [#6](https://github.com/modeyang/modeSkills/issues/6) T3 | 公司 Exposure | 通过 | `test_company_exposures_and_evidence_in_graph`、`test_invalid_evidence_and_reconciliation` 验证 direct/adjacent、证据、越界与双写；demo 视觉节点含多家公司，运动节点为空。 |
| [#7](https://github.com/modeyang/modeSkills/issues/7) T4 | 校验与覆盖 | 通过 | `test_invalid_config_and_edges_do_not_write`、`test_coverage_warns_when_successful_build_has_missing_mapping`、`test_coverage_distinguishes_invalid_references_and_assignments`、`test_validate_errors_identify_objects`。覆盖报告将缺口、未解析、陈旧与无效证据分开。 |
| [#8](https://github.com/modeyang/modeSkills/issues/8) T5 | 第二行业 | 通过 | `tests/test_second_ontology.py` 验证两套配置独立构建、仅改配置扩展和无效输入失败；`examples/demo-energy`；最小步骤在 [references/method.md](references/method.md)。 |
| [#9](https://github.com/modeyang/modeSkills/issues/9) T6 | 通用 adapter | 通过 | [references/adapters.md](references/adapters.md) 与 `tests/fixtures/knowledge-base`；`tests/test_generic_adapter.py` 验证临时知识库构建、coverage、重复构建一致和路径错误。 |
| [#10](https://github.com/modeyang/modeSkills/issues/10) T7 | INVESTRAG adapter | 通过 | `tests/test_investrag_adapter.py` 覆盖 legacy-only、双写一致与冲突、direct/adjacent、证据及共享 CLI；fixture 为合成数据。 |
| [#11](https://github.com/modeyang/modeSkills/issues/11) T8 | `init` | 通过 | `test_init_empty_then_validate_and_build`、`test_init_refusal_and_safe_force_repeat`、`test_init_rejects_invalid_slug_and_symlink_escape`；模板含合成来源、证据与免责声明。 |
| [#12](https://github.com/modeyang/modeSkills/issues/12) T9 | 注册与安装计划 | 通过 | `tests/skill_harness/test_to_ontology_registration.py` 检查 registry、lock、deploy plan 与缺失注册；本次运行：harness 38 测试全绿，`registry validate` ok、`lock check` diff_count 0（lockfile 在本轮重新生成）。 |
| [#13](https://github.com/modeyang/modeSkills/issues/13) T10 | 发布包、CI | 通过 | [QUICKSTART.md](QUICKSTART.md)、[LIMITATIONS.md](LIMITATIONS.md)、[DATA-NOTICE.md](DATA-NOTICE.md)、四份 `references/`、本表、`.github/workflows/to-ontology-ci.yml`；`scripts/acceptance.py` 0 failure（文档齐全、当时的三套示例 validate/coverage/build、HTML 无外部资源/无宿主路径/安全转义/免责声明）；当时技能 40 测试全绿；Markdown 源码扫描无宿主路径。该行保留为 T10 交付时的历史证据，示例数量与测试数已随后续变更增长。 |

## 本轮增量：独立 MVP 与 PCB 示例

- 独立 generic MVP 与三态（已核验 / 未核验 / 来源缺失）写在 [SKILL.md](SKILL.md) 与 [references/acceptance.md](references/acceptance.md)。
- [examples/pcb-industry](examples/pcb-industry) 是真实 PCB 主题的未核验结构草图：20 节点、17 条低置信度关系、无来源、无公司映射；`coverage` 预期全部节点在 `unmappedNodes`，`missingEvidence` 报 20 个节点、17 条边缺证。本示例刻意不复用知识库里的旧 PCB 本体。
- 可视化语义：`tests/test_viewer_semantics.py` 断言详情面板不再出现「上游/下游」、低置信度边为虚线且带文字、公司业务显示中文「未核验」徽标；浏览器断言在 Chromium 中执行，无 Chromium 时跳过。
- `tests/test_pcb_example.py` 断言 PCB 示例保持「真实主题 + 来源缺失 + 全部低置信度 + 无公司卡」，`processed_into` 只保留内层→压合，构建产物无外部资源与宿主路径。
- `tests/test_cli.py::test_node_and_edge_evidence_paths_are_validated_and_counted` 覆盖节点/边 `evidence` 的路径校验、`coverage.missingEvidence` 缺证计数与构建失败不写产物；测试项目已在 `tests/test_pcb_example.py` 中按实测更新为 17 条边。
- `scripts/acceptance.py` 现在自检三套示例（本轮新增第二个真实主题示例后增至四套，见下节）。

## 本轮增量：第二个真实主题示例（#133）

- 新增 [examples/high-speed-interconnect](examples/high-speed-interconnect)：真实 AI 服务器与数据中心高速电互连主题的未核验结构草图。5 环节（材料 / 工艺 / 器件 / 系统 / 应用）、18 节点、18 条低置信度关系、4 族正交 facet（`form:` / `arch:` / `rate:` / `medium:`）、无来源、无公司映射。
- 节点粒度按可竞争交付物展开，与 `examples/pcb-industry` 的工序展开刻意不同：两者不复用、不对齐，高速 PCB 基材留在 PCB 本体。
- 一条 `substitute_for` 边（板内飞线跳线 → 高速背板连接器）故意不填 `tipping_point`，`coverage` 预期将其报为 `missingTippingPoints`，索引 11；这是可见缺口而非遗漏。
- 概念卡含公司候选发现队列（华丰科技 688629.SH 为溯源起点，含安费诺、泰科、中航光电、鼎通科技、博威合金等），逐条写角色、现状与入库前缺口；**不写任何 exposure**，队列成员标注为未核验候选。
- `tests/test_interconnect_example.py` 断言结构契约（环节、18 节点、facet 家族、18 条 low 边、processed_into 只用于真实材料转化）、覆盖缺口（18 个未映射节点、18/18 缺证、唯一替代缺口索引 11）、产物安全（18 条低置信度边、无外部资源、无宿主路径、含免责声明）与内容约束（无公司卡、概念卡含来源缺失与发现队列）。
- `scripts/acceptance.py` 的示例清单扩为四套；本轮实测：技能 215 测试全绿，`acceptance.py` 0 failure；`lock check` 0 差异、`registry validate` 0 error。

## #28 迁移状态（未完成）

`tests/test_investrag_selection_cli.py` 覆盖外置 `--config`、行业公司筛选、未闭合公司 frontmatter、旧边默认值、缺失及无效 JSON 边块、节点表表头、标记范围及路径校验。公司映射表不再覆盖节点定义表，CLI 回归测试覆盖此情况。无行业标记的未闭合 frontmatter 也会报错，因为不能确认其归属；任何格式错误或未闭合的 JSON 代码块也会阻止构建。10 份配置已迁入 `investrag/registry/`。

只读生产验证：一张未闭合卡片使全部 10 个行业失败；AI 制药、医疗、网络安全分别有 10、21、1 条 exposure 缺少核验状态；机器人、医疗、网络安全存在未注册 facet。端侧 AI、PCB、热管理另有卡片触发宿主路径校验，其中部分是斜杠分隔的文本，仍须人工确认，不能降低路径校验。未改写生产知识库，也未将生产数据纳入仓库。

早期只读对比（当时的解析器行为；后续节点默认值已修正）：按旧解析器的节点 ID、名称、环节、标记、外部引用、上下游及卡点逐字段比较，10 个行业的节点 ID 数均一致；机器人节点字段现已一致。PCB 的 12 个卡点及医疗的 2 个卡点因通用引擎要求非空而使用默认值；医疗另有 2 个节点的来源/摘要字段因通用引擎采用说明字段而不同。10 个行业的边按端点、关系、置信度、标记及可用来源字段逐项比较均一致。公司映射按旧构建器与 adapter 的卡片身份、节点、角色和 grade 多重集比较：6 个行业一致；端侧 AI 缺 1 条、PCB 缺 2 条、热管理缺 1 条（对应路径校验阻止的卡片），医疗多 3 条业务 exposure。未闭合卡片不可比较，公司其他元数据、证据、完整 HTML 及交互行为尚未验证对等。

本轮使用生产知识库的当前工作树只读复核 10 个注册行业：旧构建器 `attach_company_cards` 与 adapter 输出按卡片身份、节点、角色、grade 多重集比较，结果如下（数量不包含解析失败的未闭合卡片；adapter 即使有校验错误也仅用于诊断，不能据此发布图谱）：

| 行业 | 旧映射数 | adapter exposure 数 | 旧有而 adapter 缺少 | adapter 额外记录 |
| --- | ---: | ---: | ---: | ---: |
| PCB | 42 | 40 | 2 | 0 |
| 机器人 | 63 | 63 | 0 | 0 |
| AI 制药 | 47 | 47 | 0 | 0 |
| 医疗 | 18 | 21 | 0 | 3 |
| 端侧 AI | 36 | 35 | 1 | 0 |
| 固态电池 | 16 | 16 | 0 | 0 |
| 网络安全 | 33 | 33 | 0 | 0 |
| 热管理 | 27 | 26 | 1 | 0 |
| 磷化铟 | 8 | 8 | 0 | 0 |
| 商业航天 | 21 | 21 | 0 | 0 |

医疗多出的 3 条均是已有同一公司、节点、角色和 grade 映射下的独立业务 exposure；按这些字段去重后与旧映射一致，不能删除业务记录。新增合成 CLI 回归验证多个业务记录保留且各自证据仍须通过校验。端侧 AI 缺失卡片含真实宿主绝对路径，应在源知识库修正；PCB 的两张卡片及热管理的一张卡片命中斜杠分隔业务文本，与绝对路径存在歧义，保留现有防泄漏校验，等待安全的数据格式或解析方案。本轮未改动生产知识库、未复制或导出生产卡片。

13 个行业构建、完整公司和交互行为对等、移除旧引擎均未通过验收；新页面未实现全部旧版热管理能力，保留旧引擎。

## #28 后续只读复核（2026-11-03）

历史复核时，所有缺少 frontmatter 的 Markdown 和其他行业缺少业务证据的 exposure 都会阻止校验；这两个行为已在后续审查修复。现在普通无 frontmatter 笔记可跳过，按公司卡文件名或字段识别的无 frontmatter 卡片仍报错；frontmatter 不是映射或映射字段格式错误仍报错。选中行业的业务 exposure 完整校验，其他行业的业务证据须通过对应行业校验。无映射但格式正确的公司卡仍在 coverage 和页面中明确提示。旧版节点的空卡点在产物中保留为空，来源字段保留旧版默认值；说明继续独立用于通用页面的摘要。

历史生产知识库只读复核（采用当时的严格跨行业校验，非当前重新运行结果）：全部 10 个行业均报告一张未闭合 frontmatter、一份缺少 frontmatter 的 Markdown，以及跨行业合计 32 条缺少核验状态的业务记录；需由数据维护者核实卡片和目录内容并补充真实核验状态，不能推测。机器人、医疗、网络安全的 facet 注册问题仍需核实。端侧 AI 的真实宿主路径需源数据修正；PCB 和热管理的斜杠文本与路径存在歧义，仍需人工确认，未放宽检测。由于严格校验失败，不能宣称生产构建或业务证据对等。

浏览器方面仍未完成 10 个行业逐一对比；旧版热管理能力以及公司级 hash、桥接节点和关系强弱等差异仍待验收。13 行业来源未核实，保留旧引擎。所有测试产物使用合成数据。

## 本轮可重复验证

从技能目录：

```sh
uv run --with pyyaml python -m unittest discover -s tests -v
uv run --with pyyaml python scripts/acceptance.py
```

从仓库根目录：

```sh
python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check
git diff --check
```

`acceptance.py` 将四套示例复制到临时目录，在本体内构建并检查输出，避免改动已提交示例；CI 在干净 checkout 执行同一组检查。`coverage` 的示例预期缺口：`demo.act.motion`、`energy.capture.solar`，`examples/pcb-industry` 的全部 20 个节点（且 20 节点 / 17 边缺证），以及 `examples/high-speed-interconnect` 的全部 18 个节点（且 18 节点 / 18 边缺证、1 条替代临界条件缺失）；四套均无 unresolved/error。

## 尚未覆盖的 spec 能力

- Facet 独立筛选、公司级 hash、桥接节点专门语义未实现；关系置信度现在只用实线/虚线区分高/中与低，未做更多分档样式。见 [LIMITATIONS.md](LIMITATIONS.md)。不把这些 spec 愿景写作已交付。
- PyYAML 安装需要可用依赖源；图谱运行时离线。真实知识库的数据许可、事实与隐私必须由使用者自行核验。

## 审查后修复（2026-11-04，PCB 拓扑与文档一致性）

独立审查复现的内容错误已逐条修复：

- 删除方向写反的三条「应用 → 功能测试」`uses` 边；受控词表没有「需求方要求检测」的关系，缺口记在 `examples/pcb-industry/concept.md`，不新造关系。
- 6 条单纯工序先后边由 `processed_into` 改为 `feeds`（SMT→焊点检测、压合→机械钻孔、机械钻孔/激光钻孔→电镀、电镀→外层、外层→表面处理）；只有内层芯板被压合成多层板的 `inner_layer → lamination` 保留 `processed_into`。逐条理由见 `examples/pcb-industry/concept.md`。
- 删除 `concept.md` 对 `processed_into` / `uses` 的自行重定义，语义统一回 `references/method.md` 第 7 节。
- 节点与边新增可选 `evidence`，与公司卡同样校验存在、相对、无宿主路径；`coverage` 新增 `missingEvidence`（缺证节点/边数与清单），无证据不再静默通过。
- 关系筛选按钮显示中文语义；低置信度样式文档统一为实现的橙色虚线；移除节点卡点里无来源的「约 30μm」。
- README / LIMITATIONS / visualization / ACCEPTANCE 按实测规模（20 节点、17 边、40 测试）更新；README 不再宣称旧图谱由本技能构建，改为「通用 MVP + 外部知识库」的准确描述。

验证命令：`uv run --with pyyaml python -m unittest discover -s tests -v`（40 tests）、`uv run --with pyyaml python scripts/acceptance.py`（0 failure）、`python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v`。

## 审查后修复（2026-10-28）

独立代码审查发现 1 个 P0、2 个 P1，已修复并复验：

- **P0 锁文件不可复现**：harness 的树哈希曾包含 gitignored 运行时文件，且 registry hash 序列化绝对路径。现只哈希 git 可见文件（tracked + untracked non-ignored，排除 runtime 目录），registry hash 使用相对路径。`git archive` 干净导出中 `lock check` 与 38 项 harness 测试通过。
- **P1 任意卡片字段泄漏宿主路径**：公司卡 frontmatter 现在递归拒绝用户主目录前缀、盘符等宿主绝对路径，不再只检查 evidence。
- **P1 `legacy: true` 绕过校验**：只有 adapter 生成的 legacy 记录可跳过字段校验；用户手写 `legacy: true` 会正常报错，不再出现 validate 通过、build 抛 traceback。
- **补充回归**：节点 ID 的 segment 必须与节点 ID 第二段一致；`init --name` 会同步重写 root 与节点前缀；`--out` 必须在 ontology 目录内；T3 恢复独立公司/证据断言测试。
