# 快速开始：15 分钟跑通演示

前提：Python ≥ 3.10，能联网安装 PyYAML（`uv run --with pyyaml` 会自动装，无需手动建虚拟环境）。仓库已 clone。

所有命令都在本技能目录执行：

```sh
cd skills-unified/01-investment/to-ontology
```

## 1. 构建第一个图谱（约 2 分钟）

```sh
uv run --with pyyaml python -m ontology.cli validate examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
```

期望输出：`Valid ontology`，然后 `Built .../dist/index.html`。用浏览器打开该文件（直接双击，或 `open examples/demo-ontology/dist/index.html`）。页面应显示 3 个节点、2 条关系、3 条泳道。

## 2. 看懂产物（约 3 分钟）

在打开的地图上依次确认：

1. 顶部有「静态结构图；市场数据缺失」与非投资建议声明。
2. 搜索框输入 `vision`，只剩视觉感知节点；清空后恢复。
3. 点「感知」筛选，只剩该环节节点，点「全部」复位。
4. 点节点：详情面板出现节点 ID、定义、关系（指向/发出 + 语义 + 置信度）、卡点、facet、公司与证据链接；地址栏出现 `#node=...`，刷新后仍选中该节点。
5. 直接业务与相邻业务显示不同徽标，公司业务另带中文核验状态徽标；没有公司映射的节点显示覆盖缺口。
6. 低置信度关系是橙色虚线，图例与关系行都写明「低置信度」；关系筛选按钮显示中文语义；置信度与校验通过都不代表已核验。

## 3. 看覆盖缺口（约 2 分钟）

```sh
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
```

清单字段含义见 [references/acceptance.md](references/acceptance.md)。`missingEvidence` 给出缺证节点与边的数量（示例为 3 节点 / 2 边）；示例是合成数据，缺口是**预期**结果，不是缺陷。

## 4. 建自己的第一版本体（约 8 分钟）

```sh
uv run --with pyyaml python -m ontology.cli init "$TMPDIR/my-industry" --name my-industry --title "我的行业图谱"
uv run --with pyyaml python -m ontology.cli validate "$TMPDIR/my-industry"
uv run --with pyyaml python -m ontology.cli build "$TMPDIR/my-industry"
```

`init` 生成配置、概念卡、公司卡、关系边、来源与证据样例。然后把它们替换成你的内容：

1. `ontology.yaml`：改 `id`、`root`、`title`、`subtitle`；声明 `segments`（环节）、`facets`（正交家族）、`nodes`。
2. `edges.json`：关系取自受控词表（见 [references/method.md](references/method.md)）。
3. `companies/*.md`：每条 exposure 写 `role`、`as_of`、`verification_status` 与存在的相对证据。
4. 重跑 `validate` 与 `build`；报错会点名具体本体、卡片、节点或证据路径。

目标非空时 `init` 默认拒绝；`--force` 只补缺失模板，不覆盖已有文件。生成的公司、来源、证据都是合成占位内容，必须替换为可追溯来源，否则保持 `unverified`。

## 常见问题

| 现象 | 处理 |
| --- | --- |
| `ModuleNotFoundError: yaml` | 用 `uv run --with pyyaml python -m ...`，或 `pip install pyyaml` |
| `ontology.yaml: ...` 报错 | 先修配置；`build` 不写半成品 |
| 节点被丢或报未知节点 | 节点 ID 必须以 `root.` 开头，且在本体内唯一 |
| 证据报错 | 证据只能是本体目录内相对路径，文件必须存在 |
| 图谱里没有我的公司 | 检查 `paths.companies`，再看 `coverage` 的 `unmappedNodes` |
| 页面空白 | 直接从 `file://` 打开；产物不依赖网络 |

进阶：新增第二个行业只需复制配置与内容，不改生成器，步骤见 [references/method.md](references/method.md)；接入自家知识库布局见 [references/adapters.md](references/adapters.md)；已知限制见 [LIMITATIONS.md](LIMITATIONS.md)。
