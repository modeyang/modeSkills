# MA策略指南

## MA基本概念

MA (Moving Average) - 移动平均线，通过计算一定周期内的价格平均值来判断趋势。

### 常用MA周期

| 周期 | 名称 | 用途 |
|------|------|------|
| MA5 | 周均线 | 短期趋势，敏感度高 |
| MA10 | 双周均线 | 短线交易参考 |
| MA20 | 月均线 | 中期趋势标准 |
| MA60 | 季均线 | 长期趋势判断 |
| MA120 | 半年线 | 牛熊分界线 |

### 计算公式

```
MA(N) = (C1 + C2 + ... + CN) / N

其中 C = 收盘价，N = 周期数
```

## MA信号判断

### 金叉 (Golden Cross)

**定义**: 短期MA上穿长期MA

**信号强度**:

| 短期MA | 长期MA | 信号强度 | 置信度 |
|--------|--------|----------|--------|
| MA5 | MA10 | 短期金叉 | 0.60 |
| MA5 | MA20 | 中期金叉 | 0.70 |
| MA10 | MA20 | 标准金叉 | 0.75 |
| MA20 | MA60 | 长期金叉 | 0.80 |
| MA60 | MA120 | 牛熊金叉 | 0.85 |

**操作建议**:
```yaml
golden_cross_signals:
  - condition: "MA5上穿MA10 + 价格站上MA20"
    action: "BUY"
    confidence: 0.70
    notes: "短期反弹，可小仓位参与"

  - condition: "MA10上穿MA20 + 成交量放大"
    action: "BUY"
    confidence: 0.75
    notes: "中期趋势转强，可加仓"

  - condition: "MA20上穿MA60 + 大盘配合"
    action: "STRONG_BUY"
    confidence: 0.80
    notes: "中期多头格局，建议积极参与"
```

### 死叉 (Death Cross)

**定义**: 短期MA下穿长期MA

**信号强度**:

| 短期MA | 长期MA | 信号强度 | 置信度 |
|--------|--------|----------|--------|
| MA5 | MA10 | 短期死叉 | 0.60 |
| MA5 | MA20 | 中期死叉 | 0.70 |
| MA10 | MA20 | 标准死叉 | 0.75 |
| MA20 | MA60 | 长期死叉 | 0.80 |
| MA60 | MA120 | 牛熊死叉 | 0.85 |

**操作建议**:
```yaml
death_cross_signals:
  - condition: "MA5下穿MA10 + 价格跌破MA20"
    action: "SELL/REDUCE"
    confidence: 0.70
    notes: "短期转弱，建议减仓"

  - condition: "MA20下穿MA60 + 成交量放大"
    action: "SELL"
    confidence: 0.80
    notes: "中期转熊，清仓避险"
```

## 多周期均线系统

### 均线多头排列

**定义**: 短期 > 中期 > 长期均线，且方向向上

**判断条件**:
```python
def is_ma_bullish(df):
    ma5 = df['ma5'].iloc[-1]
    ma10 = df['ma10'].iloc[-1]
    ma20 = df['ma20'].iloc[-1]
    ma60 = df['ma60'].iloc[-1]

    return (
        ma5 > ma10 > ma20 > ma60 and
        df['ma5'].iloc[-1] > df['ma5'].iloc[-2] > df['ma5'].iloc[-3]
    )
```

**信号解读**:
| 状态 | 条件 | 操作 |
|------|------|------|
| 多头排列 | 5>10>20>60，全部向上 | 持有，加仓 |
| 短期回调 | 5<10<20<60，整体向上 | 回调后买入 |
| 空头排列 | 5<10<20<60，全部向下 | 清仓避险 |

### 均线空头排列

**定义**: 短期 < 中期 < 长期均线，且方向向下

**操作**: 坚决回避，不要抄底

## 均线支撑与压力

### 支撑位判断

```yaml
support_levels:
  - level: "MA20支撑"
    condition: "股价回调至MA20附近"
    action: "观察是否撑住"
    confidence: 0.65

  - level: "MA60支撑"
    condition: "股价回调至MA60附近"
    action: "重要支撑，可买入"
    confidence: 0.70

  - level: "MA120支撑"
    condition: "股价回调至MA120附近"
    action: "强支撑区域"
    confidence: 0.75
```

### 压力位判断

```yaml
resistance_levels:
  - level: "MA20压力"
    condition: "股价反弹至MA20附近"
    action: "观察能否突破"
    confidence: 0.65

  - level: "MA60压力"
    condition: "股价反弹至MA60附近"
    action: "重要压力，减仓"
    confidence: 0.70

  - level: "前期高点"
    condition: "股价接近前高"
    action: "可能受阻回落"
    confidence: 0.75
```

## 实战策略

### 策略1: 均线突破买入

```python
def ma_breakout_buy(df, short_period=5, long_period=20):
    """
    均线突破买入策略
    条件: 收盘价突破MA20 + 成交量放大
    """
    signals = []

    for i in range(long_period, len(df)):
        # 今日收盘价突破MA20
        price_breakout = df.iloc[i]['close'] > df.iloc[i]['ma20']

        # 成交量放大 (今日量>5日均量)
        volume_surge = df.iloc[i]['volume'] > df.iloc[i]['volume_ma5']

        # 短期MA在长期MA上方
        ma_bullish = df.iloc[i]['ma5'] > df.iloc[i]['ma20']

        if price_breakout and volume_surge and ma_bullish:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'price': df.iloc[i]['close'],
                'ma20': df.iloc[i]['ma20'],
                'confidence': 0.75
            })
    return signals
```

### 策略2: 均线回踩买入

```python
def ma_retest_buy(df, period=20, tolerance=0.02):
    """
    均线回踩买入策略
    条件: 股价回踩MA20后反弹
    """
    signals = []

    for i in range(1, len(df)):
        prev_close = df.iloc[i-1]['close']
        curr_close = df.iloc[i]['close']
        ma20 = df.iloc[i]['ma20']

        # 昨日收盘价在MA20上方
        above_ma_yesterday = prev_close > ma20

        # 今日收盘价在MA20附近 (±2%)
        near_ma_today = abs(curr_close - ma20) / ma20 <= tolerance

        # 今日下影线 (探底回升)
        is_hammer = df.iloc[i]['low'] < ma20 and df.iloc[i]['close'] > ma20

        if above_ma_yesterday and near_ma_today and is_hammer:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'entry_price': df.iloc[i]['close'],
                'stop_loss': ma20 * 0.98,
                'confidence': 0.70
            })
    return signals
```

### 策略3: 均线死叉止损

```python
def ma_death_cross_stop(df, short_period=5, long_period=20):
    """
    均线死叉止损策略
    """
    signals = []

    for i in range(1, len(df)):
        prev_short = df.iloc[i-1]['ma5']
        curr_short = df.iloc[i]['ma5']
        curr_long = df.iloc[i]['ma20']

        # MA5下穿MA20
        death_cross = prev_short > curr_long and curr_short < curr_long

        if death_cross:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'SELL/STOP',
                'price': df.iloc[i]['close'],
                'reason': 'MA5下穿MA20',
                'confidence': 0.75
            })
    return signals
```

## 均线系统组合

### 推荐配置

| 市场环境 | 均线组合 | 操作策略 |
|----------|----------|----------|
| 强势牛市 | 5/10/20日 | 顺势持有，跌破MA5止损 |
| 震荡市 | 20/60日 | 区间操作，MA20买卖 |
| 弱势熊市 | 60/120日 | 持币观望，突破MA60再入场 |

### 验证方法

```yaml
ma_system_validation:
  multiple_timeframes:
    - timeframe: "日线"
      ma: "5/10/20"
      purpose: "短期趋势判断"

    - timeframe: "周线"
      ma: "10/20/60"
      purpose: "中期趋势判断"

    - timeframe: "月线"
      ma: "20/60/120"
      purpose: "长期趋势判断"
```

## 注意事项

1. **滞后性**: MA是滞后指标，不会提示最高点和最低点
2. **假信号**: 震荡市中可能出现频繁金叉死叉
3. **参数选择**: 根据个股特性选择合适的周期
4. **配合使用**: 建议与RSI、成交量配合确认

## 案例分析

### 平安银行 (2025年Q1)

| 日期 | MA5 | MA20 | MA60 | 信号 | 操作 |
|------|-----|------|------|------|------|
| 01-10 | 10.85 | 10.78 | 10.65 | MA5上穿MA20 | 买入 |
| 02-15 | 11.25 | 11.15 | 10.95 | 多头排列 | 持有 |
| 03-05 | 11.18 | 11.22 | 11.05 | MA5下穿MA20 | 减仓 |
| 03-20 | 10.95 | 11.10 | 11.02 | 反弹MA20 | 观察 |

**收益**: 买入持有至多头排列结束，收益约3-4%

---

**最后更新**: 2026-01-09
