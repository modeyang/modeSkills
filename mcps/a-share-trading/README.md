# A-Share Trading MCP Server

**模拟A股交易执行 MCP 服务器** - Mock trading execution server for Chinese A-share stocks.

## ⚠️ DISCLAIMER

**This is a SIMULATION environment for TESTING purposes only.**

- NO real money is involved
- NO real trading orders are placed
- ALL transactions are MOCK/SIMULATED
- Use for strategy testing and development ONLY

## Features

### Trading Tools

1. **place_order** - Place buy/sell orders
   - Support for limit orders (限价单) and market orders (市价单)
   - Risk management checks (position limits, fund sufficiency)
   - Realistic commission and stamp duty calculation
   - Mock execution with configurable fill rates

2. **cancel_order** - Cancel pending orders
   - Cancel orders with 'pending' or 'partial' status
   - Idempotent operation (safe to call multiple times)
   - Automatic release of frozen funds

3. **query_order_status** - Query order execution status
   - Track order lifecycle from submission to fill
   - Detailed fill information (quantity, price, fees)
   - Timestamp audit trail

4. **get_account_positions** - Get all current positions
   - Comprehensive position list with P&L
   - Filter by specific stock code
   - Sort by market value

5. **get_account_balance** - Get account balance
   - Available cash, market value, frozen funds
   - Total profit/loss tracking
   - Optional position breakdown

## Mock Trading Rules

### Order Rules
- Minimum quantity: 100 shares (1手/1 lot)
- Quantity must be multiple of 100
- Commission (佣金): 0.03% of trade amount, minimum 5 CNY
- Stamp duty (印花税): 0.1% on sell orders only

### Risk Limits
- Maximum single order: 25% of total assets
- Maximum position per stock: 30% of total assets
- Automatic rejection if limits exceeded

### Mock Execution
- Buy limit orders: ~80% fill rate
- Market orders: ~95% fill rate
- Sell orders: ~90% fill rate
- Partial fills possible on large orders

## Installation

```bash
cd ~/.claude/servers/a-share-trading
pip install -r requirements.txt
```

## Configuration

Environment variables (optional):

```bash
# Mock trading capital
MOCK_INITIAL_CAPITAL=1000000.00

# Trading fees
COMMISSION_RATE=0.0003
MIN_COMMISSION=5.00
STAMP_DUTY_RATE=0.001

# Risk management
MAX_SINGLE_ORDER_RATIO=0.25
MAX_POSITION_RATIO=0.30

# Server configuration
MCP_TRANSPORT=stdio  # or 'http' for web service
HTTP_PORT=8001
```

## Usage Examples

### Place Order

```python
# Buy 500 shares at limit price
await place_order(PlaceOrderInput(
    stock_code="000001",
    side="buy",
    order_type="limit",
    quantity=500,
    price=15.50
))

# Sell at market price
await place_order(PlaceOrderInput(
    stock_code="600000",
    side="sell",
    order_type="market",
    quantity=1000
))
```

### Query Account

```python
# Get balance
await get_account_balance(GetAccountBalanceInput(
    include_positions=True
))

# Get positions
await get_account_positions(GetAccountPositionsInput(
    limit=20
))
```

### Order Management

```python
# Cancel order
await cancel_order(CancelOrderInput(
    order_id="550e8400-e29b-41d4-a716-446655440000"
))

# Check status
await query_order_status(QueryOrderStatusInput(
    order_id="550e8400-e29b-41d4-a716-446655440000"
))
```

## Development

Run with stdio transport (default):

```bash
python server.py
```

Run with HTTP transport:

```bash
MCP_TRANSPORT=http HTTP_PORT=8001 python server.py
```

Health check:

```bash
curl http://localhost:8001/health
```

## Architecture

```
a-share-trading/
├── server.py           # Main MCP server implementation
├── config.py           # Configuration management
├── requirements.txt    # Python dependencies
├── README.md          # This file
└── cache/             # Cached data (auto-created)
```

## Key Components

### Mock Data Storage

- In-memory data structures (not persistent)
- `orders` dict: Order records by ID
- `positions` dict: Current positions by stock code
- `account_balance` dict: Account state

### Validation

- Pydantic models for all inputs
- Stock code normalization (6-digit format)
- Quantity validation (multiple of 100)
- Price validation for limit orders

### Risk Management

- Fund sufficiency checks for buy orders
- Position sufficiency checks for sell orders
- Position limit enforcement (30% max)
- Single order limit enforcement (25% max)

## Similar to Reference

This server follows the same architecture as `a-share-market-data`:

- FastMCP framework
- Pydantic validation
- JSON/Markdown output formats
- Comprehensive docstrings
- Error handling with suggestions
- HTTP and stdio transport support

## License

MIT

## Author

Generated for Claude Code MCP ecosystem
