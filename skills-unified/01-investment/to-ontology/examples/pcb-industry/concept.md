# PCB 产业链：未核验结构草图

本图谱整理的是真实 PCB 产业主题的公开结构性认知，**不是已核验的产业研究**：未检索或核验任何来源，未收集公司业务映射，所有关系均为低置信度。图谱里的节点和关系是待审计的研究骨架，不构成事实、排名或投资依据。

## 研究问题

1. PCB 制造涉及哪些材料、工序与装联环节，前后如何衔接？
2. 高多层、高频高速与车规场景分别把约束压到哪一段？
3. 哪些可核验的公司业务对应各环节？

## 环节说明

| 环节 | 功能 | 价值与议价来源 | 横向取舍 | 可测指标 |
| --- | --- | --- | --- | --- |
| 材料 | 提供基材、导电层与工艺耗材 | 材料等级决定板级性能上限 | 等级 / 成本 / 供应稳定性 | 介电常数、损耗、铜箔粗糙度 |
| 制造 | 把基材加工成多层 PCB | 良率与工艺窗口决定成本 | 层数 / 线宽 / 交付周期 | 良率、线宽、层间对位 |
| 装联 | 把元器件装到 PCB 上 | 装联精度与检测能力决定可靠性 | 批量 / 精度 / 换线效率 | 贴装精度、直通率 |
| 应用 | 定义板级性能与可靠性要求 | 需求等级决定材料与工艺选择 | 成本 / 可靠性 / 迭代速度 | 单机板面积、层数、认证周期 |

## 逐项状态

所有节点均为**来源缺失**：没有可追溯来源，`summary` 与 `bottleneck` 只是待核验的整理，不代表已核实结论。所有关系均为**低置信度**结构假设。公司映射为空，不能由此推断不存在相关公司。

| 节点 | 状态 | 待补 |
| --- | --- | --- |
| pcb.materials.copper_foil | 来源缺失 | 铜箔等级、粗糙度与供应格局来源 |
| pcb.materials.glass_fabric | 来源缺失 | 低介电玻纤布规格与供给来源 |
| pcb.materials.resin | 来源缺失 | 树脂体系与介电数据来源 |
| pcb.materials.copper_clad_laminate | 来源缺失 | 覆铜板等级与认证信息 |
| pcb.materials.solder_mask | 来源缺失 | 阻焊油墨规格与可靠性数据 |
| pcb.materials.micro_drill | 来源缺失 | 微钻寿命与加工能力来源 |
| pcb.fabrication.inner_layer | 来源缺失 | 线宽能力与良率数据 |
| pcb.fabrication.lamination | 来源缺失 | 层间对位与板厚控制数据 |
| pcb.fabrication.mechanical_drilling | 来源缺失 | 孔径与厚径比能力来源 |
| pcb.fabrication.laser_drilling | 来源缺失 | 激光成孔能力与 HDI 结构来源 |
| pcb.fabrication.plating | 来源缺失 | 电镀均匀性与填孔能力来源 |
| pcb.fabrication.outer_layer | 来源缺失 | 阻抗控制与阻焊能力来源 |
| pcb.fabrication.surface_finish | 来源缺失 | 表面处理类型与可靠性来源 |
| pcb.fabrication.electrical_test | 来源缺失 | 测试覆盖率与成本来源 |
| pcb.assembly.smt | 来源缺失 | 贴装精度与换线效率来源 |
| pcb.assembly.inspection | 来源缺失 | 检测能力与误报率来源 |
| pcb.assembly.functional_test | 来源缺失 | 功能测试覆盖与成本来源 |
| pcb.applications.consumer | 来源缺失 | 应用需求与板级规格来源 |
| pcb.applications.automotive | 来源缺失 | 车规认证与可靠性要求来源 |
| pcb.applications.server | 来源缺失 | 高多层与高速材料要求来源 |

关系（`edges.json`）同样是来源缺失的候选结构：`feeds` 表示前者的产出是后者的输入，`processed_into` 表示工序先后，`uses` 表示工序或应用消费某对象，`substitute_for` 表示技术路线替代。全部标为 `low`，不得当作已核验的供应关系。

完成来源审计后，按 [references/acceptance.md](../../references/acceptance.md) 的三态（已核验 / 未核验 / 来源缺失）逐项更新，并同时更新本表的缺口与后续行动。不要把 `verification_status` 字段或 `validate` 通过当作核验结果。
