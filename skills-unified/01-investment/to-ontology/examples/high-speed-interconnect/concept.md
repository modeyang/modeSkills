# AI 服务器与数据中心高速电互连产业链：未核验结构草图

本图谱整理的是真实高速电互连产业主题的公开结构性认知，**不是已核验的产业研究**：未检索或核验任何来源，未收集公司业务映射，所有关系均为低置信度。图谱里的节点和关系是待审计的研究骨架，不构成事实、排名或投资依据。

与 `examples/pcb-industry` 的关系：两者**刻意不复用、不对齐**。PCB 示例按加工工序展开（材料 → 制造 → 装联 → 应用），本示例按**可竞争交付物**展开（材料 → 工艺 → 器件 → 系统 → 应用）。高速 PCB 基材属于 PCB 本体范围，本示例不复制它的材料树，也不在此建第二个 PCB 本体；需要材料侧细节时请回到 PCB 本体。

## 研究问题

1. 112G 到 224G PAM4 的代际迁移，把物理瓶颈压在上游材料、冲压模具、还是器件端接与测试验证上？
2. 板内飞线跳线（Flyover）与高速背板连接器是替代关系还是共存关系？替代的可观测临界条件是什么？
3. 正交直插架构取消中间背板后，价值量从背板连接器迁移到了哪里？
4. 哪些公司的哪块业务直接对应这些器件（而不是只在报告里被提到）？
5. 光互连在什么距离与成本条件下替代直连铜？

## 环节说明

| 环节 | 功能 | 价值与议价来源 | 横向取舍 | 可测指标 |
| --- | --- | --- | --- | --- |
| 上游材料 | 提供导电弹性基材、绝缘塑件、镀层化学与裸线 | 材料等级决定通道损耗上限与插拔寿命 | 导电率 / 弹性 / 耐热 / 成本 | 抗拉强度、导电率 IACS、Dk/Df、Skew |
| 精密模具与测试工艺 | 把材料成型为端子与塑件，并验证信号完整性 | 模具精度与去嵌能力决定良率与验证可信度 | 精度 / 节拍 / 模具寿命 | 冲压步距公差、去嵌残差、TDR 阻抗偏差 |
| 互连器件 | 交付可插拔的高密度差分互连产品 | 密度与通道损耗决定单机可承载带宽 | 速率 / 密度 / 散热 / 成本 | 差分对密度、插损 dB/inch、串扰 dB |
| 算力与网络子系统 | 把器件组织成加速板、交换与接入网络 | 拓扑与散热决定集群有效吞吐 | 拓扑 / 功耗 / 交付周期 | 端口数、时延、风阻与热流密度 |
| 终端应用 | 定义速率、密度与可靠性等级 | 需求等级反向决定上游选型 | 性能 / TCO / 运维兼容 | MFU、长尾时延、单比特成本 |

## 逐项状态

所有节点均为**来源缺失**：没有可追溯来源，`summary` 与 `bottleneck` 只是待核验的整理，不代表已核实结论。所有关系均为**低置信度**结构假设。公司映射为空，不能由此推断不存在相关公司。

| 节点 | 状态 | 待补 |
| --- | --- | --- |
| interconnect.materials.copper_alloy | 来源缺失 | 铜合金牌号规格与弹性/导电指标来源 |
| interconnect.materials.engineering_plastic | 来源缺失 | LCP / PPS 介电与耐热数据来源 |
| interconnect.materials.plating_chemistry | 来源缺失 | 镀层厚度与插拔寿命测试来源 |
| interconnect.materials.raw_twinax_cable | 来源缺失 | 差分裸线损耗与 Skew 规格来源 |
| interconnect.tooling.precision_mold | 来源缺失 | 模具精度与寿命来源 |
| interconnect.tooling.high_speed_stamping | 来源缺失 | 冲压公差与接触力衰减来源 |
| interconnect.tooling.high_frequency_testing | 来源缺失 | 去嵌方法与阻抗测试口径来源 |
| interconnect.components.backplane_connector | 来源缺失 | 厂商规格书与速率等级来源 |
| interconnect.components.flyover_cable_assembly | 来源缺失 | 端接工艺与损耗数据来源 |
| interconnect.components.orthogonal_connector | 来源缺失 | 正交架构产品说明来源 |
| interconnect.components.io_cage_connector | 来源缺失 | 笼子散热与 EMI 指标来源 |
| interconnect.components.external_dac_cable | 来源缺失 | DAC 长度-损耗曲线来源 |
| interconnect.components.optical_transceiver | 来源缺失 | 光模块功耗与成本口径来源 |
| interconnect.subsystems.ai_accelerator_board | 来源缺失 | 加速板拓扑与散热要求来源 |
| interconnect.subsystems.scaleup_switch_box | 来源缺失 | Scale-Up 交换规格来源 |
| interconnect.subsystems.top_of_rack_switch | 来源缺失 | ToR 端口密度与风道来源 |
| interconnect.applications.hyperscale_ai_cluster | 来源缺失 | 集群网络拓扑与 MFU 口径来源 |
| interconnect.applications.enterprise_data_center | 来源缺失 | 企业级 TCO 与兼容性要求来源 |

关系（`edges.json`）同样是候选结构，共 18 条、全部标为 `low`，不得当作已核验的供应关系。关系语义以 [references/method.md](../../references/method.md) 第 7 节的受控词表为准，本文件不重新定义 `feeds`、`uses`、`processed_into` 等词。

### 关系取舍说明

- `processed_into` 只用于材料真的被加工成另一种交付物的情形（带材/塑件→接插件、裸线→线缆总成）；工序先后与设备供应一律用 `feeds` / `uses`。
- 正交直插架构取消中间背板，但仍由同一套端子和塑件加工而来，因此保留 `high_speed_stamping → orthogonal_connector`；它消费的是同一个交换子系统，重复再连一条只会让同一笔需求被算两次，所以**不**单独建下游边，靠 `arch:direct_mate` facet 与文字说明区分。
- 光模块与外部铜缆是同一面板端口下的不同介质选择，无直接供应关系，因此用 `adjacent_to`，不写成 `substitute_for`（本轮没有可观测的替代临界条件证据）。
- 全部 18 个节点至少出现在一条关系里，不存在孤立节点；孤立节点会让覆盖报告看起来“完整”，实际却是漏水。左侧只有入边、没有出边的器件（如正交连接器、光模块）是草图口径，不表示它们没有下游。

## 缺口：替代临界条件未知

`interconnect.components.flyover_cable_assembly` → `interconnect.components.backplane_connector` 是一条 `substitute_for` 边，但**故意不填** `tipping_point`。要填它，至少需要以下同口径证据：

- 在相同链路长度、相同通道速率（108G/112G/224G PAM4）下的总成本对比（连接器 + 背板 PCB 加工 vs 跳线总成 + 端接）；
- 两种方案的实测插损与串扰对比，以及良率与交付周期；
- 客户侧的架构采用记录（谁在什么速率下改用了哪种架构）。

在拿到这些证据前，覆盖报告会把这条边报为 `missingTippingPoints`。这是**可见缺口**，不是遗漏，也不是“替代已经发生”的结论。

## 公司候选发现队列

本节是**研究待办清单**，不是业务归属主张。清单里的公司名与证券代码只是候选，示例本身**不写任何 exposure**：没有一手披露文件，写 exposure 就是编造。队列中的真实公司名与代码不代表已核验归属，也不能当作推荐清单引用。

| 节点 | 角色 | 候选 | 现状 | 入库前缺什么 |
| --- | --- | --- | --- | --- |
| interconnect.components.backplane_connector | core | 华丰科技（688629.SH） | 仅名单 | 年报业务段或招股书中对高速背板连接器产品的直接描述与收入归属；速率等级（112G/224G）与客户导入节奏的一手证据 |
| interconnect.components.flyover_cable_assembly | core | 华丰科技（688629.SH） | 仅名单 | 明确区分“线缆组件总成”与“连接器”两个交付物的产品说明；是否为 Near-Chip 架构供货的证据 |
| interconnect.components.io_cage_connector | related | 华丰科技（688629.SH） | 仅名单 | 笼子/连接器是否作为独立在售产品披露，或仅为整机配套 |
| interconnect.components.backplane_connector | core | 安费诺（APH.N）、泰科电子（TEL.N） | 外部参照 | 保留海外主体作为全球基准，不伪造 A 股替身；需海外规格书与客户架构采用记录 |
| interconnect.components.backplane_connector | related | 中航光电（002179.SZ） | 仅名单 | 特种与数据通信连接器业务的收入拆分，是否存在 112G 独立交付物 |
| interconnect.tooling.high_speed_stamping | related | 鼎通科技（688668.SH） | 仅名单 | 其交付是连接器端子/壳体等精密结构件（二级配套），与成品连接器不可混为一谈；需确认 tier_2 配套关系的一手证据 |
| interconnect.materials.copper_alloy | core | 博威合金（601137.SH） | 仅名单 | 高导耐热铜合金带材是否通过连接器厂商的端子冲压认证；客户认证公告或供应协议 |

处置规则：

- 代码冲突未解决时写「待核」，不择一。
- 只有名单的候选写「仅名单」，不得直接标 `direct`；`adjacent` 也必须有具体业务相邻证据。
- 库内没有公司卡，不等于该节点没有核心公司；节点保留，缺口留在本队列。
- 候选进入 exposure 的前提是可追溯的一手来源落地，并逐条披露来源路径与检索日期。

## 下一步

1. 为每个节点补一手来源（规格书、财报业务段、客户认证公告），落进 `sources/` 与 `extracted/`；
2. 给节点与边填 `evidence`，把缺证计数降到可解释范围；
3. 用业务 exposure 承接已核验的公司业务，把完成度从「结构草图」升级为「业务映射版」；
4. 补齐上面那条替代边的 `tipping_point`。
