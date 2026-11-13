# 盘中市场快照（#122）

执行 `python3 scripts/intraday_metrics.py < input.json`，输出标准化 JSON。数据采集由调用方负责，本切片不联网、不保存快照。输入 `as_of`、`trading_day`，可分别提供 `market`、`industry`、`concept`；每个分支包含 `source`、带时区的 `quote_time` 和 `collected_at`。交易日由可靠交易日历确定。市场字段可包含 `indices`、`breadth`、`limit_up`、`limit_down`、`turnover`；成交对比仅在双方 `window` 相同时保留。行业与概念分别提供 `coverage`、`universe_id`、`items`（名称、涨幅、上涨数及总数）。排序范围为提供的全部样本，调用方可截取前十。

`previous` 可提供上次行业或概念结果；只有来源、覆盖和明确的样本版本一致才计算名次变化。输入需由调用方确认上次观察点的时间与样本一致性。缺失分支、时间异常及不可比情况在 `gaps` 中报告，不能将异常行情作为当前统一截面。该模块不验证日历、采集实时行情或提供分钟动量及持仓建议。行情来源应在数据中如实注明；恒生聚源数据库（HSJY）仅在实际使用时标注。

## 可比变化与持久化观察（#125）

离线运行 `python3 scripts/snapshot_store.py < observation.json`。输入必须包含带时区的 `as_of`、`quote_time`、与 `as_of` 同日的 `trading_day`、`phase`、`source`、`caliber` 和对象形式的 `sample_scope`；`market` 与 `themes` 是可选的行情/主题观测元数据。脚本只从这些字段的 allowlist 保存数据，忽略账户、持仓、数量、成本和现金等其它字段。

默认快照目录为 `~/.a-share-intraday-analysis/snapshots/`，可用 `A_SHARE_INTRADAY_SNAPSHOT_DIR` 覆盖。目录必须位于仓库外；文件按交易日命名并设置私有目录/文件权限。首次调用返回 `available: false` 和 `missing baseline`；同日后续调用读取上次有效观察并只投影双方共有的数值字段变化。来源、分析口径、样本范围、阶段或行情时间不可比时，返回具体 `gaps`，变化列表为空。不同日期文件彼此隔离，并在 `cross_day.ignored_days` 提示忽略日期。`counterexamples` 列出符号反转，`invalidation` 与 `next_check` 提供可复核条件。字段 allowlist、gap 名称与存储布局见 `references/snapshot-store.md`。该工具只在被调用时读写，不联网、不启动定时任务，也不读取静态持仓文件。
