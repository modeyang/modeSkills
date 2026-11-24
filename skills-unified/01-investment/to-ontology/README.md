# to-ontology — 产业链本体图谱与只读语义底座

把行业研究做成可校验的产业链本体（环节、节点、关系、公司业务 Exposure），离线生成单文件 HTML 探索图谱，并通过零网络、零外部数据库、零写盘的只读 CLI 契约支撑同节点纯度对比、跨本体标的反查、标准监控清单导出与脱敏持仓穿透。

## 60 秒体验

```sh
cd skills-unified/01-investment/to-ontology
uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
uv run --with pyyaml python -m ontology.cli query examples/demo-ontology --node demo.sense.vision --pure-plays
```

浏览器打开 `examples/demo-ontology/dist/index.html`（可直接 `file://` 打开，无网络依赖）。点击任意节点可在详情面板查看按 `Purity Tier` 分层的竞品横向对比矩阵。完整 15 分钟路径见 [QUICKSTART.md](QUICKSTART.md)。

## 命令一览

入口：`python -m ontology.cli`（另有 `scripts/ontology.py` 等价 shim）。仅依赖 PyYAML，全程无网络调用、不直连私有数据库、不向磁盘写入私人持仓。

### 单本体工作流

| 命令 | 作用 |
| --- | --- |
| `init <dir> --name <slug> --title <title>` | 从模板生成最小可运行本体（非空目录需 `--force`） |
| `validate <dir> [--config <yaml>]` | 校验配置、节点（含 `node_kind`）、关系、公司卡（含 `market`/`listings`/`PRIVATE`）与证据路径；非零退出即失败 |
| `coverage <dir> [--config <yaml>] [--json]` | 输出 `unmappedNodes`（仅 `supply`，排除 `sink`/`bridge`）、`externalUnmappedNodes`（未映射 `external`）、`unresolved`、`staleAssignments`、`missingAssignments`、`invalidEvidence`、`unmigratedCards`、`unquantifiedExposures`、`missingTippingPoints`、`missingEvidence`、`errors` |
| `build <dir> [--config <yaml>] [--out <file>] [--adapter generic\|investrag]` | 先校验再输出单个自包含离线 HTML（内置节点 `Purity Tier` 竞品对比矩阵与“仅看直接业务 / 含相邻”切换）；`--out` 必须位于本体目录内；失败不写半成品 |
| `query <dir> [--node <id>] [--upstream\|--downstream] [--depth N] [--stage <stage>] [--theses] [--pure-plays [--include-adjacent]] [--json]` | 有向供给遍历、生命周期阶段/假说查询；`--pure-plays` 按三层硬隔离 `Purity Tier` 输出终端分层对比表（加 `--json` 输出结构化 JSON） |
| `export <dir> --format networkx\|graphml\|jsonl` | 导出含完整属性的多重有向图，自动拦截宿主机绝对路径 |
| `simulate-shock <dir> --node <id> --depth N [--json]` | 沿有向供给边做结构可达性推演并列示关联公司 exposure（不代表受损或利润传导） |

### 跨本体只读消费契约

以下三个子命令共享统一多本体加载参数（可混用并按规范化路径去重）：
- `--ontology <dir>`（可重复，加载独立 `generic` 本体）
- `--investrag-root <dir>` 配合 `--registry <dir_or_yaml>`（可重复，支持单个 YAML 或目录扫描 `*/ontology.yaml` / `*.yaml`）
- `--manifest <yaml>`（读取 `Ontology Manifest`，混合声明 `generic` 与 `investrag` 目标，路径相对 manifest 目录且防越界）
- 默认 fail-fast（任一本体失败即返回非零）；传 `--skip-invalid` 跳过坏本体并在输出 `skipped_ontologies` 中透明列出原因

| 命令 | 作用 |
| --- | --- |
| `lookup <targets> (--ticker <code> \| --query <name_or_id>) [--market <mkt>] [--depth N] [--json]` | 跨本体反查标的：确定性代码归一（支持 A 股 6 位裸码/`.SH`/`.SZ`/`.BJ`/`SH`/`SZ`/`BJ` 与港股补零 `.HK` 等），多市场冲突显式返回 `ambiguous` + `candidates`；`--query` 支持公司名、`company_id` 与 `PRIVATE` 非上市实体；`--depth >= 1` 展开上下游邻接节点 |
| `watchlist <targets> [--node ...] [--segment ...] [--facet ...] [--thesis ...] [--market ...] [--role direct\|adjacent\|all] [--include-external] [--json]` | 导出 `schema_version: 1` 的标准只读 `Watchlist Contract` JSON；自动排除 `sink`/`bridge` 节点，`external` 节点独立置于 `external_items`（加 `--include-external` 并入主清单与反向索引），附带 `by_node`、`by_thesis` 与非投资建议声明 |
| `xray <targets> --input <json_path \| -> [--include-adjacent] [--json]` | 无状态脱敏持仓穿透与替代风险雷达：兼容脱敏权重 JSON 与 `portfolio-sync` 管道输出，在内存中执行严格白名单投影并静默丢弃账户/名称/股数/成本/价格/绝对金额，不写盘、不回显隐私字段 |

### 常用示例

```sh
# 1. 同节点三层 Purity Tier 竞品对比（默认仅 direct；--include-adjacent 含相邻）
uv run --with pyyaml python -m ontology.cli query examples/demo-ontology --node demo.sense.vision --pure-plays --include-adjacent

# 2. 跨多个独立本体按代码反查并展开 1 跳上下游
uv run --with pyyaml python -m ontology.cli lookup   --ontology examples/demo-ontology   --ontology examples/demo-energy   --ticker DEMO-A --depth 1 --json

# 3. 导出标准 Watchlist Contract JSON（按环节/正交维度/角色筛选）
uv run --with pyyaml python -m ontology.cli watchlist   --ontology examples/demo-ontology   --segment sense --role direct --json

# 4. 通过管道向 xray 输入脱敏权重 JSON（或直接对接 portfolio-sync JSON 管道）
printf '{"positions":[{"ticker":"DEMO-A","weight":0.6},{"ticker":"DEMO-B","weight":0.4}]}
'   | uv run --with pyyaml python -m ontology.cli xray --ontology examples/demo-ontology --input - --json
```

## Schema 与只读契约要点

- **节点类型 `node_kind`**：节点可选声明 `supply`（默认）、`sink`（需求/预算端）、`external`（目标市场外主体）或 `bridge`（跨本体桥接）；`coverage` 与 `watchlist` 据此将供给缺口、市场外主体与需求端清晰分离。
- **证券标识 `Security Listing`**：公司卡保持既有 `ticker` 向后兼容，同时支持可选 `market`（`CN-A`/`HK`/`US`/`JP`/`TW`/`KR`/`EU`/`PRIVATE`/`OTHER`）与多地上市 `listings`（如 A+H，禁止重复 `(market, normalized_ticker)`）；`market: PRIVATE` 允许省略 `ticker` 以真实表达非上市核心主体。
- **三层硬隔离 `Purity Tier`**：CLI `--pure-plays` 与离线 HTML 节点详情共享同一套分桶逻辑——`tier_1_verified_quantified`（已核验量化）、`tier_2_unverified_estimated`（未核验估算）、`tier_3_unquantified_or_disputed`（未量化/争议/过期/遗留，**不参与纯度排序**）。
- **脱敏持仓穿透 `xray`**：输出互斥可加总的 `coverage`（`Portfolio Coverage`：`mapped_weight`/`unmapped_weight`/`ambiguous_weight`）以及 6 个显式标注 `non_additive: true` 的 `Max Blast Radius` 风险桶（`by_ontology`、`by_segment`、`by_node`、`by_global_alignment`、`by_customer_anchor`、`by_facet`）和 `substitution_risks` 替代风险雷达；`adjacent` 业务归入独立 `adjacent_reference`，不稀释主风险口径。

完整领域术语见 [GLOSSARY.md](GLOSSARY.md)，跨技能只读契约架构决策见 [ADR-0001](../../../docs/adr/0001-to-ontology-readonly-contracts.md)。

## 文档

| 文档 | 内容 |
| --- | --- |
| [GLOSSARY.md](GLOSSARY.md) | 领域统一术语表（`Node Kind`、`Security Listing`、`Purity Tier`、`Watchlist Contract`、`Portfolio X-Ray`、`Max Blast Radius` 等） |
| [ADR-0001](../../../docs/adr/0001-to-ontology-readonly-contracts.md) | 架构决策记录：只读静态底座边界与脱敏契约原则 |
| [QUICKSTART.md](QUICKSTART.md) | 15 分钟跑通演示、看懂产物、建第一版本体 |
| [references/method.md](references/method.md) | 十步方法语义：`node_kind`/`market`/`listings`、`Purity Tier`、反重复计数、新增行业最小步骤 |
| [references/visualization.md](references/visualization.md) | 产物契约、Purity Tier 竞品对比矩阵、Facet 强调筛选、安全、响应式与可访问性 |
| [references/adapters.md](references/adapters.md) | `generic` 布局与 INVESTRAG 映射、迁移与对账 |
| [references/acceptance.md](references/acceptance.md) | P0 只读契约验收清单、覆盖清单字段、失败模式、交付前检查命令 |
| [LIMITATIONS.md](LIMITATIONS.md) | 已知限制、不适用范围、失败模式与修法 |
| [ACCEPTANCE.md](ACCEPTANCE.md) | T1–T10（#4–#13）逐条通过证据 |
| [DATA-NOTICE.md](DATA-NOTICE.md) | 合成数据、第三方依赖、MIT 与免责声明 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |

方法主线（十步、每步完成判据、触发分支、红线与何时不用）见 [SKILL.md](SKILL.md)。

## 示例与模板

- `examples/demo-ontology`：3 节点 / 2 关系，含 direct、adjacent 与一个无公司映射节点（缺口示例）。
- `examples/demo-energy`：第二个行业，仅靠配置与内容扩展，不改代码。
- `examples/pcb-industry`：真实 PCB 主题的未核验结构草图，4 环节 / 20 节点 / 17 条低置信度关系，无来源、无公司映射；关系判断与已删除边见其 `concept.md`。
- `examples/high-speed-interconnect`：真实 AI 服务器高速电互连主题的未核验结构草图，5 环节 / 18 节点 / 18 条低置信度关系，按可竞争交付物展开、4 族正交 facet、1 条故意留空的替代临界条件，无来源、无公司映射；公司候选发现队列与跨本体边界见其 `concept.md`。
- `assets/templates/`：`init` 使用的本体配置、概念卡、公司卡、关系边与来源索引模板。

知识库里另有一套旧 PCB 本体（`02_knowledge/concepts/concept_PCB产业链本体.md` 与 `pcb-ontology-graph.html` 产物）。`examples/pcb-industry` **刻意不复用、不对齐**该旧模型，只作为独立 MVP 的草图，避免出现第三套并列的 PCB 模型。

## 边界

不做取数、不做实时行情、不直连私有持仓数据库、不写盘私人财务数据、不做事实生成、不构成投资建议。缺证据时的正确输出是「缺口」，不是补全。详见 [LIMITATIONS.md](LIMITATIONS.md)。

## INVESTRAG 与旧图谱

本仓库对外交付的是**通用 CLI 与只读语义底座**：`python -m ontology.cli` 读取独立本体目录（`generic`）或配合 `--investrag-root`/`--registry`、`--manifest` 读取同形状的 INVESTRAG 知识库配置，离线生成单文件图谱并输出标准只读 JSON 契约。

- 旧图谱（知识库内的 PCB、机器人等产业链本体图）的数据与历史构建入口由**外部 INVESTRAG 知识库**维护；本仓库不声明这些图谱的数量，也不声明其由本技能构建。
- 本仓库保留的 `skills-unified/01-investment/to-ontology/investrag/build_ontology_view.py` 是旧生成器的只读副本，必须用 `INVESTRAG_ROOT` 指向外部知识库才能运行；在干净 checkout 中它找不到源卡片会直接失败，不是本仓库的可跑入口。
- `adapter: investrag` 让本 CLI 读取同形状的知识库目录，用 `tests/fixtures/investrag-kb` 验证，见 [references/adapters.md](references/adapters.md)。

```sh
# 只读副本（需外部知识库，非本仓库可独立运行的入口）
INVESTRAG_ROOT=/path/to/INVESTRAG python3 investrag/build_ontology_view.py --coverage
```

## 开发与测试

```sh
uv run --with pyyaml python -m unittest discover -s tests -v   # 单元与 CLI 测试
python3 scripts/acceptance.py                                  # 发布包自检（文档/产物/安全检查）
```

仓库根目录的控制平面检查：`python3 scripts/skill_harness.py registry validate`、`python3 scripts/skill_harness.py lock check`、`python3 scripts/skill_harness.py profile resolve project/modeskills`。CI 见 `.github/workflows/to-ontology-ci.yml`。
