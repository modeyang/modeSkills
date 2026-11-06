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
