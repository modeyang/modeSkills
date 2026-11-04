# 数据与许可声明（DATA-NOTICE）

## 许可

本技能随仓库以 **MIT License** 发布，全文见仓库根目录 [LICENSE](../../../LICENSE)（Copyright (c) 2026 yangg）。你可以自由使用、修改、再分发，需保留版权与许可声明。

## 演示数据与 PCB 示例

除 `examples/pcb-industry` 的真实产业主题外，`examples/`、`assets/templates/` 与 `tests/fixtures/` 下的公司名、证券代码、节点、关系、证据文件均为虚构占位内容。`examples/pcb-industry` 是来源缺失的 PCB 结构草图：没有已核验来源、没有公司映射，全部关系为低置信度，不能当作产业事实。

合成演示具体为：

- 公司名（示例感知科技、示例系统公司、合成储能公司等）不对应任何真实企业。
- 证券代码（`DEMO-A`、`DEMO-B`、`ENERGY-X`）不是真实代码，不指向任何交易所标的。
- 证据文件是自造的合成记录，不是研报、公告或访谈原文。
- 不含真实研报、持仓、账户、成本、盈亏、交易流水或个人信息。

因此**不要**从演示数据得出任何真实产业结论。PCB 示例的主题是真实的，但节点定义、卡点与关系未经来源核验，同样不能当作结论。用自己的来源替换后，证据字段必须指向真实可核验材料，并把 `verification_status` 如实填写。

## 第三方依赖

| 依赖 | 用途 | 许可 |
| --- | --- | --- |
| PyYAML (`pyyaml>=6`) | 读取 `ontology.yaml` 与公司卡 frontmatter | MIT |

除此之外无第三方运行时依赖；生成的 HTML 不引用任何外部脚本、样式表、字体或 CDN。仓库控制平面（`tools/skill_harness/`、`scripts/skill_harness.py`）只用 Python 标准库。

## 不含密钥与私有数据

技能内没有 API Key、token、cookie、私钥、账户信息或本机绝对路径。若你接入私有知识库，请把它放在本仓库之外的目录，用配置里的相对/本地路径指向，不要把私有原文提交进本仓库。

## 非投资建议

本技能与它生成的图谱是**研究结构工具**：

- 图谱是某一时点的静态结构快照，不含行情、估值、资金或交易信号。
- 节点覆盖度、关系强度、exposure 数量都不是推荐、评级或目标价。
- 任何未核验、来源缺失、低置信度的内容都未经核实；机器校验通过不代表来源真实。
- 使用者需自行核验来源并承担投资决策责任。作者与贡献者不对任何投资损失负责。

详见 [LIMITATIONS.md](LIMITATIONS.md) 与 [references/acceptance.md](references/acceptance.md)。
