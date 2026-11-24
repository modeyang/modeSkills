# 可视化参考：离线图谱产物契约

`build` 产出一个自包含 HTML。本文件写清产物必须满足什么、为什么，以及验收时怎么查。方法部分见 [method.md](method.md)。

## 产物形态

- 一个文件，默认 `<paths.output>/index.html`，可用 `build --out <file>` 改路径；输出必须位于本体目录内，避免证据链接暴露宿主目录。
- `file://` 直接可打开：无外部 `<script src>`、`<link href>`、字体、CDN，全部内联。
- 图谱数据内嵌在 `<script type="application/json" id="GRAPH_DATA">` 中，渲染脚本读它，不额外请求。
- 同一份输入重复构建，图数据语义一致（可 diff payload）。

## 图面结构

| 元素 | 实现要求 |
| --- | --- |
| 环节 | 每个 `segment` 一条泳道（`rect.lane` + 标签） |
| 节点 | 每个节点一个 `<g tabindex="0" role="button" data-node>`，`aria-label` 为节点名 |
| 关系 | `<path class="edge">`，`<title>` 用箭头方向加中性语义（如 `A → B：前者的产出是后者的输入（中置信度）`），不写「上游/下游」 |
| 低置信度 | `class="edge confidence-low"`：橙色（`#a84300`）虚线，与高/中置信度的实线区分；页面固定附连线图例 |
| 公司徽标 | 直接业务与相邻业务不同徽标（`badge direct` / `badge adjacent`）；核验状态用中文徽标（未核验 / 已核验 / 有争议 / 已过期），不藏在行尾英文里 |
| 缺口 | 未映射节点或未解析引用出现在顶部覆盖警告（`role="alert"`） |
| 节点右侧公司列 | 每个节点右侧渲染其公司业务：`●` 直接业务、`○` 相邻业务，超过三条折叠为「+N 家」，无映射显示「无公司映射」；<title> 给出全量与角色 |
| 详情面板 | 节点 ID、定义、指向此节点/从此节点出发的关系（方向 + 语义 + 置信度及替代边的 `tipping_point`）、卡点、facet、经济属性（本体标注、无单项证据）、业务规模（估算标注核验状态）、生命周期阶段、全球锚点、挂载公司（含核验徽标、可选全球对齐属性）与证据链接 |
| 阶段筛选 | 可与搜索、环节和关系筛选组合；未填写归入「阶段未知」，默认全部可见 |
| 关系筛选 | 按钮显示受控词表的中文语义（如 `feeds` 显示「前者的产出是后者的输入」），不显示英文词表 ID |

静态结构图不含行情；页面固定写明「静态结构图；市场数据缺失」与非投资建议声明。低置信度、高置信度与校验通过都只描述结构关系的把握，不代表来源已核验；页面不得暗示自动核实产业事实。

## 交互

- 搜索：匹配节点 ID 与名称，实时过滤；无结果时显示空态提示。
- 环节、关系与阶段筛选可组合；每组的「全部」复位该组筛选。替代临界条件是可观测触发条件，不是预测；全球对齐标签与核验状态分别显示，不代表已核实。
- 点击或 Enter/Space 选中节点；选中态用 `aria-pressed` 表达，并有可见焦点样式。
- 缩放 0.5×–2×，重置按钮同时复位搜索、筛选、缩放与选中。
- URL hash 保存选中节点（`#node=<id>`）；刷新、前进、后退后状态一致。

公司列只表示映射事实，不表示核验；核验状态与证据在详情面板。搜索框同时匹配节点 ID、节点名与已映射公司名与代码。页面顶部已提供独立的 **Facet 强调** 筛选控件（`#facet-filters`），可与环节、关系、阶段筛选组合使用以高亮命中节点与边。

### 节点详情：Purity Tier 竞品横向对比矩阵

- 点击任意节点后，详情面板以与 CLI `query --pure-plays` 完全同源的分桶结果（由 Python 构建阶段预计算写入 `GRAPH_DATA.nodePurityTiers`，确保 CLI 与 HTML 零逻辑分叉）渲染三层硬隔离的横向对比表格：`Tier 1: 已核验量化`、`Tier 2: 未核验估算`、`Tier 3: 未量化 / 争议 / 过期 / 遗留`。
- 表格固定包含 11 列：`公司与代码`、`市场`、`角色`、`核验状态`、`营收暴露%`、`利润贡献%`、`供应层级`、`商业化阶段`、`全球对齐`、`大客户锚点`、`证据链接`；Tier 3 显式展示未参与纯度排序提示。
- 面板顶部提供「仅看直接业务 / 含相邻」交互切换按钮（`#purity-scope-toggle`），默认仅看直接业务，切至含相邻时保持角色徽标清晰区分不混淆；无公司映射时显式显示「暂无公司业务映射」缺口。

## 安全

- 证据链接只能是本体目录内的相对路径；`..`、反斜杠、绝对路径、逃逸 symlink 在校验期拒绝。
- 节点与边的可选 `evidence` 与公司卡证据同规则（必须存在、相对、不越界）；缺证不阻止构建，但 `coverage.missingEvidence` 给出缺证节点数与边数。
- 输出中不出现宿主机绝对路径（用户名、临时目录、仓库绝对路径）。
- JSON 内嵌前转义 `<`、`\u2028`、`\u2029`，避免提前闭合脚本或断行注入。
- 证据链接按输出文件位置计算相对路径，因此图谱与证据文件要一起移动；输出目录放在本体内部（默认 `paths.output`），否则相对的向上跳转会把本机目录名写进产物。

## 响应式与可访问性

- 390px 视口不出现横向溢出（图区可横向滚动，页面本身不滚动出界）。
- 正文 16px 起、对比度合规、`lang="zh-CN"`、标题层级正确。
- 键盘可达：筛选按钮、节点、缩放与重置都能用键盘操作。
- 详情面板 `aria-live="polite"`，选中变化可被读屏感知。
- 置信度不只靠颜色区分：低置信度关系同时有虚线样式与文字「低置信度」，核验状态有文字徽标。

## 本地验收命令

```sh
# 构建四套示例
uv run --with pyyaml python -m ontology.cli build examples/demo-ontology
uv run --with pyyaml python -m ontology.cli build examples/demo-energy
uv run --with pyyaml python -m ontology.cli build examples/pcb-industry
uv run --with pyyaml python -m ontology.cli build examples/high-speed-interconnect

# 无外部资源、无绝对路径
grep -nE '<script[^>]+src=|<link[^>]+href=|https?://' examples/*/dist/index.html
grep -nE '/Us[e]rs/|/ho[m]e/|/tm[p]/' examples/*/dist/index.html

# 覆盖缺口与缺证数（missingEvidence）
uv run --with pyyaml python -m ontology.cli coverage examples/demo-ontology --json
```

浏览器级断言（筛选、重置、hash 恢复、零脚本错误、390px 视口）由 `tests/browser-assertions.js` 在 Chromium 中执行；无 Chromium 时该用例自动跳过，用 `scripts/acceptance.py` 做静态替代检查。
