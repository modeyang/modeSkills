# `shape-breakout-v1`：中期突破动量策略

## 定位

识别“中期均线多头 + 60日突破 + 放量 + MACD动量扩张”的A股股票。它是候选生成器，不是完整投资结论。

## Universe

```yaml
market: A股
min_market_cap_yuan: 8000000000
adjust: forward
min_history_bars: 60
```

建议实现时排除ST、停牌、上市不足60日和极低流动性标的；若数据源无法判断，标记 `unverified`。

## Hard conditions

```text
breakout_60d = C_t > HHV(H, 60)_{t-1}
trend_stack = C_t > MA5_t > MA10_t
above_mid = C_t > MA30_t and C_t > MA60_t
return_filter = return_1d_t > 2%
volume_confirmed = VOL_t / MA(VOL,20)_t >= 1.30
macd_expanding = MACD_HIST_t > 0 and MACD_HIST_t > MACD_HIST_{t-1}
```

核心信号要求以上条件全部成立。

## Candle quality

```text
body_ratio = abs(C_t - O_t) / (H_t - L_t)
CLV = (C_t - L_t) / (H_t - L_t)
upper_shadow_ratio = (H_t - max(O_t, C_t)) / (H_t - L_t)
```

- `strict_match`：`body_ratio >= 0.60` 且 `CLV >= 0.75`。
- `near_match`：核心条件成立，`body_ratio >= 0.60`、`CLV >= 0.65`、`upper_shadow_ratio <= 0.35`。
- 分母为0时返回 `insufficient_data`，不得通过过滤。

## Score

| 条件 | 分值 |
|---|---:|
| 60日突破 | 20 |
| `C > MA5 > MA10` | 15 |
| `C > MA30` | 10 |
| `C > MA60` | 10 |
| 日涨幅>2% | 10 |
| 量比>=1.30 | 15 |
| MACD柱线放大 | 10 |
| 实体率>=0.60 | 5 |
| CLV>=0.75 | 5 |
| **合计** | **100** |

## Signal lifecycle

- `candidate`：通过核心条件。
- `strict_match`：核心条件 + 强收盘质量。
- `near_match`：核心条件 + 放宽后的收盘质量。
- `invalidated`：收盘跌回突破位下方，或跌破突破位-1×ATR14，或放量跌破MA20。

## Current adapter

[`scripts/quant_pattern_scan.py`](../scripts/quant_pattern_scan.py) 使用同花顺问财先做核心条件筛选，再用返回的前复权OHLCV计算实体率、CLV和技术分。若改用本地历史数据或其他供应商，只替换 Feature/Universe Adapter，保留本策略定义。
