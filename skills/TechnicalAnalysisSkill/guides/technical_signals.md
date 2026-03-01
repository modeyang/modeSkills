# 综合技术信号指南

## 信号系统概述

将RSI、MA、MACD等多个指标综合判断，生成明确的交易信号。

## 信号分类

### 五级信号体系

| 信号等级 | 含义 | 操作建议 | 置信度 |
|----------|------|----------|--------|
| **STRONG_BUY** | 强烈买入 | 重仓积极参与 | 0.85+ |
| **BUY** | 买入 | 正常仓位买入 | 0.70-0.85 |
| **HOLD** | 持有 | 持股观望 | 0.50-0.70 |
| **REDUCE/TakeProfit** | 减仓/止盈 | 分批卖出 | 0.70-0.85 |
| **SELL** | 卖出 | 清仓避险 | 0.85+ |

## 信号判断矩阵

### 强势买入信号 (STRONG_BUY)

**条件** (满足3项以上):

```yaml
strong_buy_conditions:
  trend:
    - "MA5 > MA10 > MA20 > MA60 (多头排列)"
    - "价格站上所有均线"
    - "MA20上穿MA60 (中期金叉)"

  momentum:
    - "RSI < 70 (未超买)"
    - "MACD DIF > 0 (零轴上方)"
    - "MACD红柱持续放大"

  volume:
    - "成交量放大 > 5日均量"
    - "量价配合良好"

  example_combination:
    - "MA多头排列 + RSI 50-70 + MACD零轴金叉"
    - "MA金叉 + MACD零轴金叉 + 成交量放大"
    - "RSI底背离 + MACD底背离 + MA金叉"
```

### 买入信号 (BUY)

**条件** (满足2项以上):

```yaml
buy_conditions:
  trend:
    - "MA5 > MA20 (短期均线在长期均线上方)"
    - "价格站上MA20"

  momentum:
    - "RSI < 70"
    - "MACD DIF 与 DEA 金叉"

  technical:
    - "MA金叉"
    - "MACD零轴附近金叉"
```

### 持有信号 (HOLD)

**条件**:

```yaml
hold_conditions:
  neutral:
    - "RSI在50-70之间"
    - "价格在MA5-MA20区间震荡"
    - "MACD在零轴附近震荡"

  uncertain:
    - "多空信号并存"
    - "需要等待更明确信号"
```

### 减仓/止盈信号 (REDUCE)

**条件** (满足2项以上):

```yaml
reduce_conditions:
  overbought:
    - "RSI > 70"
    - "RSI顶背离"

  weakness:
    - "MA死叉"
    - "MACD死叉"
    - "价格跌破MA20"

  profit_taking:
    - "盈利超过15%"
    - "接近重要压力位"
```

### 卖出信号 (SELL)

**条件** (满足2项以上):

```yaml
sell_conditions:
  strong_bearish:
    - "MA空头排列 (MA5 < MA10 < MA20 < MA60)"
    - "价格跌破所有均线"
    - "MA20下穿MA60 (中期死叉)"

  momentum:
    - "RSI > 85 (严重超买)"
    - "RSI顶背离"
    - "MACD DIF < 0 (零轴下方)"
    - "MACD绿柱持续放大"

  volume:
    - "放量下跌"
    - "量价背离 (价格跌，量放大)"

  example_combination:
    - "MA空头排列 + RSI顶背离 + MACD死叉"
    - "跌破MA60 + MACD零轴死叉 + 放量下跌"
```

## 信号组合规则

### 指标权重

| 指标 | 权重 | 说明 |
|------|------|------|
| MA趋势 | 35% | 趋势是核心 |
| MACD | 30% | 确认趋势强度 |
| RSI | 20% | 判断超买超卖 |
| 成交量 | 15% | 验证信号可靠性 |

### 分数计算

```python
def calculate_signal_score(df):
    """
    计算综合信号分数 (0-100)
    """
    score = 0

    # MA趋势 (0-35分)
    if df['ma5'] > df['ma10'] > df['ma20'] > df['ma60']:
        score += 35  # 完美多头
    elif df['ma5'] > df['ma20']:
        score += 25  # 短期偏多
    elif df['ma5'] < df['ma20']:
        score += 10  # 短期偏空
    else:
        score += 15  # 震荡

    # MACD (0-30分)
    if df['dif'] > df['dea'] and df['dif'] > 0:
        score += 30  # 强势多头
    elif df['dif'] > df['dea']:
        score += 20  # 偏多
    elif df['dif'] < df['dea'] and df['dif'] < 0:
        score += 5   # 强势空头
    else:
        score += 12  # 偏空

    # RSI (0-20分)
    rsi = df['rsi']
    if 40 <= rsi <= 60:
        score += 20  # 中性，最稳定
    elif 30 <= rsi < 40:
        score += 15  # 偏弱，可能反弹
    elif 60 < rsi <= 70:
        score += 15  # 偏强，可能回调
    elif rsi < 30:
        score += 10  # 超卖
    else:
        score += 5   # 超买

    # 成交量 (0-15分)
    if df['volume'] > df['volume_ma5'] * 1.5:
        score += 15  # 放量，信号可靠
    elif df['volume'] > df['volume_ma5']:
        score += 10  # 温和放量
    else:
        score += 5   # 缩量，信号存疑

    return score
```

### 信号阈值

```yaml
signal_thresholds:
  STRONG_BUY:
    min_score: 85
    max_score: 100
    action: "重仓买入"
    color: "green"

  BUY:
    min_score: 70
    max_score: 84
    action: "买入"
    color: "blue"

  HOLD:
    min_score: 50
    max_score: 69
    action: "持有"
    color: "yellow"

  REDUCE:
    min_score: 35
    max_score: 49
    action: "减仓"
    color: "orange"

  SELL:
    min_score: 0
    max_score: 34
    action: "卖出"
    color: "red"
```

## 实战案例

### 案例1: 强势买入

**贵州茅台 (2025-02-15)**

| 指标 | 数值 | 得分 |
|------|------|------|
| MA | 5>10>20>60多头排列 | 35 |
| MACD | DIF>DEA>0 | 30 |
| RSI | 62 | 15 |
| 成交量 | 放量1.8倍 | 15 |
| **总分** | | **95** |

**信号**: STRONG_BUY (95分)
**操作**: 重仓买入
**后续**: 持有2周，收益+12%

### 案例2: 减仓信号

**平安银行 (2025-03-10)**

| 指标 | 数值 | 得分 |
|------|------|------|
| MA | MA5下穿MA20 | 10 |
| MACD | DIF<DEA，但>0 | 12 |
| RSI | 68 | 15 |
| 成交量 | 缩量 | 5 |
| **总分** | | **42** |

**信号**: REDUCE (42分)
**操作**: 减仓50%
**后续**: 后续下跌8%，成功避险

### 案例3: 卖出信号

**某题材股 (2025-03-20)**

| 指标 | 数值 | 得分 |
|------|------|------|
| MA | 空头排列 | 5 |
| MACD | DIF<DEA<0 | 5 |
| RSI | 78 | 5 |
| 成交量 | 放量下跌 | 8 |
| **总分** | | **23** |

**信号**: SELL (23分)
**操作**: 清仓
**后续**: 连续跌停，避免更大损失

## 信号输出格式

```json
{
  "signal": "BUY",
  "score": 78,
  "components": {
    "ma": {
      "status": "bullish",
      "score": 25,
      "details": "MA5>MA20，价格站上MA20"
    },
    "macd": {
      "status": "bullish",
      "score": 20,
      "details": "DIF>DEA，零轴上方"
    },
    "rsi": {
      "status": "neutral",
      "score": 20,
      "details": "RSI=55，中性区域"
    },
    "volume": {
      "status": "normal",
      "score": 13,
      "details": "量能温和放大"
    }
  },
  "recommendation": {
    "action": "BUY",
    "position": "30%",
    "stop_loss": "MA20-2%",
    "take_profit": "15%"
  },
  "confidence": 0.78,
  "timestamp": "2025-03-15 15:00:00"
}
```

## 注意事项

1. **信号不是圣杯**: 任何信号都有失败的可能
2. **结合仓位**: 根据信号强度调整仓位大小
3. **设置止损**: 严格止损是长期生存的关键
4. **持续复盘**: 定期评估信号系统的有效性

---

**最后更新**: 2026-01-09
