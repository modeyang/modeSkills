# 最终验收记录（T1–T10，#4–#13）

本表只记录可重复的证据与当前限制；“通过”表示该 ticket 的验收点有对应实现和验证，并非功能无缺陷。`examples/demo-*` 为合成数据，`examples/pcb-industry` 为真实主题的未核验草图；静态图谱不含行情，不构成投资建议。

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
| [#13](https://github.com/modeyang/modeSkills/issues/13) T10 | 发布包、CI | 通过 | [QUICKSTART.md](QUICKSTART.md)、[LIMITATIONS.md](LIMITATIONS.md)、[DATA-NOTICE.md](DATA-NOTICE.md)、四份 `references/`、本表、`.github/workflows/to-ontology-ci.yml`；`scripts/acceptance.py` 0 failure（文档齐全、三套示例 validate/coverage/build、HTML 无外部资源/无宿主路径/安全转义/免责声明）；技能 40 测试全绿；Markdown 源码扫描无宿主路径。 |

## 本轮增量：独立 MVP 与 PCB 示例

- 独立 generic MVP 与三态（已核验 / 未核验 / 来源缺失）写在 [SKILL.md](SKILL.md) 与 [references/acceptance.md](references/acceptance.md)。
- [examples/pcb-industry](examples/pcb-industry) 是真实 PCB 主题的未核验结构草图：20 节点、17 条低置信度关系、无来源、无公司映射；`coverage` 预期全部节点在 `unmappedNodes`，`missingEvidence` 报 20 个节点、17 条边缺证。本示例刻意不复用知识库里的旧 PCB 本体。
- 可视化语义：`tests/test_viewer_semantics.py` 断言详情面板不再出现「上游/下游」、低置信度边为虚线且带文字、公司业务显示中文「未核验」徽标；浏览器断言在 Chromium 中执行，无 Chromium 时跳过。
- `tests/test_pcb_example.py` 断言 PCB 示例保持「真实主题 + 来源缺失 + 全部低置信度 + 无公司卡」，`processed_into` 只保留内层→压合，构建产物无外部资源与宿主路径。
- `tests/test_cli.py::test_node_and_edge_evidence_paths_are_validated_and_counted` 覆盖节点/边 `evidence` 的路径校验、`coverage.missingEvidence` 缺证计数与构建失败不写产物；测试项目已在 `tests/test_pcb_example.py` 中按实测更新为 17 条边。
- `scripts/acceptance.py` 现在自检三套示例。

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

`acceptance.py` 将三套示例复制到临时目录，在本体内构建并检查输出，避免改动已提交示例；CI 在干净 checkout 执行同一组检查。`coverage` 的示例预期缺口：`demo.act.motion`、`energy.capture.solar`，以及 `examples/pcb-industry` 的全部 20 个节点（全部缺公司映射，且 20 节点 / 17 边缺证）；三者均无 unresolved/error。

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
