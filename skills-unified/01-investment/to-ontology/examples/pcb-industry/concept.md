# PCB 产业链：未核验结构草图

本图谱整理的是真实 PCB 产业主题的公开结构性认知，**不是已核验的产业研究**：未检索或核验任何来源，未收集公司业务映射，所有关系均为低置信度。图谱里的节点和关系是待审计的研究骨架，不构成事实、排名或投资依据。

INVESTRAG 知识库里已有一套旧 PCB 本体（`02_knowledge/concepts/concept_PCB产业链本体.md` 与 `pcb-ontology-graph.html` 产物）。本示例**刻意不复用、不对齐**该旧模型：它是独立 MVP 的未核验草图，不作为第三套 PCB 模型对外使用；要改旧图谱请回知识库维护。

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

关系（`edges.json`）同样是候选结构，共 17 条、全部标为 `low`，不得当作已核验的供应关系。关系语义以 [references/method.md](../../references/method.md) 第 7 节的受控词表为准，本文件不重新定义 `feeds`、`uses`、`processed_into` 等词。

## 关系判断

本轮审查逐条核对 `processed_into` 是否真表示「A 经加工成为 B」。判据：只有输入材料在该步被消耗、转化为新物体时才保留 `processed_into`；同一块板继续流转到下一工序时，A 的产出是 B 的输入，用 `feeds`。

| 边 | 原关系 | 现关系 | 理由 |
| --- | --- | --- | --- |
| SMT 贴装 → 焊点检测 | processed_into | feeds | 贴装产出整板进入检测，检测不改变板体 |
| 压合 → 机械钻孔 | processed_into | feeds | 压合产出多层板，作为钻孔的输入 |
| 机械钻孔 → 孔金属化与电镀 | processed_into | feeds | 钻孔后仍是同一块板，电镀并非把它变成新物体 |
| 激光钻孔 → 孔金属化与电镀 | processed_into | feeds | 同上，成孔只是后续工序的输入 |
| 电镀 → 外层线路与阻焊 | processed_into | feeds | 电镀完成的板进入外层图形与阻焊 |
| 外层线路与阻焊 → 表面处理 | processed_into | feeds | 外层完成后进入表面处理，板体未转化为新物体 |
| 内层图形转移 → 压合 | processed_into | processed_into（保留） | 芯板与半固化片在压合中被粘合成多层板，输入材料确在此步转化 |

其余边未改：材料 → 覆铜板、覆铜板 → 内层、表面处理 → 电测、电测 → SMT、检测 → 功能测试都是 `feeds`；钻孔 `uses` 微钻、外层 `uses` 阻焊油墨；激光钻孔 `substitute_for` 机械钻孔表示路线替代。

### 已识别的词表缺口（已删除的边）

`edges.json` 原有的三条 `uses` 边（消费电子 / 汽车电子 / 服务器与数据中心 → 功能测试）已删除。方向写成「应用消费功能测试」与事实相反；真实含义更接近「应用需求方要求该环节做功能测试」，而受控词表没有表达「需求方要求 / 规格约束检测」的关系。本轮不新造关系，也不反过来用 `feeds` 硬塞：补齐需要先在 [references/method.md](../../references/method.md) 第 7 节扩充词表，再重新加边。

完成来源审计后，按 [references/acceptance.md](../../references/acceptance.md) 的三态（已核验 / 未核验 / 来源缺失）逐项更新，并同时更新本表的缺口与后续行动。不要把 `verification_status` 字段或 `validate` 通过当作核验结果。

钻孔替代边没有可追溯依据确定临界条件，因此 `tipping_point` 未填写，属于未知，coverage 会报告该缺口。

本示例的节点与边都没有填写 `evidence` 路径，`coverage` 的 `missingEvidence` 会显式报告缺证的节点数与边数（当前为 20 个节点、17 条边）；缺证不是通过，补证后该计数才会下降。
