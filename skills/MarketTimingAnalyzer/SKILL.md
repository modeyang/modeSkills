---
name: MarketTimingAnalyzer
description: 分析A股投资择时能力的专业技能。评估买卖点选择的准确性，计算买入/卖出择时准确率，识别择时模式，提供改进策略。当用户询问"择时能力"、"买卖点选择"、"买入时机"、"卖出时机"等相关主题时使用此技能。
---

# Market Timing Analyzer

## Overview

MarketTimingAnalyzer provides specialized expertise for evaluating market timing capability in A-share stock trading. Calculate buy/sell timing accuracy, identify timing patterns, and provide data-driven improvement strategies.

**Use this skill when:**
- Evaluating accuracy of buy/sell timing decisions
- Analyzing whether entry/exit points were well chosen
- Identifying timing patterns (chasing highs vs. buying on dips)
- Providing timing improvement strategies
- Comparing timing performance across different periods

## Quick Start

To analyze market timing capability, follow this workflow:

1. **Calculate timing accuracy** using the formulas in `references/timing_evaluation_criteria.md`
2. **Identify timing patterns** by analyzing trade timing relative to price action
3. **Provide improvement strategies** based on `references/improvement_strategies.md`

## Core Capabilities

### 1. Calculate Buy Timing Accuracy

**Formula:**
```
Buy Timing Accuracy = (Number of buys where price rose after N days) / Total number of buys × 100%
```

**Evaluation Criteria:**
- Excellent: > 60%
- Good: 50-60%
- Average: 40-50%
- Poor: < 40%

**Analysis Steps:**
1. For each buy trade, check the closing price N days later (default N=10)
2. Count how many trades resulted in higher prices
3. Divide by total buy trades to get accuracy rate
4. Compare against evaluation criteria

**Required Data:**
- Trade history with buy dates and prices
- Historical price data for each stock (N days post-trade)

### 2. Calculate Sell Timing Accuracy

**Formula:**
```
Sell Timing Accuracy = (Number of sells where price fell after N days) / Total number of sells × 100%
```

**Evaluation Criteria:**
- Excellent: > 60%
- Good: 50-60%
- Average: 40-50%
- Poor: < 40%

**Analysis Steps:**
1. For each sell trade, check the closing price N days later (default N=10)
2. Count how many trades resulted in lower prices
3. Divide by total sell trades to get accuracy rate
4. Compare against evaluation criteria

### 3. Identify Timing Patterns

Analyze the timing behavior to classify patterns:

**Pattern 1: Chasing Highs (追涨型)**
- Characteristics: Buying immediately after price rises 3-5%
- Consequence: Poor buy timing accuracy (<40%)
- Improvement: Set "cooling period" before buying

**Pattern 2: Panic Selling (杀跌型)**
- Characteristics: Selling immediately after minor drops
- Consequence: Poor sell timing accuracy, missing rebounds
- Improvement: Set stop-loss based on technical levels, not emotions

**Pattern 3: Dip Buying (回调买入型)**
- Characteristics: Buying after pullbacks to support levels
- Consequence: Good buy timing accuracy (>60%)
- Strength: Better risk-reward ratio

**Pattern 4: Trend Following (趋势跟踪型)**
- Characteristics: Buying after breakout confirmation
- Consequence: Moderate accuracy (50-60%)
- Strength: Consistent with trend-following strategy

### 4. Dimensional Analysis

Analyze timing accuracy across different dimensions:

**By Time Period:**
- Compare buy/sell timing accuracy month-over-month
- Identify if timing skill is improving or deteriorating
- Detect influence of market conditions

**By Market Environment:**
- Bull market: Buy timing accuracy naturally higher
- Bear market: Sell timing accuracy more critical
- Range-bound: Both buy and sell timing matter

**By Holding Period:**
- Short-term (1-5 days): Highly dependent on timing
- Medium-term (5-20 days): Moderately dependent
- Long-term (20+ days): Less timing dependent

**By Stock Type:**
- Large-cap vs. small-cap
- High-volatility vs. low-volatility
- Sector-specific timing differences

### 5. Provide Improvement Strategies

Based on the analysis, recommend specific strategies:

**If Buy Timing is Poor (<40%):**
1. Avoid buying within first 30 minutes of market open (high volatility)
2. Wait for pullbacks to support levels (MA20, MA60)
3. Use limit orders below current price
4. Set minimum pullback percentage (e.g., 2-3% from recent high)
5. Verify with technical indicators (RSI < 40, MACD not overbought)

**If Sell Timing is Poor (<40%):**
1. Implement trailing stop-loss to protect profits
2. Take partial profits at predetermined levels
3. Avoid selling on minor fluctuations (<2%)
4. Set sell rules based on technical breakdowns, not emotions
5. Use position sizing: don't sell entire position at once

**If Overall Timing Needs Improvement:**
1. Focus on market timing first: Trade only when trend is clear
2. Use multi-timeframe analysis (daily + weekly charts)
3. Keep trading journal: Record reasons for each buy/sell
4. Review trades weekly: Identify successful vs. failed timing
5. Reduce trade frequency: Quality over quantity

## Using the Scripts

### Calculate Timing Accuracy

Use the Python script to automate accuracy calculation:

```bash
python3 scripts/calculate_timing_accuracy.py --trades trades.csv --prices prices.csv --days 10
```

**Input format (trades.csv):**
```csv
date,stock_code,action,price,quantity
2025-01-05,600519.SH,buy,1850.00,100
2025-01-10,600519.SH,sell,1890.00,100
```

**Output:**
```json
{
  "buy_timing_accuracy": 0.65,
  "sell_timing_accuracy": 0.55,
  "total_buys": 20,
  "total_sells": 20,
  "buy_accuracy_excellent": 13,
  "sell_accuracy_excellent": 11
}
```

### Pattern Recognition

The script also identifies common timing patterns:

```bash
python3 scripts/calculate_timing_accuracy.py --trades trades.csv --prices prices.csv --analyze-patterns
```

## Example Analysis

**User Query:** "Analyze my buy timing for the past month"

**Analysis Process:**
1. Load trade history for the past month
2. For each buy, check price 10 days later
3. Calculate: 15 out of 20 buys resulted in higher prices
4. Buy timing accuracy = 75% (Excellent)
5. Pattern: Most buys occurred after 2-3% pullbacks to MA20
6. Conclusion: Strong dip-buying pattern, continue current approach

**User Query:** "My sell timing seems poor, help me analyze"

**Analysis Process:**
1. Analyze sell trades: 8 out of 20 sells had lower prices afterward
2. Sell timing accuracy = 40% (Average)
3. Pattern: Most sells triggered by small 2-3% drops
4. Issue: Panic selling on minor pullbacks
5. Recommendation:
   - Implement trailing stop at 5% below highest price
   - Only sell if technical support broken (MA20 or MA60)
   - Take partial profits at +10%, +20%, rest at trend breakdown

## Best Practices

1. **Use consistent time windows**: Default to N=10 days, but adjust based on holding period
2. **Consider slippage**: Account for bid-ask spread in accuracy calculation
3. **Benchmark against market**: Compare timing accuracy with random timing (~50%)
4. **Track improvement**: Monitor accuracy trends over time
5. **Context matters**: A 40% accuracy in choppy market may be acceptable

## Common Pitfalls

- **Overfitting**: Don't optimize too much for past data
- **Small sample size**: Need at least 30 trades for meaningful analysis
- **Ignoring costs**: Timing gains must exceed transaction costs
- **Survivorship bias**: Analyze all trades, not just winners

## Resources

For detailed evaluation criteria and improvement strategies, refer to:

- `references/timing_evaluation_criteria.md` - Detailed calculation methods and evaluation standards
- `references/improvement_strategies.md` - Comprehensive improvement strategies with examples

For automated calculations, use:

- `scripts/calculate_timing_accuracy.py` - Calculate timing accuracy and identify patterns
