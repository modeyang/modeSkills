# 盘中市场快照（#122）

执行 `python3 scripts/intraday_metrics.py < input.json`，输出标准化 JSON。数据采集由调用方负责，本切片不联网、不保存快照。输入 `as_of`、`trading_day`，可分别提供 `market`、`industry`、`concept`；每个分支包含 `source`、带时区的 `quote_time` 和 `collected_at`。交易日由可靠交易日历确定。市场字段可包含 `indices`、`breadth`、`limit_up`、`limit_down`、`turnover`；成交对比仅在双方 `window` 相同时保留。行业与概念分别提供 `coverage`、`universe_id`、`items`（名称、涨幅、上涨数及总数）。排序范围为提供的全部样本，调用方可截取前十。

`previous` 可提供上次行业或概念结果；只有来源、覆盖和明确的样本版本一致才计算名次变化。输入需由调用方确认上次观察点的时间与样本一致性。缺失分支、时间异常及不可比情况在 `gaps` 中报告，不能将异常行情作为当前统一截面。该模块不验证日历、采集实时行情或提供分钟动量及持仓建议。行情来源应在数据中如实注明；恒生聚源数据库（HSJY）仅在实际使用时标注。
