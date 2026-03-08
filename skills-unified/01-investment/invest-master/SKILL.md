---
name: "invest-master"
description: "The ultimate investment infrastructure skill. Combines real-time market data, semantic stock selection, historical analysis, and automated trading execution into a unified system."
---

# Invest Master Skill

**Invest Master** is a comprehensive investment trading infrastructure built on top of jvQuant and other data sources. It provides a unified interface for the entire quantitative trading lifecycle: from data acquisition and analysis to strategy execution.

## Core Capabilities

1.  **Market Data Center**:
    *   **Real-time**: WebSocket streaming for L1/L2/L10 quotes (A-share, HK, US).
    *   **Historical**: K-line, minute-level data, and tick data replay.
    *   **Depth**: Level 2 Order Queue and Tick-by-tick transactions.

2.  **Smart Analysis Engine**:
    *   **Semantic Selection**: "Find stocks with PE < 20 and Revenue Growth > 30%".
    *   **Concept Mining**: Identify stocks in specific sectors (e.g., "Space PV").
    *   **Technical Analysis**: (Integrated with `technical-analysis` skill) Calculate MACD, RSI, etc.

3.  **Trade Execution**:
    *   **Direct Access**: Connect to broker counters for real trading.
    *   **Order Management**: Buy, Sell, Cancel, and Query Holdings/Orders.

## Setup

1.  **Install Dependencies**:
    ```bash
    uv sync
    ```

2.  **Configuration**:
    Configure your `.env` file (see `.env.example`).
    ```ini
    JVQUANT_TOKEN=your_token_here
    JVQUANT_ACCOUNT=your_fund_account
    JVQUANT_PASSWORD=your_fund_password
    ```

## Usage Example

```python
from src.client import JvQuantClient

# Initialize Invest Master Client
client = JvQuantClient()

# 1. Market Analysis
# Get real-time L2 data for a target
l2_data = client.data.get_level_queue("600519")
print(f"Moutai Buy1 Queue: {l2_data['data']['bid1_queue']}")

# 2. Smart Selection
# Find undervalued growth stocks
targets = client.data.query("市值大于500亿，PEG小于1，行业属于新能源")

# 3. Execute Trade
client.trade.login()
if targets:
    top_pick = targets['data'][0]
    client.trade.buy(top_pick['code'], top_pick['name'], 100.0, 100)
```

