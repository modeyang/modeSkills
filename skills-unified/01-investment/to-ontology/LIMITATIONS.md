# 已知限制与失败模式

本文件列出这个技能**做不到**什么，以及哪些误用会产出看起来正确、实际错误的结果。定期更新；未列出的限制不代表不存在。

## 边界：本技能不做什么

- **不含行情**：没有价格、成交量、涨跌幅、资金流、估值、拥挤度。图谱是结构快照，无法判断「板块是否启动」或「是否该买」。
- **不做取数**：不抓网页、不解析研报 PDF、不调用 LLM 抽取。来源收集与核验是 agent/用户的工作，`build` 只读本地文件，全程无网络。
- **不产出交易建议**：不输出买卖点、仓位、目标价、择时信号。节点覆盖度与关系强度都不是推荐。
- **不做自动事实生成**：缺证据时结果是「缺口」，不会被补全。`unverified` 就是未验证。

## 实现层面的已知限制

| 限制 | 影响 | 现状 |
| --- | --- | --- |
| Facet 只能看不能筛 | 多维比较要逐个点节点看 | 详情面板展示 facet；独立 facet 筛选控件未实现 |
| 浏览器级断言需要 Chromium | 无 Chromium 环境该用例自动跳过 | `tests/browser-assertions.js`；`scripts/acceptance.py` 提供静态替代检查 |
| 依赖 PyYAML | 无 PyYAML 时 CLI 直接失败 | `uv run --with pyyaml` 或 `pip install pyyaml`；无其他第三方依赖 |
| 单一 HTML 单文件 | 节点很多时页面变长、首屏变慢 | 已验证到 20 节点 / 17 条边的示例规模；百级以上未做性能测试，更大规模需要分片或工作台（未实现） |
| 布局是固定泳道 | 环节特别多时横向滚动 | 可横向滚动与缩放，不做自动布局优化 |
| `coverage` 部分类别是启发式 | `unresolved`/`invalidEvidence` 靠错误文本归类 | 已知债务：结构化错误分类未做 |
| 节点/边证据是可选字段 | 不填 evidence 也能 `validate`/`build` 通过 | `coverage.missingEvidence` 显式报缺证节点/边数与清单；校验只查路径存在、相对且不越界，不判断来源是否支持结论 |
| 中文优先文档 | 非中文读者门槛高 | 首版不做完整本地化 |
| 第二个真实主题仍是结构草图 | `examples/high-speed-interconnect` 只有 18 节点 / 18 条低置信度边，无来源、无公司卡，不能当业务映射版使用 | 升级为业务映射版需要逐节点补一手来源、填 `evidence` 并用 exposure 承接公司业务；本轮未做 |
| INVESTRAG legacy 卡只读 | 旧卡片没有证据链接、不会迁移 | 报告中标 `unmigratedCards`，需人工迁移 |
| 浏览器测试依赖本机 Chrome 路径探测 | CI 里可能跳过而非失败 | 静态检查兜底，见 [references/acceptance.md](references/acceptance.md) |

## 常见失败模式（含修法）

| 失败模式 | 症状 | 修法 |
| --- | --- | --- |
| 陈旧快照：读旧 HTML 当结果 | 公司映射与知识库不一致 | 永远从源卡片重新 `build`，不手改 HTML |
| 缺公司来源配置 | 新公司被静默忽略 | `validate` 先跑；`paths.companies` 必须是本体目录内存在的目录 |
| 未知节点前缀 | 节点被丢弃 | ID 必须 `root.segment.node`；`validate` 会点名 |
| 双写冲突 | exposure 与 legacy `chain_nodes` 不一致 | 以 exposure 为准补齐或删除 legacy 字段 |
| 越界/缺失证据 | 构建报错点名公司卡与路径 | 证据移进本体目录，用相对路径 |
| 「构建成功」当验收 | 图能打开但缺一半公司 | 以 `coverage` 为准，`unmappedNodes` 必须显式记录 |
| 缺证当无事 | 节点与边都没有来源，图仍然生成 | 看 `coverage.missingEvidence` 的缺证节点/边数，补 `evidence` 相对路径或如实记为来源缺失 |
| 把拓扑当因果 | 用 `feeds` 推演涨价传导 | 逐边标 `confidence` 并补证据，见 [references/method.md](references/method.md) |
| 伪代际拆解 | 用「一代/二代」一条线解释所有竞争 | 改为正交 facet 家族 |
| 重复计数 | 同一业务在多个节点各算一次 | 一条 exposure 只挂一个节点，跨环节就拆成两条业务记录 |

## 安全与隐私

- `examples/demo-*` 是虚构公司、虚构代码、虚构证据；`examples/pcb-industry` 与 `examples/high-speed-interconnect` 是真实主题但无来源、无公司映射的草图。两者都不含真实研报原文、持仓、账户或个人信息。高速电互连示例的概念卡含有真实上市公司名称与代码，仅作为标注为“仅名单/待核”的研究待办候选，不是业务归属或推荐清单。
- 证据和配置中的显式路径必须通过目录边界等严格校验；证据链接仅接受本体目录内存在的相对文件。
- 导出元数据的自由文本检查是启发式：识别常见系统根目录、从边界开始的多层绝对路径、Windows 盘符和 UNC 路径，并跳过 HTTP(S) URL。路径与普通标签可能形似：未知根目录的单层路径可能漏检，多层标签也可能误报；不要依赖该检查清除所有敏感路径，发布前应人工审查内容。
- 不要把你的私有知识库原文提交进本技能仓库；接入私有库请放在本仓库外的目录，用 `adapter: generic` 或 `adapter: investrag` 指向它。

细节见 [DATA-NOTICE.md](DATA-NOTICE.md)。
