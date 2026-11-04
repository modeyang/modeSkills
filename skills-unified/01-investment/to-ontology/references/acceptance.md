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
python3 -m ontology.cli query examples/pcb-industry --node pcb.materials.copper_foil --pure-plays --json
python3 -m ontology.cli simulate-shock examples/pcb-industry --node pcb.materials.copper_foil --depth 2 --json
python3 -m ontology.cli export examples/pcb-industry --format networkx > graph.json
python3 -m ontology.cli export examples/pcb-industry --format graphml > graph.graphml
python3 -m ontology.cli export examples/pcb-industry --format jsonl > triples.jsonl
```

所有查询均输出 JSON；`--json` 明确机器可读模式。遍历默认一层，不重复展开环；`nodes` 不含起点，`relations` 含深度范围内经过的全部边（包括回边）；`distance` 是最短边数。`--stage` 过滤返回的节点，不改变遍历路线或关系清单。冲击公司包含起点及可达节点的业务 exposure；PCB 草图没有公司，结果为空。查询按箭头遍历全部关系，结构可达不证明价格或利润传导、公司受损，也不构成投资建议。

`--pure-plays` 依据既有 role 将 direct 排在 adjacent 之前，同角色按公司和业务 ID 排序；现有 exposure 没有可比较的数值纯度，因此不计算纯度或收入占比。GraphML 的节点及边 `data_json` 保存完整原始属性（JSON 字符串），`relation` 可直接用于图算法；NetworkX node-link JSON 是有向多重图，`links` 保存边；JSONL 每行一条边三元组及其完整属性，空边集为空输出，边界声明写入标准错误。导出和查询先执行完整校验；错误写标准错误并非零退出，不输出部分图。

## 覆盖清单（`coverage --json`）

```sh
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
```

| 字段 | 含义 | 出现时怎么办 |
| --- | --- | --- |
| `unmappedNodes` | 没有任何公司 exposure 指向的节点 | 补公司映射，或明确记为本轮缺口 |
| `unresolved` | 边或 exposure 引用了不存在的节点 | 改 ID 或补节点声明 |
| `staleAssignments` | legacy `chain_nodes`/`chain_adjacent` 里多出的节点 | 双写对账后删除或用 exposure 表达 |
| `missingAssignments` | exposure 有、legacy 字段没跟上的节点 | 补齐 legacy 字段或完成迁移 |
| `invalidEvidence` | 证据路径不存在、越界或为绝对路径 | 恢复文件或改路径，别删证据 |
| `unmigratedCards` | 只有 legacy 字段、没有 exposure 的公司卡 | 只读可用；迁移后从清单消失 |
| `missingEvidence` | `nodeCount` / `edgeCount` 与缺证节点、边清单 | 补 `evidence` 相对路径，或如实记为来源缺失；缺证不是通过 |
| `errors` | 配置、节点、边、exposure 校验错误 | 先修错误再构建 |

退出码：`0` 无错误，`1` 有校验错误（清单照常输出），`2` 使用或内部错误。`validate` 同语义；`build` 先校验，失败不写产物。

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

# 2. 三套示例：校验 + 构建 + 覆盖
for demo in examples/demo-ontology examples/demo-energy examples/pcb-industry; do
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
python3 scripts/skill_harness.py registry validate
python3 scripts/skill_harness.py lock check

# 6. 提交前空白与范围
git diff --check
```

以上命令全部通过，才算本轮本体工作完成；`coverage` 里的缺口可以存在，但必须被显式记录，不得用「图谱看起来完整」代替。
