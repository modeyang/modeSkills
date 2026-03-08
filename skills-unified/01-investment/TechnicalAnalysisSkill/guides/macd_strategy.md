# MACD策略指南

## MACD基本概念

MACD (Moving Average Convergence Divergence) - 指数平滑异同移动平均线，由Gerald Appel创建。

### 组成部分

| 组成部分 | 计算方法 | 含义 |
|----------|----------|------|
| DIF (快线) | EMA(12) - EMA(26) | 短期与长期指数均线的差值 |
| DEA (慢线) | EMA(9) of DIF | DIF的9日指数移动平均 |
| MACD柱 | (DIF - DEA) × 2 | 快线与慢线的差值放大2倍 |

### 计算公式

```
EMA(12) = 前一日EMA(12) × 11/13 + 今日收盘价 × 2/13
EMA(26) = 前一日EMA(26) × 25/27 + 今日收盘价 × 2/13
DIF = EMA(12) - EMA(26)
DEA = 前一日DEA × 8/10 + 今日DIF × 2/10
MACD = (DIF - DEA) × 2
```

## MACD信号判断

### 零轴交叉

```yaml
zero_axis_signals:
  bullish_crossover:
    condition: "DIF从下方穿越DEA"
    direction: "零轴下方" | "零轴上方"
    notes: "零轴下方金叉更可靠"
    confidence: 0.70

  bearish_crossover:
    condition: "DIF从上方穿越DEA"
    direction: "零轴上方" | "零轴下方"
    notes: "零轴上方死叉更可靠"
    confidence: 0.70
```

### 信号强度分级

| 交叉位置 | 信号强度 | 置信度 | 操作建议 |
|----------|----------|--------|----------|
| 零轴下方金叉 | 弱 | 0.60 | 观察，不急于买入 |
| 零轴附近金叉 | 中 | 0.70 | 可试探性买入 |
| 零轴上方金叉 | 强 | 0.80 | 积极买入 |
| 零轴上方死叉 | 强 | 0.80 | 积极卖出 |
| 零轴附近死叉 | 中 | 0.70 | 可试探性卖出 |
| 零轴下方死叉 | 弱 | 0.60 | 观察，不急于卖出 |

## MACD背离

### 顶背离 (Top Divergence)

**定义**: 价格创新高，但MACD没有创新高

**判断条件**:
```
价格: 高点1 < 高点2 (创新高)
MACD: 高点1 >= 高点2 (未创新高)
```

**信号强度**:

| 背离周期 | 置信度 | 操作 |
|----------|--------|------|
| 日线顶背离 | 0.75 | 减仓/清仓 |
| 周线顶背离 | 0.85 | 清仓避险 |
| 月线顶背离 | 0.90 | 中期看空 |

### 底背离 (Bottom Divergence)

**定义**: 价格创新低，但MACD没有创新低

**判断条件**:
```
价格: 高点1 > 高点2 (创新低)
MACD: 高点1 <= 高点2 (未创新低)
```

**信号强度**:

| 背离周期 | 置信度 | 操作 |
|----------|--------|------|
| 日线底背离 | 0.70 | 关注，可能反弹 |
| 周线底背离 | 0.80 | 分批建仓 |
| 月线底背离 | 0.85 | 重大底部信号 |

### 多重背离

```yaml
multiple_divergences:
  double_bottom:
    condition: "连续两次底背离"
    confidence: 0.85
    notes: "反转概率极高"
    action: "积极建仓"

  triple_bottom:
    condition: "连续三次底背离"
    confidence: 0.90
    notes: "历史大底信号"
    action: "重仓买入"
```

## MACD柱状图分析

### 红柱与绿柱

| 柱状图 | 含义 | 操作 |
|--------|------|------|
| 红柱增长 | 多头力量增强 | 持有/加仓 |
| 红柱缩短 | 多头力量减弱 | 减仓 |
| 绿柱增长 | 空头力量增强 | 减仓/清仓 |
| 绿柱缩短 | 空头力量减弱 | 关注 |

### 柱状图收缩信号

```python
def macd_histogram_squeeze(df):
    """
    MACD柱状图收缩（红柱变短或绿柱变短）
    可能预示变盘
    """
    signals = []

    for i in range(2, len(df)):
        hist_current = df.iloc[i]['macd_hist']
        hist_prev = df.iloc[i-1]['macd_hist']
        hist_prev2 = df.iloc[i-2]['macd_hist']

        # 绿柱持续缩短（负值绝对值变小）
        if hist_current < 0 and hist_prev < 0 and hist_prev2 < 0:
            if abs(hist_current) < abs(hist_prev) < abs(hist_prev2):
                signals.append({
                    'date': df.iloc[i]['date'],
                    'signal': 'green_hist_shrinking',
                    'action': 'WATCH',
                    'notes': '空头力量减弱，可能反弹'
                })

        # 红柱持续缩短
        if hist_current > 0 and hist_prev > 0 and hist_prev2 > 0:
            if hist_current < hist_prev < hist_prev2:
                signals.append({
                    'date': df.iloc[i]['date'],
                    'signal': 'red_hist_shrinking',
                    'action': 'WATCH',
                    'notes': '多头力量减弱，可能回调'
                })

    return signals
```

## 实战策略

### 策略1: MACD零轴金叉买入

```python
def macd_zero_cross_buy(df):
    """
    MACD零轴附近金叉买入策略
    """
    signals = []

    for i in range(1, len(df)):
        dif = df.iloc[i]['dif']
        dea = df.iloc[i]['dea']
        dif_prev = df.iloc[i-1]['dif']
        dea_prev = df.iloc[i-1]['dea']

        # 金叉： DIF上穿DEA
        golden_cross = dif_prev < dea_prev and dif > dea

        # 零轴附近：|DIF| < 0.5
        near_zero = abs(dif) < 0.5

        if golden_cross and near_zero:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'dif': dif,
                'dea': dea,
                'confidence': 0.75
            })
    return signals
```

### 策略2: MACD底背离买入

```python
def macd_bottom_divergence_buy(df, lookback=30):
    """
    MACD底背离买入策略
    """
    signals = []

    for i in range(lookback, len(df)):
        # 找最近两个低点
        lows = df.iloc[i-lookback:i].nsmallest(2, 'close')
        if len(lows) < 2:
            continue

        low1_date = lows.index[0]
        low2_date = lows.index[1]

        price1 = df.loc[low1_date, 'close']
        price2 = df.loc[low2_date, 'close']

        macd1 = df.loc[low1_date, 'dif']
        macd2 = df.loc[low2_date, 'dif']

        # 底背离：价格创新低，MACD未创新低
        if price2 < price1 and macd2 >= macd1:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'divergence': 'bottom',
                'price_low': price2,
                'macd_low': macd2,
                'confidence': 0.80
            })
    return signals
```

### 策略3: MACD+MA共振

```python
def macd_ma_resonance(df):
    """
    MACD与MA共振策略
    条件：MA金叉 + MACD零轴金叉
    """
    signals = []

    for i in range(20, len(df)):
        # MA金叉
        ma_golden = df.iloc[i-1]['ma5'] < df.iloc[i-1]['ma20'] and \
                    df.iloc[i]['ma5'] > df.iloc[i]['ma20']

        # MACD零轴金叉
        macd_golden = df.iloc[i-1]['dif'] < df.iloc[i-1]['dea'] and \
                      df.iloc[i]['dif'] > df.iloc[i]['dea']

        # DIF在零轴上方
        above_zero = df.iloc[i]['dif'] > 0

        if ma_golden and macd_golden and above_zero:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'STRONG_BUY',
                'signal': '共振买入',
                'confidence': 0.85
            })
    return signals
```

## MACD高级应用

### 多周期共振

```yaml
multi_timeframe_resonance:
  strong_bullish:
    conditions:
      - "日线MACD金叉"
      - "周线MACD红柱放大"
      - "月线DIF在零轴上方"
    confidence: 0.90
    action: "重仓买入"

  moderate_bullish:
    conditions:
      - "日线MACD金叉"
      - "周线MACD零轴金叉"
    confidence: 0.75
    action: "买入持有"

  weak_signal:
    conditions:
      - "日线MACD金叉"
      - "周线MACD在零轴下方"
    confidence: 0.55
    action: "轻仓尝试"
```

### 背离+死叉组合

```python
def divergence_plus_death_cross(df):
    """
    顶背离 + 死叉 = 双重卖出信号
    """
    signals = []

    for i in range(30, len(df)):
        # 顶背离检测
        highs = df.iloc[i-30:i].nlargest(2, 'close')
        if len(highs) >= 2:
            high1 = highs.index[0]
            high2 = highs.index[1]

            price1 = df.loc[high1, 'close']
            price2 = df.loc[high2, 'close']
            macd1 = df.loc[high1, 'dif']
            macd2 = df.loc[high2, 'dif']

            top_divergence = price2 > price1 and macd2 < macd1

            # 死叉检测
            dif = df.iloc[i]['dif']
            dea = df.iloc[i]['dea']
            dif_prev = df.iloc[i-1]['dif']
            dea_prev = df.iloc[i-1]['dea']
            death_cross = dif_prev > dea_prev and dif < dea

            if top_divergence and death_cross:
                signals.append({
                    'date': df.iloc[i]['date'],
                    'action': 'SELL',
                    'signal': '顶背离+死叉',
                    'confidence': 0.85
                })
    return signals
```

## 注意事项

1. **滞后性**: MACD是趋势指标，不适合震荡市
2. **假信号**: 弱势行情中可能出现频繁金叉死叉
3. **参数设置**: 默认参数(12,26,9)适合日线，周线可调整
4. **配合使用**: 建议与RSI、成交量配合确认

## 案例分析

### 宁德时代 (2025年Q1)

| 日期 | DIF | DEA | MACD柱 | 信号 | 操作 |
|------|-----|-----|--------|------|------|
| 01-15 | 2.35 | 1.82 | 1.06 | 零轴金叉 | 买入 |
| 02-10 | 4.21 | 3.15 | 2.12 | 红柱放大 | 持有 |
| 02-28 | 3.85 | 3.52 | 0.66 | 红柱缩短 | 减仓 |
| 03-15 | 2.10 | 3.18 | -2.16 | 死叉 | 清仓 |

**收益**: 买入持有至死叉，收益约25%

---

**最后更新**: 2026-01-09
