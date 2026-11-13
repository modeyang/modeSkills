# 动量输入与计算契约（#123）

在原快照 JSON 中可选提供 `momentum`。`source` 为来源，`current` 包含带时区 `time`、`price`、可选 `high`/`low`；时间须在 as_of 同日同连续交易阶段，且不晚于 as_of。`minutes` 为逐分钟观测数组，元素含 `time`、`price`，可选该分钟成交额 `amount`；窗口需要包含起止点且每分钟完整，不跨午休。价格收益为百分比，相邻五分钟收益差为百分点。成交变化比较两个五分钟内的分钟成交额之和，需 `amount_unit: CNY`。`benchmarks` 按名称提供同来源的 `current` 和 `minutes`，仅同一截止时间计算相对收益。

`previous` 包含明确 `source`、`time`、`price`；无分钟数据且同日、同阶段、同来源时输出实际间隔与观察点收益，不伪称固定窗口。`members` 和 `previous_members` 为含 `id` 和 `change_pct` 的数组，前后身份一致且观察点可比时给出上涨数量变化；当前成员给出上涨比例及涨幅中位数。VWAP 仅在 `amount_unit: CNY`、`volume_unit: shares` 和当前累计成交额 `cumulative_amount`、累计成交量 `cumulative_volume` 均可靠且结果处于已提供的高低范围时计算；同时必须有从当前连续交易阶段起点到当前时刻每分钟完整的有效分钟序列。单次快照和连续快照不计算 VWAP。无法计算时为 null 或附 gaps。标签是描述性证据，非盈利信号。调用方负责确保价格复权、币种、成交字段、样本来源、单位及数据覆盖真实一致；本模块不采集或验证提供方数据。
