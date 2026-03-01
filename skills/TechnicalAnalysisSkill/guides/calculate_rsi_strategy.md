# RSI策略指南

## RSI基本概念

RSI (Relative Strength Index) - 相对强弱指数，用于判断股票的超买超卖状态。

### 计算公式

```
RSI = 100 - (100 / (1 + RS))

其中 RS = N日内上涨幅度平均值 / N日内下跌幅度平均值
```

### 常用参数

| 参数 | 周期 | 用途 |
|------|------|------|
| RSI(6) | 6日 | 短期灵敏度高，信号频繁 |
| RSI(14) | 14日 | 标准周期，最常用 |
| RSI(24) | 24日 | 长期趋势判断 |

## RSI判断标准

### 超买超卖判断

| RSI值 | 状态 | 操作建议 |
|-------|------|----------|
| RSI > 70 | 超买 | 考虑止盈，警惕回调 |
| 50 < RSI < 70 | 中性偏强 | 持有，关注前高 |
| 40 < RSI < 60 | 中性区域 | 观望或持有 |
| 30 < RSI < 50 | 中性偏弱 | 关注支撑 |
| RSI < 30 | 超卖 | 考虑买入，警惕阴跌 |

### 分级信号

```yaml
strong_bullish:
  condition: "RSI < 30"
  confidence: 0.75
  action: "STRONG_BUY"
  notes: "短期超卖，可能出现反弹"

bullish:
  condition: "30 <= RSI < 50"
  confidence: 0.60
  action: "BUY"
  notes: "偏弱区域，关注支撑位"

neutral:
  condition: "50 <= RSI <= 70"
  confidence: 0.50
  action: "HOLD"
  notes: "中性区域，等待明确信号"

bearish:
  condition: "70 < RSI <= 85"
  confidence: 0.60
  action: "REDUCE/TakeProfit"
  notes: "偏强区域，考虑减仓"

strong_bearish:
  condition: "RSI > 85"
  confidence: 0.75
  action: "SELL"
  notes: "严重超买，短期风险大"
```

## RSI背离

### 顶背离

**信号**: 价格创新高，但RSI未能创新高

**判断**:
```
价格: 高点1 (100元) → 高点2 (110元) [创新高]
RSI:  高点1 (75) → 高点2 (68) [未创新高]
```

**含义**: 上涨动能减弱，可能转跌

### 底背离

**信号**: 价格创新低，但RSI未创新低

**判断**:
```
价格: 低点1 (80元) → 低点2 (70元) [创新低]
RSI:  低点1 (25) → 低点2 (32) [未创新低]
```

**含义**: 下跌动能减弱，可能反弹

## 实战应用

### 策略1: RSI超卖买入法

```python
def rsi_oversold_buy(df, period=14, oversold=30):
    """
    RSI超卖买入策略
    条件: RSI < oversold 且 阳线收盘
    """
    signals = []
    for i in range(len(df)):
        rsi = df.iloc[i]['rsi']
        is_bullish = df.iloc[i]['close'] > df.iloc[i]['open']

        if rsi < oversold and is_bullish:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'rsi': rsi,
                'confidence': 0.65
            })
    return signals
```

### 策略2: RSI顶背离卖出法

```python
def rsi_divergence_sell(df, lookback=20):
    """
    RSI顶背离卖出策略
    """
    signals = []
    for i in range(lookback, len(df)):
        # 找最近两个高点
        recent_highs = df.iloc[i-lookback:i].nlargest(2, 'close')

        if len(recent_highs) >= 2:
            high1_idx = recent_highs.index[0]
            high2_idx = recent_highs.index[1]

            price1 = df.loc[high1_idx, 'close']
            price2 = df.loc[high2_idx, 'close']
            rsi1 = df.loc[high1_idx, 'rsi']
            rsi2 = df.loc[high2_idx, 'rsi']

            # 顶背离判断
            if price2 > price1 and rsi2 < rsi1:
                signals.append({
                    'date': df.iloc[i]['date'],
                    'action': 'SELL/DIVIDEND',
                    'divergence': 'top',
                    'rsi': rsi2,
                    'confidence': 0.70
                })
    return signals
```

### 策略3: RSI+价格确认

```python
def rsi_price_confirm(df, period=14):
    """
    RSI + 价格位置确认
    只在价格处于相对低位时买入超卖信号
    """
    signals = []
    for i in range(period, len(df)):
        rsi = df.iloc[i]['rsi']
        current_price = df.iloc[i]['close']
        period_low = df.iloc[i-period:i]['close'].min()

        # 价格处于20日低点区域
        price_position = (current_price - period_low) / \
                         (df.iloc[i-period:i]['close'].max() - period_low)

        if rsi < 30 and price_position < 0.3:
            signals.append({
                'date': df.iloc[i]['date'],
                'action': 'BUY',
                'rsi': rsi,
                'price_position': price_position,
                'confidence': 0.75
            })
    return signals
```

## 注意事项

1. **震荡市更有效**: RSI在震荡市中信号更准确
2. **单边市需谨慎**: 强势单边行情中RSI可能长时间超买/超卖
3. **结合其他指标**: 建议与MA、成交量配合使用
4. **设置止损**: 即使RSI显示超卖，也可能继续下跌

## 案例分析

### 贵州茅台 (2025-03)

| 日期 | RSI(14) | 价格 | 信号 | 后续表现 |
|------|---------|------|------|----------|
| 03-10 | 68.5 | 1,420 | 持有 | +2.1% |
| 03-15 | 72.3 | 1,445 | 减仓 | -1.2% |
| 03-20 | 65.2 | 1,428 | 持有 | +0.8% |

**分析**: RSI在72时提示减仓，避免了后续回调

---

**最后更新**: 2026-01-09
