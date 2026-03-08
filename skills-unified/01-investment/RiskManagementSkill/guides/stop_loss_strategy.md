# 止损策略指南

## 止损概述

止损是风险控制的核心手段，用于限制单笔交易的最大损失。

### 止损的重要性

```yaml
importance:
  reason_1: "保护本金，避免单笔大亏"
  reason_2: "保持心态，避免深套焦虑"
  reason_3: "释放资金，捕捉更好机会"
  reason_4: "长期生存的关键"
```

## 止损类型

### 1. 技术止损

基于技术分析确定止损位。

#### MA止损

```yaml
ma_stop_loss:
  principle: "股价跌破重要均线时止损"

  conservative: "保守型止损"
    stop_loss: "MA20 - 3%"
    confidence: 0.75
    notes: "跌破20日均线且跌幅超过3%，趋势可能转弱"

  aggressive: "激进型止损"
    stop_loss: "MA60"
    confidence: 0.60
    notes: "跌破60日均线，中期趋势破坏"

  example:
    stock: "600519茅台"
    ma20: 1420
    stop_loss: 1420 * 0.97 = 1377.4
    current_price: 1450
    distance: -5%
```

#### 支撑位止损

```python
def support_stop_loss(df, current_price, padding=0.02):
    """
    基于支撑位设置止损

    参数:
    - df: 包含OHLCV的DataFrame
    - current_price: 当前价格
    - padding: 安全垫 (默认2%)
    """
    # 找最近20日的支撑位（低点）
    recent_lows = df.iloc[-20:]['low'].nsmallest(3, keepall=True)

    # 最低点作为主要支撑
    main_support = recent_lows.min()

    # 设置止损位 = 支撑位 - 安全垫
    stop_loss = main_support * (1 - padding)

    return {
        'stop_loss': stop_loss,
        'support': main_support,
        'padding': f"{padding*100}%",
        'distance': f"{(stop_loss/current_price - 1)*100:.2f}%"
    }
```

### 2. 百分比止损

基于买入成本的固定百分比。

```yaml
percentage_stop_loss:
  tight: "严格止损"
    percentage: "5%"
    use_case: "短线交易、高风险股票"
    notes: "快速止损，适合高频交易"

  moderate: "适中止损"
    percentage: "8%"
    use_case: "中线交易、一般股票"
    notes: "平衡止损，最常用"

  loose: "宽松止损"
    percentage: "12%"
    use_case: "长线投资、优质股票"
    notes: "给股票更多波动空间"

  example:
    buy_price: 100
    stop_loss_8pct: 92
    max_loss_per_share: 8
```

### 3. ATR止损

基于平均真实波动率的动态止损。

```python
def atr_stop_loss(df, atr_period=14, multiplier=2.0):
    """
    ATR动态止损

    参数:
    - df: 包含OHLCV的DataFrame
    - atr_period: ATR周期（默认14日）
    - multiplier: ATR倍数（默认2倍）
    """
    # 计算ATR
    high_low = df['high'] - df['low']
    high_close = abs(df['high'] - df['close'].shift(1))
    low_close = abs(df['low'] - df['close'].shift(1))

    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    atr = tr.rolling(window=atr_period).mean()

    # 止损位 = 最高价 - N倍ATR
    # (假设是买入后的跟踪止损)
    highest_price = df['high'].cummax()
    stop_loss = highest_price - atr * multiplier

    return {
        'stop_loss': stop_loss.iloc[-1],
        'atr': atr.iloc[-1],
        'multiplier': multiplier,
        'type': '动态止损'
    }
```

### 4. 时间止损

持有时限止损，避免资金长期沉淀。

```yaml
time_stop_loss:
  principle: "买入N日内未达预期，强制减仓"

  short_term: "短线止损"
    holding_period: "5个交易日"
    expected_return: "+5%"
    action: "未达预期则止损"

  medium_term: "中线止损"
    holding_period: "20个交易日"
    expected_return: "+15%"
    action: "未达预期则减仓50%"

  long_term: "长线止损"
    holding_period: "60个交易日"
    expected_return: "+30%"
    action: "未达预期则评估是否继续持有"
```

## 止损执行策略

### 策略1: 分级止损

```python
def tiered_stop_loss(buy_price, current_price):
    """
    分级止损：亏损扩大时逐级止损
    """
    pnl_ratio = (current_price - buy_price) / buy_price

    if pnl_ratio <= -0.08:
        return {
            'action': '立即止损',
            'reason': '亏损达8%',
            'urgency': '紧急'
        }
    elif pnl_ratio <= -0.05:
        return {
            'action': '止损50%',
            'reason': '亏损达5%，
            'urgency': '重要'
        }
    elif pnl_ratio <= -0.03:
        return {
            'action': '设置止损观察',
            'reason': '亏损达3%，
            'urgency': '关注'
        }
    else:
        return {
            'action': '继续持有',
            'reason': '亏损在3%以内'
        }
```

### 策略2: 移动止损

```python
def trailing_stop_loss(df, atr_period=14, atr_multiplier=2.0):
    """
    移动止损：随价格上涨而上移止损位
    """
    # 计算ATR
    atr = calculate_atr(df, atr_period)

    # 初始化止损位
    stop_loss = None

    for i in range(len(df)):
        current_price = df.iloc[i]['close']

        if stop_loss is None:
            # 首次设置止损位
            stop_loss = current_price - atr.iloc[i] * atr_multiplier
        else:
            # 随价格上涨上移止损位
            new_stop = current_price - atr.iloc[i] * atr_multiplier
            if new_stop > stop_loss:
                stop_loss = new_stop

    return {
        'current_stop_loss': stop_loss,
        'type': '移动止损',
        'advantage': '锁定利润，同时给波动空间'
    }
```

### 策略3: 盈利保护止损

```python
def profit_protect_stop(buy_price, current_price, max_profit_after=None):
    """
    盈利保护止损：盈利达目标后设置保护性止损

    参数:
    - max_profit_after: 盈利达多少后设置保护止损（默认15%）
    """
    pnl_ratio = (current_price - buy_price) / buy_price

    if max_profit_after is None:
        max_profit_after = 0.15

    if pnl_ratio >= max_profit_after:
        # 盈利达15%后，设置保护止损在保本+5%
        protect_stop = buy_price * 1.05

        return {
            'action': '设置保护止损',
            'stop_loss': protect_stop,
            'reason': f'盈利达{pnl_ratio*100:.1f}%，锁定利润',
            'min_profit': f"{(protect_stop/buy_price - 1)*100:.1f}%"
        }
```

## 止损常见误区

### 误区1: 不设止损

```yaml
no_stop_loss:
  mistake: "相信股票总会涨回来"
  reality: "可能深套数年，错过大量机会"
  example: "48元全仓中石油，现价4元，13年未解套"
  lesson: "必须设置止损，保护本金"
```

### 误区2: 止损位太近

```yaml
too_tight_stop:
  mistake: "设置3%止损，正常波动就被洗出"
  reality: "好股票波动10-15%很正常"
  lesson: "止损位要给合理波动空间，建议8-12%"
```

### 误区3: 移动止损

```yaml
moving_stop_loss_mistake:
  mistake: "亏损时不断下移止损位"
  reality: "止损失去意义"
  correct_approach:
    - "只能上移止损（锁定利润）"
    - "不能下移止损（放大亏损）"
    - "严格执行原止损或认赔"
```

## 止损纪律

### 执行原则

```yaml
execution_principles:
  principle_1:
    name: "果断执行"
    rule: "止损位一到，立即市价卖出"
    notes: "不要幻想会反弹，不要犹豫"

  principle_2:
    name: "不接受例外"
    rule: "没有任何理由可以不执行止损"
    notes: "一次例外可能造成巨额亏损"

  principle_3:
    name: "事后不懊悔"
    rule: "止损后股票上涨也不后悔"
    notes: "保护本金比错过机会更重要"
```

## 案例分析

### 案例1: 及时止损避免更大损失

```json
{
  "case": "及时止损案例",
  "stock": "某题材股",
  "buy_date": "2025-02-01",
  "buy_price": 50,
  "stop_loss": "46 (8%)",
  "actual": {
    "date": "2025-02-10",
    "price": 46.2,
    "action": "立即止损",
    "loss": "-7.6%"
  },
  "subsequent": {
    "low_price": 32,
    "max_decline": "-36%",
    "saved_loss": "28.4%"
  },
  "lesson": "严格执行止损，避免了后续36%的下跌"
}
```

### 案例2: 移动止损的后果

```json
{
  "case": "移动止损惨痛教训",
  "stock": "某ST股",
  "buy_price": 20,
  "initial_stop": 18.4,
  "actual_moves": [
    {"date": "Day 5", "price": 18.6, "action": "下移止损至17", "reason": "应该快到底了"},
    {"date": "Day 10", "price": 17.2, "action": "下移止损至16", "reason": "再等等"},
    {"date": "Day 15", "price": 15.5, "action": "下移止损至14", "reason": "不可能再跌了"},
    {"date": "Day 30", "price": 8.5, "action": "绝望割肉", "loss": "-57.5%"}
  ],
  "lesson": "移动止损导致亏损扩大6倍，必须严格执行初始止损"
}
```

## 止损模板

### 个股止损单模板

```markdown
## 止损单：600519 茅台

| 项目 | 内容 |
|------|------|
| 买入价 | 1450元 |
| 买入日期 | 2025-03-15 |
| 止损类型 | 技术止损 (MA20-3%) |
| 止损价 | 1377元 (MA20=1420, -3%) |
| 当前价 | 1450元 |
| 止损距离 | -5.0% |
| 执行方式 | 跌破1377元立即市价卖出 |
| 备注 | 严格止损，不容例外 |

**执行纪律**:
- [ ] 日度检查是否跌破止损价
- [ ] 跌破立即执行，不犹豫
- [ ] 执行后记录交易日志
```

---

**最后更新**: 2026-01-09
