# to-ontology — 产业链本体图谱

把行业研究从叙事推进到可校验结构：可追溯来源 → 环节/节点/关系 → 公司业务 Exposure → 校验通过的离线单文件图谱。

- 图谱只表达结构关系，**不含行情**，不证明利润传导，不构成投资建议。
- `examples/demo-*` 为**虚构合成**数据；`examples/pcb-industry` 与 `examples/high-speed-interconnect` 是两个真实产业主题的未核验结构草图（无来源、无公司映射）；许可为 MIT。

## 快速开始

```sh
cd skills-unified/01-investment/to-ontology

uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
```

浏览器打开 `examples/demo-ontology/dist/index.html`（可直接 `file://` 打开，无网络依赖）。完整 15 分钟路径见 [QUICKSTART.md](QUICKSTART.md)。

## 命令

| 命令 | 作用 |
| --- | --- |
| `init <dir> --name <slug> --title <title>` | 从模板生成最小可运行本体（非空目录需 `--force`） |
| `validate <dir>` | 校验配置、节点、关系、exposure 与证据路径；非零退出即失败 |
| `coverage <dir> [--json]` | 输出未映射节点、未解析引用、陈旧/缺失归属、无效证据、未迁移卡、节点/边缺证数量与清单 |
| `build <dir> [--out <file>]` | 先校验再输出单个自包含 HTML；`--out` 必须位于本体目录内；失败不写半成品 |

入口：`python -m ontology.cli`（另有 `scripts/ontology.py` 等价 shim）。仅依赖 PyYAML，无网络调用。

## 文档

| 文档 | 内容 |
| --- | --- |
| [QUICKSTART.md](QUICKSTART.md) | 15 分钟跑通演示、看懂产物、建第一版本体 |
| [references/method.md](references/method.md) | 十步方法语义：节点/关系/facet/Exposure、反重复计数、新增行业最小步骤 |
| [references/visualization.md](references/visualization.md) | 产物契约、交互、安全、响应式与可访问性 |
| [references/adapters.md](references/adapters.md) | `generic` 布局与 INVESTRAG 映射、迁移与对账 |
| [references/acceptance.md](references/acceptance.md) | 覆盖清单字段、失败模式、交付前检查命令 |
| [LIMITATIONS.md](LIMITATIONS.md) | 已知限制、不适用范围、失败模式与修法 |
| [ACCEPTANCE.md](ACCEPTANCE.md) | T1–T10（#4–#13）逐条通过证据 |
| [DATA-NOTICE.md](DATA-NOTICE.md) | 合成数据、第三方依赖、MIT 与免责声明 |
| [CHANGELOG.md](CHANGELOG.md) | 版本变更记录 |

方法主线（十步、每步完成判据、四类触发分支、何时不用）见 [SKILL.md](SKILL.md)。

## 示例与模板

- `examples/demo-ontology`：3 节点 / 2 关系，含 direct、adjacent 与一个无公司映射节点（缺口示例）。
- `examples/demo-energy`：第二个行业，仅靠配置与内容扩展，不改代码。
- `examples/pcb-industry`：真实 PCB 主题的未核验结构草图，4 环节 / 20 节点 / 17 条低置信度关系，无来源、无公司映射；关系判断与已删除边见其 `concept.md`。
- `examples/high-speed-interconnect`：真实 AI 服务器高速电互连主题的未核验结构草图，5 环节 / 18 节点 / 18 条低置信度关系，按可竞争交付物展开、4 族正交 facet、1 条故意留空的替代临界条件，无来源、无公司映射；公司候选发现队列与跨本体边界见其 `concept.md`。
- `assets/templates/`：`init` 使用的本体配置、概念卡、公司卡、关系边与来源索引模板。

知识库里另有一套旧 PCB 本体（`02_knowledge/concepts/concept_PCB产业链本体.md` 与 `pcb-ontology-graph.html` 产物）。`examples/pcb-industry` **刻意不复用、不对齐**该旧模型，只作为独立 MVP 的草图，避免出现第三套并列的 PCB 模型。

## 边界

不做取数、不做事实生成、不含行情与交易建议。缺证据时的正确输出是「缺口」，不是补全。详见 [LIMITATIONS.md](LIMITATIONS.md)。

## INVESTRAG 与旧图谱

本仓库对外交付的是**通用 MVP**：`python -m ontology.cli` 读取本体目录内的 `ontology.yaml`、`edges.json` 与公司卡，离线生成本目录内单文件图谱。旧图谱不在此列。

- 旧图谱（知识库内的 PCB、机器人等产业链本体图）的数据、生成入口与产物都由**外部 INVESTRAG 知识库**维护；本仓库不声明这些图谱的数量，也不声明其由本技能构建。
- 本仓库保留的 `skills-unified/01-investment/to-ontology/investrag/build_ontology_view.py` 是旧生成器的只读副本，必须用 `INVESTRAG_ROOT` 指向外部知识库才能运行；在干净 checkout 中它找不到源卡片会直接失败，不是本仓库的可跑入口。
- 重建旧图谱请用知识库自己的入口与产物路径（以该仓库为准），本仓库不做替代或跳转。
- `adapter: investrag` 只让本 CLI 读取同形状的知识库目录，用 `tests/fixtures/investrag-kb` 验证，见 [references/adapters.md](references/adapters.md)。

```sh
# 只读副本（需外部知识库，非本仓库可独立运行的入口）
INVESTRAG_ROOT=/path/to/INVESTRAG python3 investrag/build_ontology_view.py --coverage
```

## 开发与测试

```sh
uv run --with pyyaml python -m unittest discover -s tests -v   # 单元与 CLI 测试
python3 scripts/acceptance.py                                  # 发布包自检（文档/产物/安全检查）
```

仓库根目录的控制平面检查：`python3 scripts/skill_harness.py registry validate`、`python3 scripts/skill_harness.py lock check`。CI 见 `.github/workflows/to-ontology-ci.yml`。
