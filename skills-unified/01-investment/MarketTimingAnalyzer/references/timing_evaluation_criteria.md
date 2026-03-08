# Timing Evaluation Criteria

## Buy Timing Accuracy Calculation

### Definition

Buy timing accuracy measures how well an investor selects entry points. A high accuracy indicates the investor tends to buy before prices rise.

### Formula

```
Buy Timing Accuracy = (Count of buys with higher price after N days) / (Total buy trades) × 100%
```

### Calculation Steps

1. For each buy trade recorded at date `T` with price `P_buy`:
   - Find the closing price `P_future` at date `T + N` days
   - If `P_future > P_buy`, count as successful buy timing

2. Sum all successful buy timing instances

3. Divide by total number of buy trades

4. Multiply by 100 to get percentage

### Example

**Trade Data:**
```
Date        Stock   Action  Price    Price after 10 days
2025-01-05  600519  buy     1850.00  1890.00 ✓ (higher)
2025-01-08  000858  buy     125.50   123.80 ✗ (lower)
2025-01-12  600036  buy     42.30    43.15 ✓ (higher)
2025-01-15  002415  buy     198.00   205.50 ✓ (higher)
2025-01-20  600276  buy     35.80    34.90 ✗ (lower)
```

**Calculation:**
- Successful buys: 3 out of 5
- Buy timing accuracy: 3/5 = 60%
- Rating: Good (50-60%)

### Evaluation Standards

| Rating    | Accuracy Range | Description                          |
|-----------|----------------|--------------------------------------|
| Excellent | > 60%          | Consistently buys before rises       |
| Good      | 50-60%         | Generally good entry selection       |
| Average   | 40-50%         | Mixed timing, room for improvement   |
| Poor      | < 40%          | Often buys before price declines     |

### Contextual Factors

**Market Environment Impact:**
- Bull market: Naturally higher buy accuracy (prices trend up)
- Bear market: Lower buy accuracy expected (prices trend down)
- Range-bound: 50% accuracy is neutral (random expectation)

**Holding Period Impact:**
- Short-term (1-5 days): More difficult, >55% is excellent
- Medium-term (5-20 days): Moderate, >60% is excellent
- Long-term (20+ days): Easier, >65% is excellent

---

## Sell Timing Accuracy Calculation

### Definition

Sell timing accuracy measures how well an investor selects exit points. A high accuracy indicates the investor tends to sell before prices decline.

### Formula

```
Sell Timing Accuracy = (Count of sells with lower price after N days) / (Total sell trades) × 100%
```

### Calculation Steps

1. For each sell trade recorded at date `T` with price `P_sell`:
   - Find the closing price `P_future` at date `T + N` days
   - If `P_future < P_sell`, count as successful sell timing

2. Sum all successful sell timing instances

3. Divide by total number of sell trades

4. Multiply by 100 to get percentage

### Example

**Trade Data:**
```
Date        Stock   Action  Price    Price after 10 days
2025-01-05  600519  sell    1890.00  1850.00 ✓ (lower)
2025-01-08  000858  sell    123.80   128.50 ✗ (higher)
2025-01-12  600036  sell    43.15    42.80 ✓ (lower)
2025-01-15  002415  sell    205.50   210.00 ✗ (higher)
2025-01-20  600276  sell    34.90    33.50 ✓ (lower)
```

**Calculation:**
- Successful sells: 3 out of 5
- Sell timing accuracy: 3/5 = 60%
- Rating: Good (50-60%)

### Evaluation Standards

| Rating    | Accuracy Range | Description                          |
|-----------|----------------|--------------------------------------|
| Excellent | > 60%          | Consistently sells before drops      |
| Good      | 50-60%         | Generally good exit selection        |
| Average   | 40-50%         | Mixed timing, room for improvement   |
| Poor      | < 40%          | Often sells before price rises       |

### Contextual Factors

**Profit-Taking vs. Stop-Loss:**
- Profit-taking sells: Expected to have lower accuracy (selling high)
- Stop-loss sells: Expected to have higher accuracy (avoiding further losses)

**Market Environment Impact:**
- Bull market: Lower sell accuracy expected (missing continued gains)
- Bear market: Higher sell accuracy (avoiding larger losses)
- Range-bound: 50% accuracy is neutral

---

## Combined Timing Score

### Overall Timing Rating

Calculate combined score to assess overall timing capability:

```
Combined Timing Score = (Buy Accuracy + Sell Accuracy) / 2
```

### Rating Matrix

| Buy Rating | Sell Rating | Combined Rating | Overall Assessment       |
|------------|-------------|-----------------|--------------------------|
| Excellent  | Excellent   | Excellent       | Exceptional timing skill |
| Good       | Good        | Good            | Above-average timing     |
| Average    | Average     | Average         | Moderate timing skill    |
| Poor       | Poor        | Poor            | Timing needs improvement |
| Excellent  | Poor        | Average         | Asymmetric skill         |
| Poor       | Excellent   | Average         | Asymmetric skill         |

### Asymmetric Skill Analysis

**Good Buy / Poor Sell (>60% / <40%):**
- Strength: Good at finding entry points
- Weakness: Exit too early (missing gains) or too late (giving back profits)
- Focus: Implement profit-taking strategies, trailing stops

**Poor Buy / Good Sell (<40% / >60%):**
- Strength: Good at protecting capital, cutting losses
- Weakness: Entry points poorly chosen
- Focus: Improve entry timing, wait for better setups

---

## Time Window Selection

### Recommended N Values

| Holding Period Style | Recommended N | Rationale                           |
|----------------------|---------------|-------------------------------------|
| Day trading          | 1-3 days      | Very short-term focus               |
| Swing trading        | 5-10 days     | Standard swing cycle                |
| Position trading     | 10-20 days    | Medium-term trend validation        |
| Long-term investing  | 20-60 days    | Long-term trend confirmation        |

### Default Recommendation

Use **N=10 days** for general analysis because:
- Captures short-to-medium term price movement
- Balances signal-to-noise ratio
- Standard period for technical analysis validation

---

## Statistical Significance

### Minimum Sample Size

- **Minimum reliable analysis**: 30 trades total
- **Good reliability**: 50+ trades
- **High reliability**: 100+ trades

### Confidence Interval

For buy timing accuracy with sample size `n` and accuracy `p`:

```
Margin of Error ≈ 1.96 × sqrt(p(1-p)/n)
```

**Example:** 60% accuracy with 50 trades
- Margin of error ≈ 1.96 × sqrt(0.6×0.4/50) ≈ 13.5%
- True accuracy: 60% ± 13.5% (46.5% - 73.5%)

### Interpretation

With small sample sizes (<30 trades):
- Treat accuracy as approximate indicator
- Focus on pattern identification rather than precise numbers
- Accumulate more trades before making significant strategy changes
