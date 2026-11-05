# 方法参考：产业链本体图谱

十步方法的语义细节。步骤与完成判据见 [SKILL.md](../SKILL.md)；这里是「为什么要这样建模」和「怎样判定合规」。

## 1. 立研究问题

没有问题的本体只会长成装饰性分类树。先写 3–5 个要用图谱回答的问题，例如「这条赛道的卡点在上游材料还是在封装」「哪些公司是直接业务、哪些只是相邻」「换技术路线后谁的收入暴露会变」。

问题写进 `concept.md` 的正文，节点只在能服务某个问题时才建。

可在 `ontology.yaml` 的可选 `theses` 列表中记录可证伪假说：

```yaml
theses:
  - id: supply-constraint
    statement: 某环节供给约束可能影响后续环节
    critical_path: [demo.sense.vision, demo.compute.controller]
    key_drivers: [交付周期]
    falsification_triggers: [交付周期持续恢复正常]
```

每个假说的 id 必须唯一且为小写 slug；陈述、关键路径、驱动因素和证伪条件均不能为空，路径节点必须已声明。路径仅记录研究者的假说，不验证边的连接、因果或来源。

## 2. 来源审计

来源、抽取、知识、判断四层分开，不把模型推断写成来源事实。

- `sources/`：原文、转述、会议纪要、公告；保留路径或 URL、日期、作者。
- `extracted/`：从单篇材料抽出的实体、数字、候选结论，带 `as_of`。
- 单篇来源不足以支撑一个节点的定义，除非它是该环节的原始一手材料（标准、公告、财报）。

完成判据：每个节点的 `summary` / `bottleneck` 能指回 `extracted/` 里的具体记录。

## 3. 对象、业务与证券分离

三个层级，永不合并：

| 层级 | 例子 | 约束 |
| --- | --- | --- |
| 本体对象（节点） | `demo.compute.controller` | 稳定 ID，随环节而非公司变化 |
| 公司 / 业务 | `company_id: demo-alpha`，`business_id: demo-vision-module` | 一家公司可有多个业务，各自独立 exposure |
| 证券代码 | `ticker: DEMO-A` | 只作展示与去重，不参与节点命名 |

节点 ID 形态 `root.segment.node`：`root` 在 `ontology.yaml` 声明，`root.segment.node` 全小写、下划线分隔；禁止出现价格、日期、评级、厂商版本或「v2/新一代」这类会过期的词。

## 4. 见林：总览与环节

`segments` 是阅读入口，不是公司名单。每个环节在 `concept.md` 里写四项：功能（这一段解决什么）、价值（价值量与议价来源）、横向取舍（与其他路线的交换条件）、可测指标（毛利率、良率、单价、交付周期等）。

环节数量控制在 4–7 个；超过说明你把子环节当环节了。

## 5. 见木：子图到可竞争粒度

节点粒度判据：**能不能被两家公司以不同方式竞争**。能，就够细；不能，就并入上层。

粒度不能从任何一份现成分层直接抄。二手行业整理、行业报告目录和已有公司名单的分层都不是产业树：它们的分段通常停在上游/中游/下游或三五个大环节，按那种分层建节点，之后无论怎么找公司都会发现无处可挂。正确顺序是先展开产业自己的交付物边界，再去找公司：

1. 展开材料家族：同一功能下的并行路线各自成节点（如玻纤砂与布、普通布与低介电布与石英布、球形填料与熔融填料、环氧与 PPE 与碳氢与 PTFE）。
2. 展开代际与路线：代际不进 id，用 facet 表达；把“某代之后的路线分叉”当并行节点，不写成线性升级。
3. 展开工艺与设备：按工序拆，不要把钻孔、曝光、电镀、蚀刻、检测塑成一个“装备”节点。
4. 展开交付物：同一类终端产品下按板型与用途拆（多层、HDI、高多层背板、厚铜与电源板、软板、软硬结合、封装基板、消费电子板、定制小批量），并注明某个维度是交付物、用途还是订单模式。
5. 展开需求侧：终端应用单独成段，明确它是需求侧 sink，不能把板厂应用条目当供给业务写进去。

每个节点写 `summary`（定义）与 `bottleneck`（卡点）。`summary` 要写清“它是什么、不是什么”，把容易混的相邻节点当场分开；卡点要能被证伪：写「识别精度受限于标定与算力」，不写「技术壁垒高」。节点定义在拿到标准、工艺手册或发行人披露前是结构假说，应在文本里标明。

自查：若行业从业者能立刻举出三个你图上没有的细分，说明节点树层级不够，先补树而不是补公司。

## 6. 正交拆解与 facet

不要用一条「第一代/第二代/第三代」伪代际线解释一切。用正交的 facet 家族，让竞争路线共存：

```yaml
facets:
  - {id: 'form:box', label: 硬件}
  - {id: 'form:saas', label: SaaS}
  - {id: 'arch:edge', label: 边缘部署}
```

规则：

- facet 家族之间正交（形态 × 部署 × 技术路线），同一家族内互斥。
- 节点、边、exposure 都可挂 facet；同一对象可挂多个，但必须来自不同家族。
- facet 只做多维比较，不做排序；不要用 facet 暗示优劣。

## 7. 拓扑语义与受控关系词表

| 关系 | 语义 | 常见误用 |
| --- | --- | --- |
| `feeds` | A 的产出是 B 的输入 | 把「同属一个主题」写成 feeds |
| `uses` | A 在实现中消费 B | 与 feeds 方向写反 |
| `processed_into` | A 经加工成为 B | 忽略中间环节 |
| `adjacent_to` | 结构相邻但无直接供应 | 当成收入传导 |
| `competes_with` | 同一需求下的替代竞争 | 把上下游写成竞争 |
| `substitute_for` | 技术路线替代 | 把兼容写成替代 |

每条边标 `confidence`（high/medium/low）。桥接节点（指向另一个本体）用 `adjacent_to`，不挂公司映射。

节点和边可选 `evidence` 字段，写本体内相对来源路径，校验与公司卡同级（必须存在、不得绝对路径或越界）。没有证据时 `coverage` 的 `missingEvidence` 会显式报缺证节点/边数量；有路径也不代表来源已支持该 claim。

节点可选 `stage`：`R&D`、`0_to_1`、`1_to_10`、`mature`、`declining`，表示技术生命周期阶段；未填写即未知，不推定成熟。节点也可选 `global_benchmark`（非空字符串），记录海外领跑者或标准制定者名称，允许非上市公司；它是研究锚点，仍需来源支持。

`substitute_for` 边可填写非空字符串 `tipping_point`，描述有依据的可观测替代触发条件；它不是对替代时间或结果的预测。缺失或 `null` 表示未知，校验和构建仍可通过，coverage、CLI 和 HTML 会按边序号及两端节点提示缺口；空白或其他类型会报错。其他关系无需此字段。

查询和冲击推演按供给方向遍历：`feeds`、`processed_into` 沿原箭头，`uses` 反向；上游查询反转上述方向。竞争、替代和相邻关系不参与遍历。冲击的关联公司包括起点及可达节点的 exposure，不代表受损；结构可达不证明价格或利润传导。

## 8. 业务级 Exposure

每条 exposure 回答「这家公司的哪块业务，对应哪个节点，凭什么」。

| 字段 | 取值 | 判定要点 |
| --- | --- | --- |
| `business_id` | 公司内唯一 | 按产品或服务，不按事业部口号 |
| `node` | 已声明节点 | 一个业务只挂最贴近的一个节点 |
| `role` | `direct` / `adjacent` | 见下 |
| `facets` | 已声明 facet | 与节点 facet 一致或为其子集 |
| `commercial` | null / 研发 / 验证 / 试产 / 在售 | 未知就 null，不猜 |
| `revenue_disclosed` | 披露口径或「未知」 | 未单独披露就写「未知」 |
| `evidence` | 本体内相对路径 | 必须存在；不接受越界与绝对路径 |
| `as_of` | ISO 日期 | 证据对应的时点，不是录入日期 |
| `verification_status` | unverified / verified / disputed / outdated | 单一非权威来源只能 unverified |
| `global_alignment` | 可选 `global_supply_chain` / `domestic_substitution` | 分别表示切入海外龙头供应链或对标国产替代；未填写即未知，不自动推断 |
| `revenue_exposure_pct` | 0–100 数值或 `[下限, 上限]` | 可选；未知就不写，不填 0 |
| `profit_contribution_pct` | 同 `revenue_exposure_pct` | 可选；估算要能指回证据 |
| `supply_tier` | tier_1 / tier_2 / sub_contractor | 可选；没有供应层级证据就不写 |
| `customer_anchors` | 客户名列表 | 可选；只写有证据的绑定，不把“潜在客户”写进来 |

量化字段是**可选**的规模刻画，不是入图前置条件。缺失或写 `null` 都表示未知，必须在 `coverage` 的 `unquantifiedExposures` 里显示为缺口，不得用行业均值或其他公司的占比填充。`0` 只在确实确认占比为零时使用，因为它会被当成已量化数据。区间用于表达未披露情况下的估算范围，写入时必须与 `evidence` 指向的材料一致；`verification_status` 不是 `verified` 时，界面按估算显示。

节点可选经济属性：`bom_share_pct`（终端 BOM 成本占比）、`market_size`（`value` 正数、`unit`、`as_of` 在 1900–2100 的年度）、`cr3_cr5`（集中度，具体是 CR3 还是 CR5 需在本体里写明）、`capex_intensity`（high/medium/low，资本开支强度）。边的可选属性：`pricing_power`（cost_pass_through 可顺价 / absorbed 自我消化 / squeezed 双向承压）与 `cost_sensitivity`（上游占成本比重）。

这些字段都**没有单项证据链接**，只能作为结构参考：本体级的节点/边经济属性不带来源，不能当作已核实的市场数据，也不能证明利润传导。要支撑投资结论，仍需另外的价格、订单、毛利率与份额证据。

`direct` 判据：公司公告、财报、招股书或产品页能指到该业务产出该节点产品，且收入或产能可归属。
`adjacent` 判据：同一技术、同一客户或同一产线延伸，但没有独立收入归属证据。

**反重复计数**：同一家公司的同一业务不得在多个节点重复计入；一条 exposure 只对应一个节点。若要表达「产品跨两个环节」，拆成两条业务记录并各自给证据，不要复制同一条 exposure。总量口径（集团收入）不得上卷成节点规模。

**别让已入库的公司在图上消失**。图谱只渲染 `chain_nodes` / `chain_adjacent` / `chain_exposures`，不读 `industry`、`tags` 和正文。一张卡把本行业写进行业字段、却没有声明节点，它就既不在图上、也不在覆盖缺口里。给本体配置 `candidate_subjects` 后，构建会列出这些卡。处理规则：

- 只匹配 `industry`。`tags` 和正文提到一个行业的次数远多于该公司真做这个业务，用它们匹配会把无关公司挂进来。
- 命中不等于映射。先读卡片，确认它描述的是哪个节点的产品或服务，再写 `chain_adjacent`；证据不到直接收入归属就不要写 `chain_nodes`。
- 没有 `candidate_subjects` 的本体不参与，所以这条检查不会改动其他图谱。

## 9. 离线可视化

产物契约、安全与可访问性要求见 [visualization.md](visualization.md)。方法侧要求：图上必须能看出哪些节点没有公司映射（缺口可见），而不是把空节点画得和满节点一样。

## 10. 市场边界与增量入库

- 图谱是静态结构快照，不含行情、估值、资金、涨跌。缺数据就显示缺失，不暗示实时报价或已确认的板块启动。
- 增量更新：先 `validate`，再加节点/公司；保留既有 canonical ID 与路径，不重命名已发布节点；新增环节只扩 `segments` 与 `facets`，不重建本体。
- 每次扩展后重跑 `validate` 与 `coverage`；新增缺口要显式记录，不因「看起来完整」而降级。

## 新增行业的最小步骤

只改配置和内容，不改 Python。`examples/demo-*` 是虚构数据；`examples/pcb-industry` 是真实主题的未核验草图，且刻意不复用知识库里的旧 PCB 本体。

1. 复制一个示例，保留原示例：

   ```sh
   cp -R examples/demo-energy "$TMPDIR/my-industry"
   rm -rf "$TMPDIR/my-industry/dist"
   ```

2. 编辑 `"$TMPDIR/my-industry/ontology.yaml"`：设置独立 `id`、`root`、`title`、`subtitle`；声明 `segments`、正交 `facets`、`nodes`。节点 ID 以 `root.` 开头，`segment` 与 `facets` 必须引用已声明 ID，节点不得重复。
3. 在 `paths` 中只写本体目录内相对路径（不得绝对路径或 `..`）。填写 `concept.md` 与 `edges.json`，边两端引用已有节点，关系取自受控词表。按需改公司卡：每条 exposure 指向已有节点与 facet，区分 `direct`/`adjacent`，填写日期、验证状态与存在的相对证据；删除不适用的示例卡与证据。
4. 校验并构建：

   ```sh
   uv run --with pyyaml python -m ontology.cli validate "$TMPDIR/my-industry"
   uv run --with pyyaml python -m ontology.cli build "$TMPDIR/my-industry"
   ```

   构建先校验，失败不写产物；默认输出到 `paths.output/index.html`，也可用 `--out` 指定本体目录内的单文件。不同本体使用不同输出路径。

参考 `examples/demo-ontology` 与 `examples/demo-energy` 的完整配置、公司卡与证据；`examples/pcb-industry` 则是无来源、无公司卡的真实主题草图。

使用 `query <ontology_dir> --theses [--json]` 查看假说；`critical_path` 仅为用户声明的节点顺序，校验只确认节点存在，未验证边连通或因果关系。
