---
name: "technical-analysis"
description: "Calculates technical indicators (MACD, RSI, Bollinger Bands, etc.) from market data. Invoke when user wants to analyze price trends, find trading signals, or perform technical analysis on stock data."
---

# Technical Analysis Skill

This skill provides a robust technical analysis engine using `pandas-ta`. It takes historical market data (Open, High, Low, Close, Volume) and computes various technical indicators to identify trends and trading signals.

## Features

- **Trend Indicators**: SMA, EMA, MACD
- **Momentum Indicators**: RSI, KDJ
- **Volatility Indicators**: Bollinger Bands, ATR
- **Signal Generation**: Automatically detects Golden Crosses, Overbought/Oversold conditions.

## Setup

```bash
uv sync
```

## Usage

```python
import pandas as pd
from src.ta_lib import TechnicalAnalysis

# 1. Prepare Data (DataFrame with 'open', 'high', 'low', 'close', 'volume')
data = {
    'close': [10, 11, 12, 11, 13, 14, 15],
    # ... other columns
}
df = pd.DataFrame(data)

# 2. Add Indicators
df = TechnicalAnalysis.add_indicators(df)
print(df.columns) 
# Output includes: 'MACD_12_26_9', 'RSI_14', 'BBL_20_2.0', etc.

# 3. Analyze Signals
signals = TechnicalAnalysis.analyze_signals(df)
print(signals)
# Output: {'trend': 'bullish', 'signals': ['RSI_OVERBOUGHT']}
```
