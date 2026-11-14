# 观察快照与可比变化契约（#125）

`scripts/snapshot_store.py` 从标准输入读取一次观察，向标准输出返回变化投影。它只在被调用时运行，不联网、不启动定时任务、不读取 INVESTRAG 静态持仓，也不产生交易指令。

## 输入

| 字段 | 要求 |
| --- | --- |
| `as_of` | 带时区的 ISO 时间；日期必须等于 `trading_day` |
| `quote_time` | 带时区的提供方行情时间；同日且不晚于 `as_of` |
| `trading_day` | `YYYY-MM-DD`，由调用方依据可靠交易日历确认 |
| `phase` | 交易阶段，来自 `intraday_metrics.py` 的 `phase` |
| `source`、`caliber` | 行情来源与分析口径（单位、复权、排名规则等）标识 |
| `sample_scope` | 对象；必须含 `universe_id`、`coverage` 与 `members` 或 `constituent_codes` 代码数组；可含 `window`、`sample_count`。存储时对去空白、大写后的代码集合计算 SHA-256 指纹，只比较指纹，不存成员清单 |
| `market`、`themes` | 可选行情/主题观测；仅保留下列 allowlist 字段 |

保存的 `market` 只含 `limit_up`、`limit_down`、`turnover`、`indices`（`name`、`change_pct`）、`breadth`（`up`、`down`、`flat`、`median_pct`、`up_ratio`）。保存的 `themes` 每项只含 `name`、`change_pct`、`coverage` 及 `participation`（`assessment`、`up`、`down`、`flat`）。`sample_scope` 只保存上表标量键。账户 ID、持仓、数量、成本、现金、总资产以及任何未列出的嵌套字段会被丢弃，不进入快照文件或测试夹具。

## 存储

所有交易日判断先将带时区时间归一为 `Asia/Shanghai`（固定 +08:00），UTC 跨日但北京时间同日的时间按同一交易日比较。默认目录为 `~/.a-share-intraday-analysis/snapshots/`，由 `A_SHARE_INTRADAY_SNAPSHOT_DIR` 覆盖。脚本从自身所在位置向上查找含 `skills-unified/` 和 `CHANGELOG.md` 的仓库根；解析后的快照目录若位于该仓库内则拒绝写入。目录权限为 `0700`，文件为 `0600`，通过同目录临时文件原子替换。每个交易日一个 `YYYY-MM-DD.json`，内容为 `version`、`trading_day`、`observations` 数组。读取时只使用当前交易日文件。若当前日文件损坏、schema 错误或含任何无效观测，调用失败并保留原文件字节不变；不会跳过坏记录后覆盖历史。

## 输出

- 首次调用或当前交易日无有效记录：`available: false`、`baseline: null`、`gaps` 包含 `missing baseline`，`changes` 与 `counterexamples` 为空。其它交易日文件列在 `cross_day.ignored_days`，并给出 `cross_day_isolated` 提示，绝不作为当日基线。
- 来源、口径、样本范围（含成员指纹）、阶段、交易日、观察时间或行情时间不可比：`available: false`，`gaps` 含带前后值的具体原因（`source_changed`、`caliber_changed`、`sample_scope_changed`、`phase_changed`、`trading_day_changed`、`time_not_ordered`、`quote_time_not_advanced`），不计算任何变化。
- 可比：`available: true`，`baseline` 给出上一有效观察点元数据；`changes` 只列出双方共有数值字段的差值，以及新增/移除数值字段；`counterexamples` 列出符号反转；`invalidation` 给出失效条件；`next_check.after` 与 `require` 给出下一验证点必须保持的口径。输出不重复整篇快照。

变化是机械数值差，不构成信号或投资建议。缺失数据不代表没有风险；不可比时应先补齐来源、口径、样本范围与时间，再观察下一验证点。

仅供理论学习和理论练习使用，不构成投资建议。
