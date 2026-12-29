# `sector-relative-strength-v1`：板块相对强度右侧策略

## 定位

先确认板块相对市场走强且指数趋势向上，再在板块内寻找相对领涨、站上中长期均线的个股。输出研究候选，不预测收益、不构成交易指令。

## 输入与时间口径

脚本接受共享契约定义的 `SectorPanel` JSON：

```json
{
  "as_of": "YYYY-MM-DD",
  "benchmark": {"code": "...", "bars": [{"date": "YYYY-MM-DD", "close": 1, "amount": 1}]},
  "sectors": [{
    "code": "...", "name": "...",
    "bars": [{"date": "YYYY-MM-DD", "close": 1, "amount": 1}],
    "members": [{"code": "...", "name": "...", "bars": [{"date": "YYYY-MM-DD", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "amount": 1}]}]
  }]
}
```

- 所有数据必须是按日期严格递增的已完成日线，最新有效日期必须等于 `as_of`；禁止使用未来数据。
- 每个板块与同一基准至少有 **61 个共同有效收盘价**，用于5/20/60日收益及MA20趋势计算。
- 每个板块至少有 **10 个有效成员**。有效成员需在该板块/基准共同的最近61个交易日都有有效收盘价，且包含 `as_of`。
- `members[]` 按调用方提供的 `as_of` 时点成分股处理；评估器无法独立验证成员名单的点时性或完整性。
- `amount`、`volume`、`open/high/low` 不参与本策略计算；成交额不能替代成员广度。

## 数据入口与缓存

`scripts/build_sector_panel.py` 使用同花顺行业目录中 `881*.TI` 指数、成分名单及本地 `v_daily_qfq` 前复权日线构造输入。行业与概念目录缓存30天，按需成分名单缓存7天，默认存放于 `~/Library/Caches/INVESTRAG/quant-stock-selection/sector-universe/`；过期时自动刷新，`--refresh-universe` 可强制刷新。概念目录单独缓存，不与行业板块混排。

板块指数与基准日线每次重新查询；股票日线只用本地库。脚本在发起远端行业批量请求之前检查本地 `v_daily_qfq` 最新日期必须严格等于 `as_of`。落后时默认 fail-closed；加上 `--auto-sync` 才经 `_duckdb_lock.run_hithink_cmd("data", "sync", require_env_file=True, duckdb_timeout=180)` 同步并重读日期，失败摘要带 `sync_attempted: true`。本地日期超前于 `as_of` 时不同步。成分缓存日期与 `as_of` 不同则保留候选但将报告降为 `partial`，并在输入 provenance 标出快照日期。`--as-of` 仅支持当日（`Asia/Shanghai`）或当前最新已完成交易日（如周末/节假日/下一交易日 15:00 收盘前复盘上一交易日）；历史回测必须另备历史成分名单。

## 板块指标

收益以共同日期对齐，单位为百分比；相对强度单位为百分点：

```text
sector_return_k = (sector_close[t] / sector_close[t-k] - 1) × 100
benchmark_return_k = (benchmark_close[t] / benchmark_close[t-k] - 1) × 100
relative_strength_k = sector_return_k - benchmark_return_k
k ∈ {5, 20, 60}
```

```text
sector_MA20 = 最近20个共同交易日板块收盘均值
prior_MA20 = 截止t-5交易日的20日均线
MA20_rising = sector_MA20 > prior_MA20
close_above_MA20 = sector_close[t] > sector_MA20
```

至少3个有效板块才计算横截面百分位。对同一as_of横截面计算各窗口RS百分位（并列取平均名次）：

```text
sector_momentum_score = 0.20*pct(RS_5)
                      + 0.50*pct(RS_20)
                      + 0.20*pct(RS_60)
                      + 0.10*(close_above_MA20 ? 100 : 0)
```

板块右侧准入同时要求：

```text
relative_strength_20d > 0
and MA20_rising
and close_above_MA20
and sector_momentum_score >= 70
and member_above_MA20_pct >= 50%
```

40分以下为弱势板块；70分以上为强势筛选线，与拥挤度分开报告。5日和60日RS作多周期输入，不单独设硬门槛。分数是横截面筛选，不是收益预测。

## 成员广度与个股筛选

广度按有效输入成员计算：

```text
member_above_MA20_pct = 100 × (有效成员中 close > MA20 的数量) / 有效成员数
```

有效成员不足10只时，该板块 `status` 和 `breadth.status` 为 `insufficient_data`，广度百分比为 `null`，不产生个股候选。不会用成交额、换手率或其他指标代替广度。即使数据充足，广度也只描述已提供的有效成员；名单完整性不可验证时不得声称覆盖了全板块。

板块通过趋势门槛后，个股必须同时满足：

```text
stock_return_20d > sector_return_20d
stock_return_20d > benchmark_return_20d
stock_close > stock_MA20
stock_close > stock_MA60
rank(stock_return_20d within valid sector members) <= ceil(valid_members / 4)
```

成员按20日收益降序排名，代码升序用于并列收益的稳定排序；前 `ceil(N/4)` 名视为板块内前四分位。股票候选还须满足 `stock_return_20d > sector_return_20d` 和 `stock_return_20d > benchmark_return_20d`。所有个股均使用同一板块/基准最近61个共同交易日，确保收益和均线可比较。

## 输出与状态

运行结果包含：

- `as_of` / `data_cutoff`、benchmark代码与日线覆盖；
- 各板块5/20/60日收益、RS横截面百分位、动量分、板块排名和MA20状态；
- 输入成员数、有效/无效成员数、有效成员覆盖率、MA20上方比例；
- 统一 `candidates` 报告及 `selected_leaders` 兼容字段，候选含分数、指标、条件与失效项；
- 顶层 `eligible`、`no_match`、`partial` 或 `insufficient_data` 状态，及数据质量错误、来源与限制。

`partial` 表示至少部分板块可评估、但仍有板块因覆盖不足被明确跳过；每个不足的板块单独标记 `insufficient_data`。少于3个有效板块时不能计算横截面动量排名并返回 `insufficient_data`；基准不足61根有效日线时全局停止计算。板块充分但无个股通过时返回 `no_match`。

## 执行

```bash
# 1. 组装板块面板并执行右侧相对强度评估
# 脚本会在远端行业请求前检查本地 v_daily_qfq。落后且未加 --auto-sync 时直接失败。
python3 .agents/skills/quant-stock-selection/scripts/build_sector_panel.py --as-of YYYY-MM-DD --output /tmp/sector-panel.json
# 可选：落后时由脚本经全局 DuckDB 锁调用 hithink-finance data sync（不是 db sync），超时 180 秒
python3 .agents/skills/quant-stock-selection/scripts/build_sector_panel.py --as-of YYYY-MM-DD --output /tmp/sector-panel.json --auto-sync
python3 .agents/skills/quant-stock-selection/scripts/sector_relative_strength.py --input /tmp/sector-panel.json
python3 .agents/skills/quant-stock-selection/scripts/build_sector_panel.py --self-test
python3 .agents/skills/quant-stock-selection/scripts/sector_relative_strength.py --self-test
```

脚本仅使用Python标准库，不访问网络或供应商接口。扫描不含股票池市值/ST/流动性过滤、财务、估值、费用和滑点；回测时还须按策略验证规范处理历史成分、可成交性与生存者偏差。
