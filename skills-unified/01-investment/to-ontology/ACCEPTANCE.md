# 最终验收记录（T1–T10，#4–#13）

本表只记录可重复的证据与当前限制；“通过”表示该 ticket 的验收点有对应实现和验证，并非功能无缺陷。示例均为合成数据；静态图谱不含行情，不构成投资建议。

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
| [#13](https://github.com/modeyang/modeSkills/issues/13) T10 | 发布包、CI | 通过 | [QUICKSTART.md](QUICKSTART.md)、[LIMITATIONS.md](LIMITATIONS.md)、[DATA-NOTICE.md](DATA-NOTICE.md)、四份 `references/`、本表、`.github/workflows/to-ontology-ci.yml`；`scripts/acceptance.py` 0 failure（文档齐全、两 demo validate/coverage/build、HTML 无外部资源/无宿主路径/安全转义/免责声明）；技能 27 测试全绿；Markdown 源码扫描无宿主路径。 |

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

`acceptance.py` 将两个示例复制到临时目录，在本体内构建并检查输出，避免改动已提交示例；CI 在干净 checkout 执行同一组检查。`coverage` 的示例预期缺口：`demo.act.motion`、`energy.capture.solar`；两者均无 unresolved/error。

## 尚未覆盖的 spec 能力

- Facet 独立筛选、公司级 hash、桥接节点专门语义、关系强弱样式未实现；见 [LIMITATIONS.md](LIMITATIONS.md)。不把这些 spec 愿景写作已交付。
- PyYAML 安装需要可用依赖源；图谱运行时离线。真实知识库的数据许可、事实与隐私必须由使用者自行核验。
