# 已知限制与失败模式

本文件列出这个技能**做不到**什么，以及哪些误用会产出看起来正确、实际错误的结果。定期更新；未列出的限制不代表不存在。

## 边界：本技能不做什么

- **不含行情与实时信号**：没有价格、成交量、涨跌幅、资金流、估值、拥挤度。图谱、监控清单与持仓穿透均为低频静态结构快照，无法判断「板块是否启动」或「是否该买」；外部实时信号叠加层（`build --overlay`）不属于当前 P0 范围。
- **不做取数与网络请求**：不抓网页、不解析研报 PDF、不调用 LLM 抽取。来源收集与核验是 agent/用户的工作，全部 CLI 命令仅读本地文件或标准输入，全程零网络。
- **不直连私有持仓数据库、不落盘私人财务数据**：遵循 [ADR-0001](../../../docs/adr/0001-to-ontology-readonly-contracts.md)，`to-ontology` 不内置 SQLite/Supabase 持仓查询，也不写入任何持仓快照文件。`xray` 依赖调用方传入脱敏相对权重 JSON 或通过管道接收 `portfolio-sync` 输出，并在内存中立即丢弃账户与绝对金额字段。
- **不产出交易建议**：不输出买卖点、仓位建议、目标价或择时信号。节点覆盖度、关系强度、`Purity Tier` 与 `Max Blast Radius` 都不是投资推荐。
- **不做自动事实生成**：缺证据时结果是「缺口」，不会被补全。`unverified` 就是未验证，缺失的 `revenue_exposure_pct` 或 `tipping_point` 保持 `null` 而不估算。

## 实现层面的已知限制

| 限制 | 影响 | 现状 |
| --- | --- | --- |
| P0 仅为静态语义底座 | 离线 HTML 无法叠加实时行情或舆情热度；尚无场景化冲击传导（`--shock-type`）与证据半衰期审计（`--stale-days`） | 明确划归 P1–P3 路线图，不在当前静态底座中引入动态数据源 |
| `xray` 权重依赖输入口径 | 若上游仅提供股票市值（如 `portfolio-sync` 管道），归一化仅覆盖股票持仓（`equity_only_normalized`），不含现金、债券与衍生品；若既无权重也无市值，则回退为等权（`equal_weight_fallback`）并输出警告 | 输出字段 `weight_basis` 与 `warnings` 明确标注口径；需包含现金仓位时应由调用方提供 0–1 显式 `weight` |
| `Max Blast Radius` 天然非加总 | 单家公司可同时映射多个节点、环节、大客户锚点或正交维度，各风险桶波及仓位之和通常大于组合总权重 | 所有风险桶均显式标记 `non_additive: true`，严禁将跨桶数值直接相加；互斥可加总口径仅看 `coverage`（`Portfolio Coverage`） |
| `revenue_weighted_exposure` 遇缺则留空 | 某持仓命中节点但缺少 `revenue_exposure_pct`（或属 `legacy_only` 卡）时，无法计算营收加权敞口 | 保持 `null` 不填 0、不凭空估算；节点级聚合亦仅对已量化明细汇总并保留 `null` 缺口语义 |
| `Purity Tier` 区间排序与 Tier 3 隔离 | `revenue_exposure_pct` 为 `[low, high]` 区间时按中值排序，仅作相对顺序参考，不代表精确拆分；Tier 3（缺量化、`disputed`/`outdated`、`legacy_only`）被硬隔离 | 原始区间完整保留显示；Tier 3 固定按 `company_id`/`business_id` 升序，明确标注未参与纯度排序 |
| 跨市场裸代码歧义与 `PRIVATE` 边界 | 同一裸数字代码在已加载本体中命中多个不同资本市场且未给 `--market` / `market` 提示时，无法自动决定归属；`PRIVATE` 非上市实体没有公开交易代码 | 歧义时显式返回 `status: "ambiguous"`（或 `xray` 记入 `ambiguous_positions`）并列出 `candidates`，绝不静默择一；`PRIVATE` 实体需通过 `lookup --query` 检索 |
| 替代风险雷达依赖已声明边 | `xray` 的 `substitution_risks` 仅扫描本体中明确建模的 `substitute_for` 边（命中节点为 `to` 端）；未建模的技术替代不会被发现，`tipping_point` 缺失时标 `null` | `tipping_point` 仅表达可观测触发条件，不构成替代时间或概率预测；`validate`/`coverage` 会显式提示 `missingTippingPoints` |
| `watchlist` / `lookup` 跨本体覆盖受加载目标限制 | 只检索本次通过 `--ontology`/`--investrag-root`/`--manifest` 加载的本体；开启 `--skip-invalid` 时坏本体会被跳过 | 输出必含 `ontologies` 与 `skipped_ontologies`，默认 fail-fast 防静默漏检 |
| 浏览器级断言需要 Chromium | 无 Chromium 环境浏览器测试自动跳过 | `tests/browser-*.js`；`scripts/acceptance.py` 与静态单元测试提供替代检查 |
| 依赖 PyYAML | 无 PyYAML 时 CLI 直接失败 | `uv run --with pyyaml` 或 `pip install pyyaml`；无其他第三方依赖 |
| 单一 HTML 单文件 | 节点很多时页面变长、首屏变慢 | 已验证到 20 节点 / 17 条边的示例规模；百级以上未做性能测试，更大规模需要分片或工作台（未实现） |
| 布局是固定泳道 | 环节特别多时横向滚动 | 可横向滚动与缩放；HTML 已提供环节、关系、阶段与 Facet 强调筛选，不做自动力导向布局 |
| `coverage` 部分类别是启发式 | `unresolved`/`invalidEvidence` 靠错误文本归类 | 已知债务：结构化错误分类未做 |
| 节点/边证据是可选字段 | 不填 evidence 也能 `validate`/`build` 通过 | `coverage.missingEvidence` 显式报缺证节点/边数与清单；校验只查路径存在、相对且不越界，不判断来源是否支持结论 |
| 中文优先文档 | 非中文读者门槛高 | 暂不做完整多语言本地化 |
| 真实主题示例仍是结构草图 | `examples/pcb-industry` 与 `examples/high-speed-interconnect` 均无来源、无公司卡，不能当业务映射版使用 | 升级为业务映射版需要逐节点补一手来源、填 `evidence` 并用 exposure 承接公司业务 |
| INVESTRAG legacy 卡只读 | 旧卡片没有证据链接、不会自动迁移 | `coverage` 报 `unmigratedCards`；`lookup`/`watchlist`/`xray`/`--pure-plays` 可索引但强制标注 `legacy: true` 与 `verification_status: "unverified"`，纯度归入 Tier 3 |
| 浏览器测试依赖本机 Chrome 路径探测 | CI 无浏览器时跳过而非失败 | 静态检查兜底，见 [references/acceptance.md](references/acceptance.md) |

## 常见失败模式（含修法）

| 失败模式 | 症状 | 修法 |
| --- | --- | --- |
| 陈旧快照：读旧 HTML 当结果 | 公司映射与知识库不一致 | 永远从源卡片重新 `build`，不手改 HTML |
| 缺公司来源配置 | 新公司被静默忽略 | `validate` 先跑；`paths.companies` 必须是本体目录内存在的目录 |
| 未知节点前缀 | 节点被丢弃 | ID 必须 `root.segment.node`；`validate` 会点名 |
| 误将需求端或市场外主体混作供给缺口 | `unmappedNodes` 充满终端应用或海外龙头 | 在节点声明 `node_kind: sink`、`bridge` 或 `external` |
| 非上市核心实体伪造 ticker | 用占位代码污染索引 | 设 `market: PRIVATE` 并省略 `ticker`（或设 `null`） |
| 双写冲突 | exposure 与 legacy `chain_nodes` 不一致 | 以 exposure 为准补齐或删除 legacy 字段 |
| 越界/缺失证据 | 构建报错点名公司卡与路径 | 证据移进本体目录，用相对路径 |
| 「构建成功」当验收 | 图能打开但缺一半公司 | 以 `coverage` 为准，`unmappedNodes` 与 `externalUnmappedNodes` 必须显式记录 |
| 缺证当无事 | 节点与边都没有来源，图仍然生成 | 看 `coverage.missingEvidence` 的缺证节点/边数，补 `evidence` 相对路径或如实记为来源缺失 |
| 把 `Max Blast Radius` 当可加总行业占比 | 把不同节点或大客户桶的波及仓位相加得到 >100% 后误判数据出错 | 理解 `non_additive: true` 语义：它表示单风险触发时的组合最大波及面，不可跨桶加总 |
| 把 `Tier 2` 未核验估算与 `Tier 1` 混排 | 凭估算占比直接认定最纯标的 | 严格遵守三层 `Purity Tier` 隔离，先核验来源再比较 |
| 把拓扑当因果 | 用 `feeds` 推演涨价传导 | 逐边标 `confidence` 并补证据，见 [references/method.md](references/method.md) |
| 伪代际拆解 | 用「一代/二代」一条线解释所有竞争 | 改为正交 facet 家族 |
| 重复计数 | 同一业务在多个节点各算一次 | 一条 exposure 只挂一个节点，跨环节就拆成两条业务记录 |

## 安全与隐私

- `examples/demo-*` 是虚构公司、虚构代码、虚构证据；`examples/pcb-industry` 与 `examples/high-speed-interconnect` 是真实主题但无来源、无公司映射的草图。两者都不含真实研报原文、持仓、账户或个人信息。高速电互连示例的概念卡含有真实上市公司名称与代码，仅作为标注为“仅名单/待核”的研究待办候选，不是业务归属或推荐清单。
- **`xray` 隐私隔离保证**：解析持仓输入时立即在内存中执行白名单投影（仅提取 `ticker`/`code`/`symbol`、可选公开 `market` 提示、以及 `weight` 或经归一化后的相对比例），立即丢弃且绝不在 stdout、stderr、异常信息或任何文件中输出 `account_id`、`name`、`quantity`、`cost`、`price`、`value`、`market_value` 或 `total_market_value`；全程只读、零磁盘写入。
- 证据和配置中的显式路径必须通过目录边界等严格校验；证据链接仅接受本体目录内存在的相对文件；`Ontology Manifest` 路径亦受相对路径与防越界约束。
- 导出与跨本体命令（`export`、`lookup`、`watchlist`、`xray`）的自由文本宿主机路径检查是启发式：识别常见系统根目录、多层绝对路径、Windows 盘符和 UNC 路径并跳过 HTTP(S) URL；不要依赖该检查清除所有敏感路径，发布前应人工审查内容。
- 不要把你的私有知识库原文或真实持仓提交进本技能仓库；接入私有库请放在本仓库外的目录，用 `adapter: generic`、`adapter: investrag` 或外部 `manifest.yaml` 指向它。

细节见 [DATA-NOTICE.md](DATA-NOTICE.md)。
