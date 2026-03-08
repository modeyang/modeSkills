# Sentiment Indicators Guide

## Overview

Market sentiment indicators measure the psychology and emotions of market participants, providing valuable insights for contrarian trading and market timing. This guide covers the major sentiment indicators, their calculation, interpretation, and practical application.

## Table of Contents

1. [Volatility-Based Indicators](#volatility-based-indicators)
2. [Options Flow Indicators](#options-flow-indicators)
3. [Survey-Based Indicators](#survey-based-indicators)
4. [Flow Indicators](#flow-indicators)
5. [Market Breadth Indicators](#market-breadth-indicators)
6. [Composite Indicators](#composite-indicators)
7. [Interpreting Extremes](#interpreting-extremes)
8. [Combination Strategies](#combination-strategies)

---

## Volatility-Based Indicators

### VIX (CBOE Volatility Index)

**Description**: Measures expected 30-day volatility in S&P 500 options.

**Interpretation**:
- **VIX < 12**: Extreme complacency (potential top)
- **VIX 12-20**: Normal/bullish market environment
- **VIX 20-30**: Elevated concern (correction possible)
- **VIX 30-40**: High fear (capitulation, potential bottom)
- **VIX > 40**: Extreme panic (strong buy signal)

**Calculation**:
```python
def calculate_vix_approximation(spx_options):
    """
    Calculate VIX approximation from SPX options

    Args:
        spx_options: DataFrame with option data

    Returns:
        VIX value
    """
    # Simplified VIX calculation
    # Actual VIX uses complex variance swap methodology

    # Select near-term options (23-37 days to expiry)
    # Calculate weighted average of implied volatilities

    call_iv = spx_options[spx_options['type'] == 'call']['implied_vol']
    put_iv = spx_options[spx_options['type'] == 'put']['implied_vol']

    # Average IV
    avg_iv = (call_iv.mean() + put_iv.mean()) / 2

    # Annualize (assuming daily data)
    vix = avg_iv * 100

    return vix
```

**Trading Signals**:
- **Buy when VIX > 35**: Panic selling, historically good buying opportunity
- **Sell when VIX < 12**: Complacency, potential market top
- **VIX spikes +1σ above 50-day MA**: Short-term fear, relief rally likely

### VIX Futures Term Structure

**Description**: Relationship between VIX futures prices across expiration months.

**Shapes**:
- **Contango**: Front-month < Back-month (normal, bull market)
- **Backwardation**: Front-month > Back-month (stress, bear market)

**Trading Implications**:
- **Switch to backwardation**: Bearish, increased volatility expected
- **Extreme backwardation**: Capitulation, potential reversal
- **Steep contango**: Low volatility regime, sell volatility

```python
def vix_term_structure_signal(vix_futures):
    """
    Generate signal from VIX futures term structure

    Args:
        vix_futures: DataFrame with futures by expiry

    Returns:
        'backwardation', 'contango', or 'flat'
    """
    front_month = vix_futures.iloc[0]['price']
    second_month = vix_futures.iloc[1]['price']

    if front_month > second_month * 1.05:
        return 'backwardation'  # Stress
    elif front_month < second_month * 0.95:
        return 'contango'  # Normal
    else:
        return 'flat'
```

### Volatility Skew

**Description**: Difference in implied volatility between OTM puts and OTM calls.

**Interpretation**:
- **High skew (20-30 points)**: Fear of crash (hedging demand)
- **Low skew (5-10 points)**: Complacency
- **Rising skew**: Increasing crash concerns

```python
def calculate_skew(spx_options, delta=0.10):
    """
    Calculate volatility skew

    Args:
        spx_options: Options data
        delta: Delta level for skew calculation

    Returns:
        Skew value (IV difference)
    """
    # Find OTM puts (0.10 delta)
    otm_puts = spx_options[
        (spx_options['type'] == 'put') &
        (spx_options['delta'].abs() <= delta)
    ]

    # Find OTM calls (0.10 delta)
    otm_calls = spx_options[
        (spx_options['type'] == 'call') &
        (spx_options['delta'].abs() <= delta)
    ]

    put_iv = otm_puts['implied_vol'].mean()
    call_iv = otm_calls['implied_vol'].mean()

    skew = put_iv - call_iv

    return skew
```

---

## Options Flow Indicators

### Put/Call Ratio (PCR)

**Description**: Ratio of put option volume to call option volume.

**Formulas**:
- **Total PCR**: Total put volume / Total call volume
- **Equity PCR**: Equity put volume / Equity call volume (excludes indices)
- **Index PCR**: Index put volume / Index call volume

**Interpretation**:
- **PCR < 0.5**: Extreme bullish (crowded long, bearish signal)
- **PCR 0.5-0.7**: Bullish sentiment
- **PCR 0.7-1.0**: Neutral
- **PCR 1.0-1.3**: Bearish sentiment
- **PCR > 1.3**: Extreme bearish (capitulation, bullish signal)

**Implementation**:
```python
def calculate_put_call_ratio(options_volume):
    """
    Calculate put/call ratio

    Args:
        options_volume: Dict with 'puts' and 'calls' volume

    Returns:
        PCR value
    """
    put_volume = options_volume['puts']
    call_volume = options_volume['calls']

    if call_volume == 0:
        return float('inf')

    pcr = put_volume / call_volume

    return pcr
```

**Trading Signals**:
- **Buy when PCR > 1.3**: Excessive bearishness, contrarian buy
- **Sell when PCR < 0.5**: Excessive bullishness, contrarian sell
- **PCR 10-day MA > 1.0**: Bearish sentiment persists
- **PCR spike >1σ above mean**: Panic, relief rally likely

### Max Pain Theory

**Description**: Price level at which maximum option value expires worthless.

**Theory**: Market manipulators (MMs) drive price to max pain at expiry to minimize their payouts.

**Calculation**:
```python
def calculate_max_pain(option_chain, current_price):
    """
    Calculate max pain price

    Args:
        option_chain: DataFrame with strikes and OI for calls/puts
        current_price: Current underlying price

    Returns:
        Max pain price level
    """
    # For each strike, calculate total option value if price closes there
    strikes = option_chain['strike'].unique()

    max_pain = None
    max_loss = float('inf')

    for strike in strikes:
        # Calculate loss for market makers at this strike
        call_loss = (
            option_chain[option_chain['strike'] == strike]['call_oi'] *
            np.maximum(current_price - strike, 0)
        ).sum()

        put_loss = (
            option_chain[option_chain['strike'] == strike]['put_oi'] *
            np.maximum(strike - current_price, 0)
        ).sum()

        total_loss = call_loss + put_loss

        if total_loss < max_loss:
            max_loss = total_loss
            max_pain = strike

    return max_pain
```

**Trading Use**:
- **Price far below max pain**: Bullish (gravity pull higher)
- **Price far above max pain**: Bearish (gravity pull lower)
- **Approaching expiry**: Price tends toward max pain

### Options Positioning

**Description**: Analysis of open interest and positioning.

**Metrics**:
- **Open Interest (OI)**: Total outstanding contracts
- **OI Changes**: Increasing OI = new positions opening
- **IV Rank**: Current IV relative to 52-week range
- **IV Percentile**: Current IV percentile ranking

**Signals**:
- **High IV Rank (>80)**: Elevated fear, potentially good for selling premium
- **Rising OI + Rising Price**: Strong trend (new money supporting move)
- **Rising OI + Falling Price**: Strong downtrend

---

## Survey-Based Indicators

### AAII Sentiment Survey

**Description**: Weekly survey of individual investor sentiment by American Association of Individual Investors.

**Components**:
- **Bullish %**: Expecting market to rise
- **Bearish %**: Expecting market to fall
- **Neutral %**: No strong opinion

**Historical Ranges**:
- **Bullish**: 20-80% (avg ~38%)
- **Bearish**: 10-60% (avg ~31%)
- **Neutral**: 10-40% (avg ~31%)

**Trading Signals**:
```python
def aaii_signal(bullish_pct, bearish_pct):
    """
    Generate signal from AAII survey

    Args:
        bullish_pct: Percentage bullish
        bearish_pct: Percentage bearish

    Returns:
        Trading signal and strength
    """
    bull_bear_spread = bullish_pct - bearish_pct

    # Extreme bullish (bearish signal)
    if bullish_pct > 60:
        return {
            'signal': 'bearish',
            'strength': 'extreme',
            'reason': f'Extreme bullish ({bullish_pct}%) - contrarian sell'
        }

    # Extreme bearish (bullish signal)
    elif bearish_pct > 50:
        return {
            'signal': 'bullish',
            'strength': 'extreme',
            'reason': f'Extreme bearish ({bearish_pct}%) - contrarian buy'
        }

    # Moderate bullish (warning)
    elif bullish_pct > 50:
        return {
            'signal': 'bearish',
            'strength': 'moderate',
            'reason': f'High bullish ({bullish_pct}%) - caution'
        }

    # Moderate bearish (opportunity)
    elif bearish_pct > 40:
        return {
            'signal': 'bullish',
            'strength': 'moderate',
            'reason': f'Elevated bearish ({bearish_pct}%) - opportunity'
        }

    else:
        return {
            'signal': 'neutral',
            'strength': 'none',
            'reason': 'Sentiment in normal range'
        }
```

### Investor Intelligence

**Description**: Survey of newsletter writers' sentiment.

**Interpretation**:
- **Bullish advisors > 60%**: Bearish contrarian signal
- **Bearish advisors > 50%**: Bullish contrarian signal

**Historical Accuracy**: Contrarian signals have ~70% success rate at extremes.

---

## Flow Indicators

### ETF Flows

**Description**: Daily/weekly fund flows into ETFs.

**Key Metrics**:
- **Total flows**: Inflows vs outflows
- **Category flows**: Sector rotations (e.g., tech to healthcare)
- **Leveraged ETF flows**: Retail speculation indicator

**Interpretation**:
- **Large inflows to bullish ETFs**: Potential crowded long
- **Large inflows to bearish ETFs**: Capitulation (contrarian buy)
- **Rotation to defensive sectors**: Increasing risk aversion

```python
def analyze_etf_flows(etf_flow_data):
    """
    Analyze ETF flows for sentiment clues

    Args:
        etf_flow_data: Dict with ETF flows by category

    Returns:
        Sentiment insights
    """
    insights = {}

    # Bullish vs Bearish ETF flows
    bullish_etfs = ['SPY', 'QQQ', 'IWM', 'VTI']
    bearish_etfs = ['SH', 'SDS', 'TZA', 'SPXU']

    bullish_flow = sum(etf_flow_data.get(etf, 0) for etf in bullish_etfs)
    bearish_flow = sum(etf_flow_data.get(etf, 0) for etf in bearish_etfs)

    if bullish_flow > 0 and bearish_flow > 0:
        flow_ratio = bullish_flow / abs(bearish_flow)
    else:
        flow_ratio = 0

    if flow_ratio > 5:
        insights['sentiment'] = 'extreme_bullish'
        insights['signal'] = 'bearish'  # Contrarian
    elif flow_ratio < 0.2:
        insights['sentiment'] = 'extreme_bearish'
        insights['signal'] = 'bullish'  # Contrarian
    else:
        insights['sentiment'] = 'neutral'
        insights['signal'] = 'neutral'

    return insights
```

### Margin Debt

**Description**: Amount of borrowed money for investing.

**Interpretation**:
- **Rising margin debt**: Increasing leverage (potential fragility)
- **Margin debt / Market cap ratio**: Normalized leverage measure
- **Declining margin debt**: Deleveraging (capitulation)

**Historical Signals**:
- **Margin debt peaks**: Often near market tops
- **Margin debt collapses**: Accompany market bottoms

```python
def margin_debt_signal(margin_debt, market_cap, historical_ma):
    """
    Interpret margin debt levels

    Args:
        margin_debt: Current margin debt
        market_cap: Total market cap
        historical_ma: Historical moving average

    Returns:
        Signal interpretation
    """
    # Normalize by market cap
    leverage_ratio = margin_debt / market_cap

    # Compare to historical average
    deviation = (leverage_ratio - historical_ma) / historical_ma

    if deviation > 0.3:  # 30% above average
        return {
            'signal': 'bearish',
            'strength': 'warning',
            'reason': f'Excessive leverage ({deviation*100:.1f}% above avg)'
        }
    elif deviation < -0.2:  # 20% below average
        return {
            'signal': 'bullish',
            'strength': 'opportunity',
            'reason': f'Deleveraging complete ({deviation*100:.1f}% below avg)'
        }
    else:
        return {
            'signal': 'neutral',
            'strength': 'normal',
            'reason': 'Leverage within normal range'
        }
```

---

## Market Breadth Indicators

### Advance/Decline Ratio

**Description**: Ratio of advancing to declining stocks.

**Calculation**:
```
A/D Ratio = Advancing Stocks / Declining Stocks
```

**Interpretation**:
- **A/D > 2.0**: Strong breadth (bullish)
- **A/D 1.0-2.0**: Healthy bull market
- **A/D < 0.5**: Weak breadth (bearish)
- **A/D < 0.3**: Very weak (panic)

### New Highs / New Lows

**Description**: Number of stocks making new highs vs new lows.

**Interpretation**:
- **NH > 100 and NL < 10**: Strong uptrend
- **NH < 10 and NL > 100**: Strong downtrend
- **Divergence**: Price up but NH/NL weakening = warning

### Arms Index (TRIN)

**Description**: Combines A/D ratio with volume A/D ratio.

**Calculation**:
```
TRIN = (Advancing Issues / Declining Issues) /
       (Advancing Volume / Declining Volume)
```

**Interpretation**:
- **TRIN < 1.0**: Bullish (more volume in advancing stocks)
- **TRIN > 1.0**: Bearish (more volume in declining stocks)
- **TRIN < 0.5**: Extreme bullish (potential short-term top)
- **TRIN > 2.0**: Extreme bearish (capitulation, buy signal)

---

## Composite Indicators

### CNN Fear & Greed Index

**Components** (equal-weighted):
1. **Stock Price Momentum** (S&P 500 vs 125-day MA)
2. **Stock Price Strength** (Advance/Decline ratio)
3. **Stock Price Breadth** (New highs vs new lows)
4. **Put/Call Ratio**
5. **Market Volatility** (VIX)
6. **Safe Haven Demand** (Stocks vs Bonds)
7. **Junk Bond Demand** (Spread to treasuries)

**Scale**: 0 (Extreme Fear) to 100 (Extreme Greed)

**See implementation in main SKILL.md file**

### Other Composite Indices

- **NDR Crowd Sentiment Poll**: Multiple surveys combined
- **Market Vane**: Bullish consensus of advisors
- **Sentix Sentiment Index: European investor sentiment**

---

## Interpreting Extremes

### General Rules

1. **Extreme Fear (0-25)**: Buy signal
   - Capitulation phase
   - Smart money accumulating
   - Historically good entry points

2. **Extreme Greed (75-100)**: Sell/caution signal
   - Euphoria phase
   - Retail fully invested
   - Smart money distributing

3. **Neutral (40-60)**: No signal
   - Sentiment not at extremes
   - Price action dominates

### Timeframe Considerations

- **Short-term extremes** (days to weeks): Good for counter-trend trades
- **Long-term extremes** (months): Major turning points
- **Gradual shifts**: More significant than sudden spikes

### Confirmation Requirements

1. **Multiple indicators align**: Strongest signal
2. **Price confirmation**: Don't fight the trend
3. **Time alignment**: Extremes persist longer than expected

---

## Combination Strategies

### Strategy 1: Multi-Indicator Confluence

```python
def multi_indicator_sentiment_signal(sentiment_data):
    """
    Generate signal when multiple indicators align

    Args:
        sentiment_data: Dict with various sentiment metrics

    Returns:
        Combined signal
    """
    bullish_votes = 0
    bearish_votes = 0

    # Fear & Greed Index
    fg_index = sentiment_data.get('fear_greed_index', 50)
    if fg_index < 25:
        bullish_votes += 2  # Strong weight
    elif fg_index > 75:
        bearish_votes += 2

    # Put/Call Ratio
    pcr = sentiment_data.get('put_call_ratio', 1.0)
    if pcr > 1.3:
        bullish_votes += 1
    elif pcr < 0.5:
        bearish_votes += 1

    # VIX
    vix = sentiment_data.get('vix', 20)
    if vix > 35:
        bullish_votes += 1
    elif vix < 12:
        bearish_votes += 1

    # AAII Survey
    aaii_bull = sentiment_data.get('aaii_bullish', 40)
    if aaii_bull < 25:
        bullish_votes += 1
    elif aaii_bull > 60:
        bearish_votes += 1

    # Determine signal
    net_votes = bullish_votes - bearish_votes

    if net_votes >= 3:
        return 'strong_buy'
    elif net_votes >= 1:
        return 'buy'
    elif net_votes <= -3:
        return 'strong_sell'
    elif net_votes <= -1:
        return 'sell'
    else:
        return 'hold'
```

### Strategy 2: Sentiment Divergence

```python
def detect_sentiment_divergence(price_data, sentiment_data):
    """
    Detect divergences between price and sentiment

    Args:
        price_data: Price history
        sentiment_data: Sentiment history

    Returns:
        Divergence signals
    """
    # Calculate trends
    price_trend = calculate_trend(price_data['close'])  # 'up' or 'down'
    sentiment_trend = calculate_trend(sentiment_data['index'])

    # Bullish divergence: Price down, sentiment improving
    if price_trend == 'down' and sentiment_trend == 'up':
        return {
            'signal': 'bullish_divergence',
            'strength': 'moderate',
            'description': 'Price declining but sentiment improving - potential reversal'
        }

    # Bearish divergence: Price up, sentiment deteriorating
    elif price_trend == 'up' and sentiment_trend == 'down':
        return {
            'signal': 'bearish_divergence',
            'strength': 'moderate',
            'description': 'Price rising but sentiment worsening - potential reversal'
        }

    return {'signal': None}
```

### Strategy 3: Regime-Based Sentiment

```python
def regime_based_sentiment(market_regime, sentiment_data):
    """
    Adjust interpretation based on market regime

    Args:
        market_regime: 'bull', 'bear', or 'sideways'
        sentiment_data: Current sentiment metrics

    Returns:
        Regime-adjusted signal
    """
    fg_index = sentiment_data.get('fear_greed_index', 50)

    # In bull markets, greed is less concerning
    if market_regime == 'bull':
        if fg_index > 85:  # Only at extreme greed
            return 'reduce_exposure'
        elif fg_index < 30:  # Even moderate fear is bullish
            return 'increase_exposure'
        else:
            return 'hold'

    # In bear markets, fear is expected
    elif market_regime == 'bear':
        if fg_index < 15:  # Extreme fear = strong buy
            return 'strong_buy'
        elif fg_index > 60:  # Any greed is suspicious
            return 'sell'
        else:
            return 'hold'

    # Sideways markets: sentiment more important
    else:
        if fg_index < 25:
            return 'buy'
        elif fg_index > 75:
            return 'sell'
        else:
            return 'hold'
```

---

## Best Practices

### 1. Multiple Timeframes
- Check sentiment across daily, weekly, monthly
- Longer-term extremes more significant
- Short-term spikes less reliable

### 2. Confirmation
- Don't trade on sentiment alone
- Wait for price confirmation
- Combine with technical analysis

### 3. Patience
- Sentiment can stay extreme longer than you expect
- Don't fade the trend prematurely
- Use position sizing to manage duration risk

### 4. Data Quality
- Use reputable sources
- Understand data delays
- Account for revisions

### 5. Context
- Sentiment works differently in different regimes
- Adjust thresholds for bull vs bear markets
- Consider fundamental backdrop

---

## References & Further Reading

- Sibley, S. (2022). "The Sentiment Edge". Wiley.
- Hulbert, M. (2019). "MarketWatch's Guide to Sentiment Indicators".
- Dorsey, D. (2018). "Contrarian Investment Strategies: The Psychological Edge".
- CNN Business: "Fear & Greed Index Methodology"
- CBOE: "VIX White Paper"
