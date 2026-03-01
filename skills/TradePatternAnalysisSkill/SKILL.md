# Trade Pattern Analysis Skill

## Trigger
Invoke this skill when the user asks about:
- Trade pattern recognition
- Technical chart patterns
- Candlestick patterns
- Chart pattern analysis
- Head and shoulders, double top/bottom
- Triangle, wedge, flag patterns
- Volume patterns
- Breakout patterns
- "技术形态分析"
- "K线形态"
- "图表形态"

## Overview

This skill provides comprehensive trade pattern recognition and analysis capabilities. It identifies classical chart patterns, candlestick formations, volume patterns, and breakout signals to support trading decisions across equities, forex, and crypto markets.

## Core Capabilities

### 1. Chart Pattern Recognition
- **Reversal Patterns**
  - Head and Shoulders (and Inverse)
  - Double Top / Double Bottom
  - Triple Top / Triple Bottom
  - Rounding Top / Rounding Bottom
  - Diamond Top / Diamond Bottom

- **Continuation Patterns**
  - Ascending Triangle
  - Descending Triangle
  - Symmetrical Triangle
  - Bullish Flag / Bearish Flag
  - Bullish Pennant / Bearish Pennant
  - Rising Wedge / Falling Wedge
  - Rectangle (Trading Range)

### 2. Candlestick Pattern Recognition
- **Single Candlestick Patterns**
  - Doji (Standard, Dragonfly, Gravestone, Long-legged)
  - Hammer / Inverted Hammer
  - Hanging Man / Shooting Star
  - Marubozu (Bullish, Bearish)
  - Spinning Top

- **Double Candlestick Patterns**
  - Bullish / Bearish Engulfing
  - Piercing Line / Dark Cloud Cover
  - Tweezer Top / Tweezer Bottom
  - Harami (Bullish, Bearish)

- **Triple Candlestick Patterns**
  - Morning Star / Evening Star
  - Three White Soldiers / Three Black Crows
  - Three Inside Up / Three Inside Down
  - Abandoned Baby

### 3. Volume Pattern Analysis
- Volume breakout confirmation
- Volume climax analysis
- Volume divergence
- Accumulation/Distribution patterns
- Volume profile (price-volume relationship)

### 4. Breakout Detection
- Range breakout (support/resistance)
- Pattern breakout (triangles, flags, wedges)
- Volume-confirmed breakouts
- False breakout filtering

### 5. Pattern Performance Analytics
- Historical success rate
- Average gain/loss by pattern
- Time to completion
- Failure rate analysis
- Market condition dependencies

## Implementation Guide

### Data Requirements

```python
import pandas as pd
import numpy as np
import talib
from scipy import signal
from scipy.stats import linregress

# Required OHLCV data
def load_data(symbol, timeframe='daily', period=252):
    """
    Load OHLCV data for pattern analysis

    Args:
        symbol: Trading symbol
        timeframe: '1min', '5min', '15min', 'hourly', 'daily', 'weekly'
        period: Number of bars to load

    Returns:
        DataFrame with OHLCV data
    """
    # Load from API or file
    data = pd.read_csv(f'{symbol}_{timeframe}.csv')

    # Ensure required columns
    required_cols = ['open', 'high', 'low', 'close', 'volume']
    for col in required_cols:
        assert col in data.columns, f"Missing column: {col}"

    # Calculate additional fields
    data['returns'] = data['close'].pct_change()
    data['range'] = data['high'] - data['low']
    data['body'] = abs(data['close'] - data['open'])
    data['upper_shadow'] = data['high'] - data[['open', 'close']].max(axis=1)
    data['lower_shadow'] = data[['open', 'close']].min(axis=1) - data['low']

    return data.tail(period)
```

### Candlestick Pattern Recognition

```python
def recognize_candlestick_patterns(data):
    """
    Recognize candlestick patterns using TA-Lib

    Args:
        data: DataFrame with OHLC columns

    Returns:
        DataFrame with pattern indicators
    """
    open_ = data['open'].values
    high = data['high'].values
    low = data['low'].values
    close = data['close'].values

    patterns = pd.DataFrame(index=data.index)

    # Single candlestick patterns
    patterns['doji'] = talib.CDLDOJI(open_, high, low, close)
    patterns['dragonfly_doji'] = talib.CDLDRAGONFLYDOJI(open_, high, low, close)
    patterns['gravestone_doji'] = talib.CDLGRAVESTONEDOJI(open_, high, low, close)
    patterns['hammer'] = talib.CDLHAMMER(open_, high, low, close)
    patterns['hanging_man'] = talib.CDLHANGINGMAN(open_, high, low, close)
    patterns['inverted_hammer'] = talib.CDLINVERTEDHAMMER(open_, high, low, close)
    patterns['shooting_star'] = talib.CDLSHOOTINGSTAR(open_, high, low, close)
    patterns['marubozu'] = talib.CDLMARUBOZU(open_, high, low, close)
    patterns['spinning_top'] = talib.CDLSPINNINGTOP(open_, high, low, close)

    # Double candlestick patterns
    patterns['engulfing_bullish'] = talib.CDLENGULFING(open_, high, low, close)
    patterns['piercing'] = talib.CDLPIERCING(open_, high, low, close)
    patterns['dark_cloud_cover'] = talib.CDLDARKCLOUDCOVER(open_, high, low, close)
    patterns['harami'] = talib.CDLHARAMI(open_, high, low, close)

    # Triple candlestick patterns
    patterns['morning_star'] = talib.CDLMORNINGSTAR(open_, high, low, close)
    patterns['evening_star'] = talib.CDLEVENINGSTAR(open_, high, low, close)
    patterns['three_white_soldiers'] = talib.CDL3WHITESOLDIERS(open_, high, low, close)
    patterns['three_black_crows'] = talib.CDL3BLACKCROWS(open_, high, low, close)
    patterns['abandoned_baby'] = talib.CDLABANDONEDBABY(open_, high, low, close)

    return patterns
```

### Custom Pattern Recognition

```python
def detect_support_resistance(data, window=20, num_levels=5):
    """
    Detect support and resistance levels

    Args:
        data: DataFrame with high and low columns
        window: Lookback window for pivot detection
        num_levels: Number of levels to return

    Returns:
        Dict with 'support' and 'resistance' arrays
    """
    highs = data['high'].values
    lows = data['low'].values

    # Find pivots
    high_pivots = signal.argrelextrema(highs, np.greater, order=window)[0]
    low_pivots = signal.argrelextrema(lows, np.less, order=window)[0]

    # Get levels
    resistance_levels = sorted(highs[high_pivots], reverse=True)[:num_levels]
    support_levels = sorted(lows[low_pivots])[:num_levels]

    return {
        'resistance': resistance_levels,
        'support': support_levels,
        'high_pivots_idx': high_pivots,
        'low_pivots_idx': low_pivots
    }
```

### Chart Pattern Detection

```python
def detect_head_and_shoulders(data, lookback=60):
    """
    Detect Head and Shoulders pattern

    Args:
        data: DataFrame with price data
        lookback: Period to analyze

    Returns:
        Dict with pattern detection results
    """
    recent_data = data.tail(lookback)
    highs = recent_data['high'].values
    lows = recent_data['low'].values

    # Find peaks and troughs
    peaks, _ = signal.find_peaks(highs, distance=5)
    troughs, _ = signal.find_peaks(-lows, distance=5)

    if len(peaks) >= 3 and len(troughs) >= 2:
        # Check for H&S structure: 3 peaks, middle highest
        peak_values = highs[peaks]
        top_three_idx = np.argsort(peak_values)[-3:]
        top_three_peaks = peaks[top_three_idx]

        # Sort by position
        top_three_peaks = sorted(top_three_peaks)

        # Middle peak should be highest
        left_shoulder = highs[top_three_peaks[0]]
        head = highs[top_three_peaks[1]]
        right_shoulder = highs[top_three_peaks[2]]

        # Head must be higher than shoulders
        if head > left_shoulder and head > right_shoulder:
            # Shoulders should be roughly equal (within 10%)
            shoulder_ratio = abs(left_shoulder - right_shoulder) / ((left_shoulder + right_shoulder) / 2)

            if shoulder_ratio < 0.10:
                return {
                    'pattern': 'Head and Shoulders',
                    'signal': 'bearish',
                    'head_level': head,
                    'left_shoulder': left_shoulder,
                    'right_shoulder': right_shoulder,
                    'neckline': min(lows[troughs]),
                    'confidence': 'high'
                }

    return {'pattern': None, 'signal': None}
```

### Triangle Pattern Detection

```python
def detect_triangle_pattern(data, min_length=10):
    """
    Detect triangle patterns (ascending, descending, symmetrical)

    Args:
        data: DataFrame with high/low data
        min_length: Minimum number of bars for pattern

    Returns:
        Dict with pattern type and characteristics
    """
    # Use recent data
    highs = data['high'].values
    lows = data['low'].values

    # Fit trendlines to highs and lows
    x = np.arange(len(highs))

    # Upper trendline (through highs)
    high_slope, high_intercept, _, _, _ = linregress(x, highs)

    # Lower trendline (through lows)
    low_slope, low_intercept, _, _, _ = linregress(x, lows)

    # Determine pattern type
    pattern_type = None
    signal = None

    if high_slope < -0.01 and low_slope > 0.01:
        # Converging: highs down, lows up
        pattern_type = 'Symmetrical Triangle'
        signal = 'neutral'  # Can break either way

    elif high_slope < -0.01 and low_slope < -0.01:
        # Both declining
        if abs(high_slope) > abs(low_slope):
            pattern_type = 'Descending Triangle'
            signal = 'bearish'  # Typically breaks downward

    elif high_slope > 0.01 and low_slope > 0.01:
        # Both rising
        if high_slope > low_slope:
            pattern_type = 'Ascending Triangle'
            signal = 'bullish'  # Typically breaks upward

    if pattern_type:
        return {
            'pattern': pattern_type,
            'signal': signal,
            'upper_trendline_slope': high_slope,
            'lower_trendline_slope': low_slope,
            'upper_trendline': high_slope * x + high_intercept,
            'lower_trendline': low_slope * x + low_intercept
        }

    return {'pattern': None, 'signal': None}
```

### Volume Pattern Analysis

```python
def analyze_volume_patterns(data, volume_ma_window=20):
    """
    Analyze volume patterns and confirmations

    Args:
        data: DataFrame with close and volume
        volume_ma_window: MA period for volume average

    Returns:
        Dict with volume pattern insights
    """
    # Calculate volume metrics
    data['volume_ma'] = data['volume'].rolling(window=volume_ma_window).mean()
    data['volume_ratio'] = data['volume'] / data['volume_ma']

    # Detect volume patterns
    patterns = {}

    # Volume breakout (current volume > 2x average)
    if data['volume_ratio'].iloc[-1] > 2.0:
        patterns['volume_breakout'] = True
        patterns['volume_breakout_strength'] = data['volume_ratio'].iloc[-1]
    else:
        patterns['volume_breakout'] = False

    # Volume divergence (price up but volume down)
    price_change = data['close'].pct_change(5).iloc[-1]  # 5-day change
    volume_change = data['volume'].pct_change(5).iloc[-1]

    if price_change > 0 and volume_change < 0:
        patterns['volume_divergence'] = 'bearish'  # Weak uptrend
    elif price_change < 0 and volume_change > 0:
        patterns['volume_divergence'] = 'bullish'  # Capitulation
    else:
        patterns['volume_divergence'] = None

    # Volume climax (extremely high volume)
    if data['volume_ratio'].iloc[-1] > 3.0:
        patterns['volume_climax'] = True
        patterns['climax_type'] = 'exhaustion'  # Often signals reversal
    else:
        patterns['volume_climax'] = False

    # Accumulation/distribution (volume trend)
    volume_trend = np.polyfit(range(len(data)), data['volume'].values, 1)[0]

    if volume_trend > 0:
        patterns['accumulation'] = 'accumulation'  # Increasing volume
    else:
        patterns['accumulation'] = 'distribution'  # Decreasing volume

    return patterns
```

### Breakout Detection

```python
def detect_breakout(data, lookback=20, volume_multiplier=1.5):
    """
    Detect price breakouts with volume confirmation

    Args:
        data: DataFrame with OHLCV
        lookback: Period for range calculation
        volume_multiplier: Volume confirmation threshold

    Returns:
        Dict with breakout details
    """
    recent = data.tail(lookback)

    # Calculate range
    resistance = recent['high'].max()
    support = recent['low'].min()

    current_price = data['close'].iloc[-1]
    current_volume = data['volume'].iloc[-1]
    avg_volume = data['volume'].tail(lookback).mean()

    # Check for breakout
    breakout = None
    strength = None

    if current_price > resistance:
        # Bullish breakout
        if current_volume > avg_volume * volume_multiplier:
            breakout = 'bullish'
            strength = current_volume / avg_volume
        else:
            breakout = 'bullish_unconfirmed'
    elif current_price < support:
        # Bearish breakdown
        if current_volume > avg_volume * volume_multiplier:
            breakout = 'bearish'
            strength = current_volume / avg_volume
        else:
            breakout = 'bearish_unconfirmed'

    return {
        'breakout_type': breakout,
        'strength': strength,
        'resistance_level': resistance,
        'support_level': support,
        'current_price': current_price,
        'distance_to_resistance': (resistance - current_price) / current_price,
        'distance_to_support': (current_price - support) / current_price
    }
```

### Pattern Performance Tracking

```python
def track_pattern_performance(pattern_history, actual_returns):
    """
    Analyze historical pattern performance

    Args:
        pattern_history: DataFrame of past pattern occurrences
        actual_returns: Subsequent returns after patterns

    Returns:
        Dict with performance metrics
    """
    results = {}

    for pattern in pattern_history['pattern'].unique():
        pattern_mask = pattern_history['pattern'] == pattern
        pattern_returns = actual_returns[pattern_mask]

        results[pattern] = {
            'occurrences': pattern_mask.sum(),
            'success_rate': (pattern_returns > 0).mean(),
            'avg_return': pattern_returns.mean(),
            'median_return': pattern_returns.median(),
            'avg_gain': pattern_returns[pattern_returns > 0].mean() if (pattern_returns > 0).any() else 0,
            'avg_loss': pattern_returns[pattern_returns < 0].mean() if (pattern_returns < 0).any() else 0,
            'profit_factor': abs(pattern_returns[pattern_returns > 0].sum() / pattern_returns[pattern_returns < 0].sum()) if (pattern_returns < 0).any() else np.inf
        }

    return results
```

### Multi-Pattern Scanner

```python
def scan_all_patterns(data):
    """
    Comprehensive pattern scan across all pattern types

    Args:
        data: DataFrame with OHLCV data

    Returns:
        Dict with all detected patterns and signals
    """
    all_patterns = {
        'candlestick': {},
        'chart': {},
        'volume': {},
        'breakout': {}
    }

    # Candlestick patterns
    candlestick_patterns = recognize_candlestick_patterns(data)
    recent_candlestick = candlestick_patterns.iloc[-1]

    for pattern, value in recent_candlestick.items():
        if value != 0:
            signal = 'bullish' if value > 0 else 'bearish'
            all_patterns['candlestick'][pattern] = signal

    # Chart patterns
    all_patterns['chart']['head_shoulders'] = detect_head_and_shoulders(data)
    all_patterns['chart']['triangle'] = detect_triangle_pattern(data)
    all_patterns['chart']['support_resistance'] = detect_support_resistance(data)

    # Volume patterns
    all_patterns['volume'] = analyze_volume_patterns(data)

    # Breakout
    all_patterns['breakout'] = detect_breakout(data)

    return all_patterns
```

## Workflow Examples

### Example 1: Daily Pattern Scanner

```python
# Load data
data = load_data('AAPL', timeframe='daily', period=252)

# Scan all patterns
patterns = scan_all_patterns(data)

# Print results
print("=== Candlestick Patterns ===")
for pattern, signal in patterns['candlestick'].items():
    print(f"{pattern}: {signal}")

print("\n=== Chart Patterns ===")
for pattern, details in patterns['chart'].items():
    if details.get('pattern'):
        print(f"{pattern}: {details['pattern']} ({details.get('signal')})")

print("\n=== Volume Analysis ===")
for key, value in patterns['volume'].items():
    print(f"{key}: {value}")

print("\n=== Breakout Status ===")
print(f"Type: {patterns['breakout']['breakout_type']}")
print(f"Strength: {patterns['breakout']['strength']}")
```

### Example 2: Pattern-Based Trading Signal

```python
def generate_pattern_signal(data, min_confidence=2):
    """
    Generate trading signal from multiple patterns

    Args:
        data: OHLCV DataFrame
        min_confidence: Minimum number of confirming patterns

    Returns:
        Dict with trading signal and confidence
    """
    patterns = scan_all_patterns(data)

    bullish_votes = 0
    bearish_votes = 0

    # Count candlestick signals
    for pattern, signal in patterns['candlestick'].items():
        if signal == 'bullish':
            bullish_votes += 1
        elif signal == 'bearish':
            bearish_votes += 1

    # Count chart pattern signals
    for pattern, details in patterns['chart'].items():
        if details.get('signal') == 'bullish':
            bullish_votes += 2  # Chart patterns weighted higher
        elif details.get('signal') == 'bearish':
            bearish_votes += 2

    # Count breakout
    if patterns['breakout']['breakout_type'] == 'bullish':
        bullish_votes += 3  # Breakouts weighted highest
    elif patterns['breakout']['breakout_type'] == 'bearish':
        bearish_votes += 3

    # Determine signal
    net_votes = bullish_votes - bearish_votes

    if abs(net_votes) >= min_confidence:
        signal = 'bullish' if net_votes > 0 else 'bearish'
        confidence = abs(net_votes)
    else:
        signal = 'neutral'
        confidence = 0

    return {
        'signal': signal,
        'confidence': confidence,
        'bullish_votes': bullish_votes,
        'bearish_votes': bearish_votes,
        'details': patterns
    }
```

### Example 3: Backtest Pattern Performance

```python
def backtest_patterns(symbol, start_date, end_date):
    """
    Backtest pattern-based strategy

    Args:
        symbol: Trading symbol
        start_date: Backtest start date
        end_date: Backtest end date

    Returns:
        DataFrame with backtest results
    """
    # Load historical data
    data = load_data(symbol, timeframe='daily', period=500)

    results = []

    for i in range(100, len(data)):
        window_data = data.iloc[i-100:i]

        # Detect patterns
        signal = generate_pattern_signal(window_data)

        if signal['signal'] != 'neutral':
            # Record signal and subsequent return
            entry_price = data['close'].iloc[i]
            exit_price = data['close'].iloc[i+5] if i+5 < len(data) else None

            if exit_price is not None:
                trade_return = (exit_price - entry_price) / entry_price

                results.append({
                    'date': data.index[i],
                    'signal': signal['signal'],
                    'confidence': signal['confidence'],
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'return': trade_return
                })

    return pd.DataFrame(results)
```

### Example 4: Real-Time Pattern Monitoring

```python
def monitor_patterns(symbols, timeframe='daily'):
    """
    Monitor multiple symbols for pattern formation

    Args:
        symbols: List of symbols to monitor
        timeframe: Data timeframe

    Returns:
        Dict of pattern results per symbol
    """
    monitoring_results = {}

    for symbol in symbols:
        try:
            data = load_data(symbol, timeframe=timeframe, period=252)
            patterns = scan_all_patterns(data)
            signal = generate_pattern_signal(data)

            monitoring_results[symbol] = {
                'signal': signal['signal'],
                'confidence': signal['confidence'],
                'patterns': patterns
            }
        except Exception as e:
            monitoring_results[symbol] = {'error': str(e)}

    return monitoring_results
```

## Best Practices

### 1. Pattern Confirmation
- **Wait for confirmation**: Don't act on incomplete patterns
- **Volume confirmation**: Patterns with volume confirmation are more reliable
- **Timeframe alignment**: Check patterns across multiple timeframes

### 2. False Pattern Filtering
- **Minimum pattern size**: Small patterns are less reliable
- **Volume requirement**: Require above-average volume for breakouts
- **Market context**: Consider overall market trend

### 3. Risk Management
- **Stop placement**: Use pattern boundaries for stop levels
- **Position sizing**: Scale position based on pattern strength
- **Time stops**: Exit if pattern doesn't complete in expected timeframe

### 4. Pattern Combinations
- **Multiple timeframes**: Look for patterns on daily AND weekly charts
- **Pattern confluence**: Multiple patterns at same level = stronger signal
- **Indicator confirmation**: Combine with RSI, MACD, moving averages

### 5. Backtesting
- **Historical success rate**: Track each pattern's win rate
- **Market condition dependence**: Some patterns work better in trending vs ranging markets
- **Holding period**: Know optimal exit timing for each pattern

## Common Pitfalls

### 1. Subjective Recognition
- **Problem**: Manual pattern recognition is subjective
- **Solution**: Use objective, algorithmic pattern detection

### 2. Pattern Fitting
- **Problem**: Seeing patterns that aren't there
- **Solution**: Require minimum pattern quality and confirmation

### 3. Ignoring Context
- **Problem**: Trading patterns without considering market conditions
- **Solution**: Only trade patterns aligned with overall trend

### 4. Late Entry
- **Problem**: Entering after pattern has already moved significantly
- **Solution**: Set entry zones and stick to them

### 5. Poor Stop Placement
- **Problem**: Placing stops too tight (stopped out) or too loose (large loss)
- **Solution**: Use pattern structure to determine logical stop levels

## Related Skills
- `TechnicalAnalysisSkill` - Broader technical analysis tools
- `RiskManagementSkill` - Position sizing and stop placement
- `MarketSentimentSkill` - Context for pattern reliability

## Resources
- `guides/candlestick_patterns.md` - Detailed candlestick patterns guide
- `guides/chart_patterns.md` - Classical chart patterns reference
- `examples/pattern_scanner.py` - Complete pattern scanning implementation
- `resources/pattern_database.json` - Historical pattern performance data
