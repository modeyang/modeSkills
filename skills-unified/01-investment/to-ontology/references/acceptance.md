# 验收参考：覆盖清单、失败模式与检查命令

本文件是「本体算不算做完」的定义，配合 [ACCEPTANCE.md](../ACCEPTANCE.md) 的逐 ticket 证据使用。

## 独立 generic MVP 与 PCB 示例

在技能目录执行；用临时目录保存图谱，不需要旧图谱、旧生成器或知识库：

```sh
cp -R examples/pcb-industry "${TMPDIR:-/tmp}/pcb-industry"
uv run --with pyyaml python -m ontology.cli validate "${TMPDIR:-/tmp}/pcb-industry"
uv run --with pyyaml python -m ontology.cli coverage "${TMPDIR:-/tmp}/pcb-industry" --json
uv run --with pyyaml python -m ontology.cli build "${TMPDIR:-/tmp}/pcb-industry"
```

目标目录应事先不存在；如已存在，选用新的空路径。`examples/pcb-industry` 是真实 PCB 主题的未核验结构草图：没有来源、没有公司映射，17 条关系全部为 `low`。预期所有 20 个节点都在 `unmappedNodes`，`missingEvidence` 报告 20 个节点、17 条边缺证，`unresolved`、`invalidEvidence`、`errors` 为空；这不代表对应产业中不存在公司或关系，只表示尚未研究。

同一条命令可直接换成第二个真实主题：

```sh
cp -R examples/high-speed-interconnect "${TMPDIR:-/tmp}/high-speed-interconnect"
uv run --with pyyaml python -m ontology.cli validate "${TMPDIR:-/tmp}/high-speed-interconnect"
uv run --with pyyaml python -m ontology.cli coverage "${TMPDIR:-/tmp}/high-speed-interconnect" --json
uv run --with pyyaml python -m ontology.cli build "${TMPDIR:-/tmp}/high-speed-interconnect"
```

`examples/high-speed-interconnect` 同样是来源缺失的结构草图，但按**可竞争交付物**而非工序展开：5 环节 / 18 节点 / 18 条低置信度关系。预期全部 18 个节点在 `unmappedNodes`，`missingEvidence` 报 18 个节点、18 条边缺证，`missingTippingPoints` 只剩索引 11 那条替代边，`unresolved`、`invalidEvidence`、`errors` 为空。

构建新行业时：先收敛研究问题；独立收集并审计来源，在 `sources/` 和 `extracted/` 记录出处、日期与具体抽取；再按来源建立节点、关系和业务级 exposure，未知项留空或列入缺口。使用 `init` 可生成合成模板，必须替换或移除占位内容，不能将其当作真实证据。最后运行上述三个命令并检查离线 HTML。

节点与边可选 `evidence`，写本体内相对来源文件；校验与公司卡同级（必须存在、相对、不越界）。没填证据会被 `coverage.missingEvidence` 显式计数，不能当作通过；有路径也不等于已核验。

人工验收逐项记录节点定义、卡点、关系和公司业务的状态与证据：**已核验**须有可追溯来源并核对其足以支持该具体 claim；**未核验**指已有来源但尚未完成核对；**来源缺失**指尚无可追溯来源。记录来源位置、日期、核验结果及后续行动；不能以存在文件或 `verification_status` 字段代替核验。来源缺失的公司不要创建占位 exposure；有待核验材料时仍应标 `unverified`。节点和边的 `evidence` 只证明路径存在，来源是否支持具体 claim 仍须人工清单披露。

验收时同时确认：`validate` 和 `build` 成功，`coverage` 无校验错误；HTML 离线打开、节点及缺口可见；逐项状态和缺口与来源一致；低置信度边在图上显示为虚线，关系详情用箭头方向加语义说明，公司业务显示「未核验」等中文状态徽标。低置信度、中置信度与校验通过都不等于已核验；构建成功、覆盖率或颜色都不是事实核验。

## 结构查询与交换格式

在技能目录运行，标准输出可重定向到文件：

```sh
python3 -m ontology.cli query examples/pcb-industry --node pcb.materials.copper_foil --downstream --depth 2 --json
python3 -m ontology.cli query examples/pcb-industry --node pcb.materials.copper_foil --upstream --json
python3 -m ontology.cli query examples/pcb-industry --stage mature --json
python3 -m ontology.cli query examples/pcb-industry --theses --json
python3 -m ontology.cli query examples/pcb-industry --node pcb.materials.copper_foil --pure-plays --json
python3 -m ontology.cli simulate-shock examples/pcb-industry --node pcb.materials.copper_foil --depth 2 --json
python3 -m ontology.cli export examples/pcb-industry --format networkx > graph.json
python3 -m ontology.cli export examples/pcb-industry --format graphml > graph.graphml
python3 -m ontology.cli export examples/pcb-industry --format jsonl > triples.jsonl
```

所有查询均输出 JSON；`--json` 明确机器可读模式。供给方向只使用 `feeds`、`processed_into` 的原方向及 `uses` 的反方向；上游查询反转上述方向。竞争、替代、相邻关系不参与遍历。`nodes` 不含 `origin`，`distance` 是最短边数；`relations` 包含全部最短路径上的关系（包括平行边），保留原始 `from`/`to`，另用 `traversal_from`、`traversal_to` 和 `traversal_direction` 标记实际行进方向。环不重复展开，回边及非最短路径不输出。结合 `--stage` 时，保留匹配节点及其全部最短路径的中间节点和关系；起点由 `origin` 表示，因此关系不会悬空。无方向时阶段只筛选节点。冲击公司包含起点及可达节点的业务 exposure；PCB 草图没有公司，结果为空。结构可达不证明价格或利润传导、公司受损，也不构成投资建议。

`--pure-plays` 消费已录入的 `revenue_exposure_pct`、`profit_contribution_pct`、`supply_tier` 与 `verification_status`，按三层硬隔离 `Purity Tier`（`tier_1_verified_quantified` / `tier_2_unverified_estimated` / `tier_3_unquantified_or_disputed`）分桶输出：默认仅含 `direct` 并输出终端对比表，加 `--include-adjacent` 展开相邻业务，加 `--json` 输出带 `tiers` 与 `ranking_policy` 的结构化 JSON；Tier 1 与 Tier 2 按区间中值降序（保留原始区间），Tier 3 不参与纯度排序并固定按 `company_id`/`business_id` 升序。

三种格式均保存节点、原始关系、公司与业务 exposure，包括相对 evidence 路径；不包含证据文件内容，恢复引用需保留原本体目录中的证据文件。导出会启发式检查记录中的本机绝对路径，并拒绝检测到的路径。多重边不合并。格式和恢复：

- `networkx` 是 NetworkX **3.6** node-link JSON，边数组名为 `edges`；`nx.node_link_graph(json.load(f))` 默认恢复有向多重图，图属性 `companies` 为公司列表。每条边的 `ontology_edge` 保存完整原始边（含 `from`/`to`），其他边属性可直接使用。
- `graphml` 用 `nx.read_graphml(path, force_multigraph=True)` 恢复有向多重图；节点、边的 `data_json` 和图属性 `companies_json` 分别用 `json.loads` 恢复原始记录，`relation` 可直接用于图算法。GraphML 属性是字符串，需显式解析 JSON。
- `jsonl` 依次输出 `type` 为 `node`、`edge`、`company` 的记录：节点和公司原始记录在 `data`，边三元组及完整原始边在 `subject`、`predicate`、`object`、`attributes`。可据此重建图；JSONL 本身不是 NetworkX node-link 格式，边界声明写入标准错误。

导出和查询先执行完整校验；错误写标准错误并非零退出，不输出部分图。

## P0 只读语义契约验收清单（#155 / #156–#162）

除单本体 `validate`/`coverage`/`build` 外，P0 新增能力须逐项通过以下验收判据：

1. **Schema 与 `coverage`（`node_kind` / `Security Listing`）**：
   - `node_kind` 仅接受 `supply`/`sink`/`external`/`bridge`（缺省 `supply`），非法枚举校验报错；`coverage --json` 自动从 `unmappedNodes` 排除 `sink`/`bridge`，并将未映射 `external` 节点输出到 `externalUnmappedNodes`。
   - 公司卡可选 `market`（9 项受控枚举含 `PRIVATE`）与 `listings`（禁止 `PRIVATE`、禁止重复 `(market, normalized_ticker)`）；`market: PRIVATE` 允许省略 `ticker`，非 `PRIVATE` 缺 `ticker` 报错；存量卡片零破坏兼容。
2. **`--pure-plays` 与离线 HTML `Purity Tier` 竞品对比矩阵**：
   - `query <dir> --node <id> --pure-plays [--include-adjacent] [--json]` 严格按 Tier 1 / Tier 2 / Tier 3 硬隔离，绝不跨桶混排，Tier 3 固定按 `company_id`/`business_id` 升序并附未参与排序说明。
   - `build` 产出的单文件 HTML 内嵌 `GRAPH_DATA.nodePurityTiers`，点击节点展示与 CLI 100% 一致的 11 列三层对比矩阵及「仅看直接业务 / 含相邻」交互开关（静态断言见 `tests/test_purity_matrix_viewer.py`，有 Chromium 时运行 `tests/browser-purity-matrix.js`）。
3. **多本体加载与跨本体反查（`lookup`）**：
   - 同时支持 `--ontology`（可重复）、`--investrag-root` + `--registry`（单 YAML 或目录扫描）与 `--manifest`（混排 `generic`/`investrag`，相对路径且防越界）；默认 fail-fast 返回非零，传 `--skip-invalid` 时在 `skipped_ontologies` 透明记录失败本体与原因。
   - `lookup --ticker` 对 A 股/港股/美股代码确定性归一并命中主 `ticker` 与多地 `listings`；裸代码跨市场冲突时返回 `status: "ambiguous"` 与 `candidates` 绝不猜测；`--query` 可检索公司名、`company_id` 与 `PRIVATE` 实体；`--depth >= 1` 展开有向供给上下游；`legacy_only` 卡显式标 `legacy: true` 与 `verification_status: "unverified"`。
4. **标准监控清单契约（`watchlist`）**：
   - 输出 `schema_version: 1` 的 JSON，含 `notice`、`filters`、`ontologies`、`summary`、`items`、`external_items`、`by_node`、`by_thesis`、`skipped_ontologies`。
   - 支持 `--node`/`--segment`/`--facet`/`--thesis`/`--market`/`--role`/`--include-external` 组合筛选；自动排除 `sink`/`bridge`；默认将 `external` 节点隔离到 `external_items`；输出零宿主绝对路径、零行情与交易建议。
5. **无状态脱敏持仓穿透（`xray`）**：
   - 兼容脱敏权重 JSON（0–1 显式权重，总和 ≤ 1，`weight_basis: "explicit_weights"`）与 `portfolio-sync` 管道 JSON（`--input -`，仅按股票市值归一化并标 `equity_only_normalized`；无权重/市值则回退 `equal_weight_fallback` 并附警告）。
   - **隐私与零落盘红线**：内存中执行白名单投影，静默丢弃并严禁在 stdout、stderr 或任何文件中回显 `account_id`、`name`、`quantity`、`cost`、`price`、`value`、`market_value`、`total_market_value`；不连接任何外部数据库、不写入磁盘文件。
   - **统计口径防错**：`coverage`（`Portfolio Coverage`）互斥可加总（`additive: true`）；`by_ontology`、`by_segment`、`by_node`、`by_global_alignment`、`by_customer_anchor`、`by_facet`、`substitution_risks` 全部显式标 `non_additive: true` 与 `metric: "max_blast_radius"`，主桶仅计 `direct`，`adjacent` 归入 `adjacent_reference`；存在 `revenue_exposure_pct` 时附可选 `revenue_weighted_exposure`，缺失保持 `null`；`substitution_risks` 扫描命中节点作为 `to` 端的 `substitute_for` 边并透传 `confidence` 与 `tipping_point`。

## 覆盖清单（`coverage --json`）

```sh
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
```

| 字段 | 含义 | 出现时怎么办 |
| --- | --- | --- |
| `unmappedNodes` | 没有任何公司 exposure 指向且 `node_kind` 为 `supply`（含缺省）的节点；自动排除 `sink`、`bridge` | 补公司映射，或明确记为本轮供给缺口 |
| `externalUnmappedNodes` | 尚未映射公司的 `node_kind: external`（目标市场外）节点 | 按需记录海外锚点或保留为市场外缺口，不与本土供给缺口混报 |
| `unresolved` | 边或 exposure 引用了不存在的节点 | 改 ID 或补节点声明 |
| `staleAssignments` | legacy `chain_nodes`/`chain_adjacent` 里多出的节点 | 双写对账后删除或用 exposure 表达 |
| `missingAssignments` | exposure 有、legacy 字段没跟上的节点 | 补齐 legacy 字段或完成迁移 |
| `invalidEvidence` | 证据路径不存在、越界或为绝对路径 | 恢复文件或改路径，别删证据 |
| `unmigratedCards` | 只有 legacy 字段、没有 exposure 的公司卡 | 只读可用；迁移后从清单消失 |
| `unquantifiedExposures` | 直接业务未填写 `revenue_exposure_pct` | 补有证据的占比区间；仍未知就保留为缺口，不填 0 |
| `missingTippingPoints` | 未填写 `tipping_point` 的 `substitute_for` 边序号与两端节点 | 补有依据的可观测触发条件，或保留为缺口 |
| `missingEvidence` | `nodeCount` / `edgeCount` 与缺证节点、边清单 | 补 `evidence` 相对路径，或如实记为来源缺失；缺证不是通过 |
| `errors` | 配置、节点、边、exposure 校验错误 | 先修错误再构建 |

退出码：`0` 无错误，`1` 有校验错误（清单照常输出），`2` 使用或内部错误。`validate` 同语义；`build` 先校验，失败不写产物。

## 完成度分层与目标市场覆盖

一次交付必须声明所处层级；层级描述研究覆盖，不描述结构合法性，也不代替证据真实性核验。

| 层级 | 达成条件 | 不能声称什么 |
| --- | --- | --- |
| 结构草图 | 节点、关系、边界通过 `validate`；缺证与缺映射显式列出 | 不能声称目标市场已覆盖，或环节已有供给方 |
| 业务映射版 | 声明范围内重点节点完成候选发现与业务归属核验；纳入、待核、排除均有处置依据；范围外节点继续列出 | 不能声称整图完成，不能声称收入已归属 |
| 投资研究版 | 声明范围内重点业务具备经济重要性说明、兑现指标与证伪条件 | 不能声称投资吸引力成立，图谱内不存行情与买卖判断 |

三条判据：

- **声明范围**：写明市场（如 A 股、全球）、产业节点和时间锚。切片完成不升级整图，未覆盖节点保留并显式列出。
- **目标市场零映射是交付异常**：声明面向某市场却没有任何该市场映射时，视为研究执行失败，必须补证或降级为结构草图；不靠数量配额消除，也不能用海外主体充抵。
- **三类证据分开**：业务归属（是否交付该产品或服务）、经济重要性（对收入利润的影响）、投资吸引力（预期差与价格容错）分别记录。业务归属成立而收入未单列时，映射保留、占比记未知；不得以收入未知取消映射，也不得把业务成立写成利润受益。

候选处置台账至少记录：候选名称与代码、所属节点、处置（已纳入／待核／排除）、依据、缺口。指数成分、概念名单、行业报告点名只能作为候选来源；纳入需一手披露支持具体交付物，排除需正面证据（如全文无该应用表述）。

## 研究覆盖验收（人工，独立于机器 coverage）

每次新建或扩展板块，交付以下记录：

- 节点来自外部产业流程、产品文档、财报或监管原文；每个新增节点说明独立交付物、竞争边界、上下游和来源。知识库已有卡片数量、有无公司卡、是否已能入库，都不能裁剪行业结构。
- 对每个节点记录已检索的核心/相关公司及范围；尚未映射的节点说明已搜索无结果、证据不足、市场外主体或监管/需求节点，并写入发现队列。搜索范围不足时交付为部分完成，但已确认的节点仍保留。
- 对重点候选列出已有卡、缺卡、待核主体、已纳入、已排除及理由。核心公司不能仅因没有本地卡被排除或推迟建图；已有映射节点仍需检查是否漏掉核心公司。发现队列必须能直接转成补卡、补证和补映射任务。
- 每家新增公司提供 method.md 的六维研究结果；未通过宿主入库门禁的留在来源层，并保留具体失败原因，不能把单来源拆成 raw/extracted 后当成交叉验证。
- 负向检索只说明本次搜索未发现。例如财报没有命中“数字人”，不能据此断言公司不存在该产品；排除需业务、主体或最新处置的正面证据。
- 业务关系与证据状态分开；未知单项收入如实标注，不以 adjacent 代替 unverified；同一来源可支持多个有独立交付边界的功能，但不重复汇总收入。
- 构建后读取实际 HTML 内嵌数据，核对新增节点、公司、归属和统计；原文、抽取、来源索引、研究报告、主档及日志按宿主约定同步。

`node_kind`（`supply`/`sink`/`external`/`bridge`）与 `Security Listing`（`market`/`listings`/`PRIVATE`）现已由 Schema、`validate`、`coverage` 与 `watchlist` 原生机读校验；但库外候选发现队列、`core`/`related` 研究优先级与来源真实性核验仍由人工台账维护，机器 `coverage` 不能证明库外候选已完整发现。旧版 `investrag/build_ontology_view.py` 专用入口与通用 `ontology.cli` 的字段和退出码仍须分别核对，日常跨本体消费应统一使用 `ontology.cli`。

## 常见失败模式

| 失败模式 | 症状 | 根因 | 修法 |
| --- | --- | --- | --- |
| 陈旧快照 | 图谱里公司映射比知识库旧 | 读了旧的生成产物而非源卡片 | 从 `companies/`/`edges.json` 重新 `build`，不要手改 HTML |
| 缺公司来源配置 | 新公司没出现在图上 | `paths.companies` 指错或被静默跳过 | `validate` 先跑；路径必须存在且在本体目录内 |
| 未知节点前缀 | 节点被静默丢弃 | ID 不以配置 `root.` 开头 | 按 `root.segment.node` 改名，`validate` 会点名 |
| 双写冲突 | 同一公司 direct/adjacent 与 legacy 字段不一致 | 迁移期两边各改一半 | 以 exposure 为准补齐 legacy，或删 legacy 字段 |
| 越界证据 | 构建报错，点名公司卡与路径 | 证据链接指向本体目录外 | 把证据移进本体目录并用相对路径 |
| 看起来成功但缺映射 | `build` 成功却没有公司 | 把 `build` 当验收 | 以 `coverage` 的 `unmappedNodes` 为准 |
| 拿结构当结论 | 用 `feeds` 推导涨价传导 | 拓扑被当成因果 | 回到 [method.md](method.md) 第 7 节，逐条标 `confidence` 并补证据 |

## 交付前检查

```sh
cd skills-unified/01-investment/to-ontology

# 1. 单元与 CLI 测试（含 fixture 级 adapter、init、覆盖回归）
uv run --with pyyaml python -m unittest discover -s tests -v

# 2. 四套示例：校验 + 构建 + 覆盖
for demo in examples/demo-ontology examples/demo-energy examples/pcb-industry \
            examples/high-speed-interconnect; do
  uv run --with pyyaml python -m ontology.cli validate "$demo"
  uv run --with pyyaml python -m ontology.cli build "$demo"
  uv run --with pyyaml python -m ontology.cli coverage "$demo" --json
done

# 3. 产物安全检查（无外部资源、无绝对路径）
# 路径前缀写成字符集形式，免得本文件被自己的检查命中
grep -nE '<script[^>]+src=|<link[^>]+href=|https?://|/Us[e]rs/|/ho[m]e/|/tm[p]/' examples/*/dist/index.html

# 4. 发布包自检（文档齐全、产物干净、示例可构建）
python3 scripts/acceptance.py

# 5. 仓库控制平面（在仓库根目录）
python3 deploy_skills.py
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check
python3 scripts/skill_harness.py profile resolve project/modeskills
python3 -m unittest discover -s tests/skill_harness -p 'test_*.py' -v

# 6. 提交前空白与范围
git diff --check
```

以上命令全部通过，才算本轮本体工作完成；`coverage` 里的缺口可以存在，但必须被显式记录，不得用「图谱看起来完整」代替。

`query --theses` 无需 `--node`，输出已声明的假说；未声明时返回空列表。`critical_path` 仅是用户声明的节点顺序，未经边连通或因果验证。导出路径检查是启发式的：只覆盖已知宿主根目录、盘符和 UNC 形态，可判别的正常业务文本不拦截；但无法判别的路径字符串（包括未知根目录、拼接或编码后的路径）不能保证被识别，因此不构成全面泄漏防护，敏感信息仍需在写入本体前移除。
