# 数据契约与暴露面

实现与权威契约位于本技能目录的 `scripts/`。本文登记本技能需要的判据，并把暴露面写在最前面。

## 暴露面（先读这一节）

**所有通过 `portfolio_publication.publish()` 写入的内容，最终都可能被匿名只读 RPC 读到。** 发布库默认不开放，但 owner 一旦按部署方的授权配置把 schema 暴露到 API、并给 `anon` 授予 schema usage 与函数 EXECUTE，互联网上的匿名调用者就能：

- 用 `changes(after, limit)` 逐个游标翻完整事件流（包括历史与已被取代的版本、`reconstructed`/`unknown` 快照）；
- 用 `executions(from, to, …)` / `snapshots(from, to, …)` 按日期区间检索；
- 用 `current_snapshot()` 读到当前生效的快照。

由此得到三条不变式：

1. **发布即公开**：一条事件进入 `events` 就等价于进入只读互联网（在该部署已开放匿名读的前提下）。不要把「以后再说」的字段先发布出去。
2. **收窄字段不等于召回**：`settings.*_fields` 只影响投影，读者看到的是**当前**白名单；收窄或撤销匿名授权能阻止后续读取，但已被读者复制的数据无法召回。删除/隔离事件也一样——它们可能已在别人手里。
3. **匿名读者看不到写入侧与配置**：`portfolio_reader` 只有 `changes`、`executions`、`snapshots`、`current_snapshot` 四个函数的 EXECUTE，对 `events`、`quarantined_events`、`settings` 均无权限（`permission denied` 是预期）。核对 `settings.publication_domain`、`settings.*_fields` 需要有表权限的 owner 视角。

匿名可见的字段由远端 `settings` 决定，本地只能用子集（代码侧强制）。默认三个数组都是空，即只暴露契约元数据。

## 绝不发布的字段

- 账户标识、券商账号、`userid`、账户名以外的私有标签；`account_id` 只在本地与服务端域派生里使用，不进入 payload。
- 原始上游响应、适配器正文、浏览器 cookie、SQLite 路径、密钥、配置内容。
- 自由文本备注、成本明细这类 owner 未显式白名单化的字段：`publish()` 对未知字段直接 `unsupported * field` 拒绝整批。

`account_fields` 里的 `liabilities`、`assets` 等属于财务敏感数据；即使技术上可开，也要按「发布即公开」重新评估，而不是默认可发。

## 复盘消费者读取

`portfolio_collector.py trades` 的 JSON 额外返回 `coverage: "unproven"` 和查询日期范围内的 `conflicts` 数量。返回的 `trades` 是本地规范记录，不包含隔离的冲突版本；存在冲突时不能把规范记录当作已解决的成交事实。当前采集虽验证分页，但没有保存上游日期覆盖证据，因此空列表和成功采集均不能证明目标日无成交；冲突计数是保守提示，也可能包括为保留旧证据而记录的时间字段刷新。读取不发布、不确认批次、不推进同步游标。

observed 快照目前只保留账户的 `name`、`type`，不保留其他账户摘要字段；历史导入白名单不证明同名字段在上游账户响应中具有相同含义。在获得可核验的上游字段定义前，不采集任意未知标量，缺失财务字段应标为缺口。快照的 observed 与日期确认只证明来源日期，并不证明日终。

hub/MCP 的持仓时间戳来自账户 `lastSyncTime`。当该通道返回当日成交时，采集器必须将最近一份前日完整持仓按其后、成交覆盖窗口内的全部买卖净额滚动，并与当前数量逐代码核对；MCP 窗口为 30 天，基线更早时结果为 `unknown`。只有匹配时才标记 `reconciliation: passed` 并允许该快照进入有效快照和发布队列；没有有效基线、成交字段不足或数量不匹配时分别标为 `unknown` / `failed`，保留原始观察但设 `completeness: unverified`，禁止作为最新有效持仓或发布。T+1 仅限制当日买入股份的卖出时点，不解释持仓数量缺失。当前成交分页没有独立总条数证明，所以 `passed` 仍属于 best-effort 对账，不能提升为上游完整性证明。

## 本地侧（私有 SQLite）

| 表 | 作用 | 发布相关性 |
|---|---|---|
| `runs` | 每次采集的状态与 `reason` | 不发布 |
| `staged` | 失败批次的原始分片 | 不发布 |
| `observed_snapshots` | 通过本地检查的动态快照 | 快照事件来源 |
| `observed_trades` | 成交（`oid_vid:` 组合身份或 `history_id`） | 成交事件来源 |
| `trade_conflicts` | 同身份不同内容的隔离行；也保留 `entry_time` 刷新前的旧 payload | 不发布 |
| `snapshot_publication` | 快照 revision 与内容摘要 | 决定 revision |
| `trade_publication` | 已入队成交身份 | 决定是否重复入队 |
| `publication_outbox` | 待发布事件（`seq` 单增） | 发布输入 |
| `portfolio_sync_state` | 本地游标与目标指纹 | 直连与 `--emit-sql` 的起点；表缺失视为游标 0 |
| `publication_account` | 绑定账户（单账户） | 决定发布域 |
| `imported` / `imported_publication` | 历史导入与显式入队 | 历史快照来源 |
| `publish_plan` | 每个待定事件的 `keep`/`suppress` 判定（内容签名 + 判定时间） | 不发布；决定哪些事件不进入公开流 |

## 内容级重复拦截（发布前）

上游订单对标识（`oid`/`vid`）**不稳定**：同一笔成交在下一次采集时可能拿到全新的对标识，于是本地会为其生成不同的 `source_id` 与 `event_id`。因为公开流是 append-only 且**发布不可召回**，服务端只按 `event_id` 幂等、**不会**按内容去重，所以重复必须在本地发布前拦下。

规则（在 `portfolio_sync.py` 内，对直连、`--emit-sql` 与 `--acknowledge` 三条路径完全一致）：

- 成交的内容签名 = 账户 + **上海时区来源日期** + 代码 + 方向 + 数量 + 价格 + 金额，数值统一规范化（`83.350000` 与 `83.35` 同一身份）。
- **费用不参与签名**：两条采集通道对同一个零的写法不同（`0.000000` 与 `0.0`），且账本会在事后为已发布成交补填费用；纳入会把重采误判为新交易。
- 判定以「一次采集运行」为单位：同一运行里内容完全相同的多行是**真实的多笔成交**，全部发布；后续运行才出现的同内容行才是重采，按已发布数与已计划发布数抵扣后拦截。
- 每个 `seq` 只判定一次并**冻结**在 `publish_plan`。逐批重算会让前一批自身发布成功后把同一内容当成「已公开」，从而扣掉后一批里的真实成交。
- 被拦截的事件仍计入游标推进（否则每次同步都会重试同一批），判定可在 `publish_plan` 审计；`--emit-sql` 为只读，不会创建或改写该表。
- 快照不参与去重（快照本就是按 `source_time` + `revision` 追加的整份状态）。

**已实测的两个事实**（2026-11-17，发布后按持仓数量勾稽）：

- **同一次采集运行内、内容完全相同的多行是真实的多笔成交**，不是重复。例：11-17 `301413` 卖 100@80.02 有 3 行，而该股当日卖出总量正好 300 股（3×100）；10-30 `688716` 卖 347@24.68 有 2 行，而 10-29 当日买入 694 股（2×347），两次卖出各对应一手。上游账本本身就返回多行（甚至连费用分别为 `9.38` / `9.37`），这是正常的多笔成交，必须全部发布。
- **后续采集运行重新报告已公开成交才是重复**：`oid`/`vid` 不稳定导致同一笔重新入库（新 `source_id`）。这是唯一需要拦截的情形。

因此不要用“内容相同”当作重复的唯一判据。**已知的保守面**：若某笔成交的内容与已公开成交逐项相同、又确实是新增成交（与已公开那几笔不同批），发布侧只能按“跨运行”规则将其拦下；少发的行保留在 `publish_plan` 可事后核实并单独补发（需授权），而重复公开无法召回。
| `mcp_identity_map` | MCP 成交内容签名 → 已认领或已派生的身份（仅本地审计） | 不发布 |

## 空快照隔离与同步时效

hub/MCP 空持仓先与本地前日有效基线和流水净额勾稽；未解释的余量、缺少对应当日卖出或基线超出 30 天覆盖窗口时整次采集以 `mcp_upstream_inconsistent` 失败，`staged` 保存 `snapshot` 和 `empty_position_diagnostic`，不生成本次 outbox。无基线时快照记录 `baseline_check: unavailable`。这些诊断包含私有明细，只留在本地，不加入发布 payload。同步时间 `last_sync_time` 和 `stale_upstream_cache` 告警也只留在本地；阈值和节假日限制见 [操作指南](operations.md)。

## MCP 通道与浏览器通道不是等价证据源

官方投资账本 MCP（`scripts/portfolio_mcp.py`）与其 Magpie hub 通道（`scripts/portfolio_hub.py`，`channel: hub`）返回的都是已解析的工具结果，不是上游原始报文，因此它们与浏览器通道在下列三点上不等价，复核时必须按 `channel` 区分：

1. **持仓时间戳**：MCP 没有独立持仓时间戳，快照 `source_time` 取账户 `lastSyncTime`（与账户同源，不能互相印证）。本地快照记录因此带 `position_timestamp_proven: false`。原有“账户时间 == 持仓时间”检查在该通道内成为恒等式，不再有区分力；`source_atomicity` 仍记为 `unknown`。
2. **成交身份与时刻**：MCP 不返回 `history_id` / `oid` / `vid`，也不返回时分秒。身份由「同一账户、同一来源日、同一业务内容（日期、代码、方向、数量、价格、金额）的分组序号」派生，已有身份优先认领（记入 `mcp_identity_map`）；`source_time` 为北京时间零点且 payload 不含时刻字段。费用字段不参与内容签名：上游两通道对同一笔成交的费用文本不一致，参与会造成误隔离。换通道不得使同一笔成交以不同身份重复发布；已发布事件保持原身份，本地不改写。
3. **分页覆盖**：MCP `queryMoneyHistory` 无 `total` 字段，只有 `page`/`count`/`maxPage`。区间总条数由分页累加得出并标 `total_proven: false`；采集窗口默认 30 天（以今日为终点），因此空结果只证明该窗口无成交，不证明账户历史上无成交。

证据摘要的语义随之收紧一档：`evidence_sha256` 仍是对应 observed payload 的摘要（本来就是如斯，不是原始报文摘要），但 MCP 通道的 payload 来自已解析结果，故它不覆盖上游报文文本；数字文本由 `Decimal` 规范化（`83.350000` 与 `83.35` 同一身份）以避免通道间假差异。

`evidence_sha256` 是对应 observed payload 的摘要（不是原始响应或独立核验的证明）。因此就地刷新 observed payload 时必须保留被替换的旧 payload（追加到 `trade_conflicts`），否则已入队事件的摘要会悬空。

## 发布侧（远端 `portfolio_publication`）

- 写入只经 `publish(event_id, kind, source_time, payload)`；`kind` 为 `execution` 或 `snapshot`；事件 ID 唯一且内容不可变，重试同内容返回原 `seq`，同 ID 不同内容 `event id conflict`。
- 每个事件必须带时区化的 `source_time`；成交 `source_time` 优先用采集到的 `entry_time`（`日期T时刻+08:00`），仅有日期时为北京时间零点，且此时 payload 不含 `entry_time`。
- 快照必须整份（一个 `positions` 数组），不得是部分集合；`observed` 需 `date_confirmed=true`、`complete=true`。
- 投影后读者可见：`execution_id`/`snapshot_id`、`revision`、`fetched_at`、`source`（固定 `ledger`）、`source_consistency`、`completeness`、`schema_version`，以及 `settings` 当前放行的业务字段。
- 事件流是**commit 顺序**（`seq`），不是来源时间顺序；历史回填会出现在较新的 `seq` 上。分页上限 1000。
- 单账户：首次发布使用 `HMAC-SHA256(key, JSON["publication-domain", account_id])`；已绑定旧域时，事务内仅在域不匹配时尝试 `JSON["account", account_id]`，两者均不匹配则整批失败。`settings.publication_domain` 为 `NULL` 且 `events` 非空时拒绝写入（`existing publication domain requires manual migration`）。

## 游标与计数

两套序列不能混用：本地 `publication_outbox.seq` 是 SQLite 自增行号，远端 `events.seq` 是 PostgreSQL identity；数量相等不构成同步成功的证据。同步成功只表示本地这一批已提交，远端是否已对读者可见需用只读查询确认（`current_snapshot().source_time`、当日 `execution` 条数）。
