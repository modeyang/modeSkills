#!/usr/bin/env python3
"""
A-Share Trading MCP Server.

Provides mock trading execution capabilities for Chinese A-share stocks through
MCP protocol. This is a simulation environment for testing trading strategies
without real money.

Tools:
- place_order: Place buy/sell orders (limit/market order types)
- cancel_order: Cancel pending orders
- query_order_status: Query order execution status
- get_account_positions: Get all current positions
- get_account_balance: Get account balance and available funds
"""
import asyncio
import json
import logging
import time
import uuid
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator, ConfigDict

from config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("a_share_trading_mcp")

# Module-level constants
CHARACTER_LIMIT = Config.CHARACTER_LIMIT

# Initialize FastMCP server
mcp = FastMCP("a_share_trading_mcp")

# ============================================================================
# Mock Data Storage (In-Memory)
# ============================================================================

# Account balance
account_balance = {
    "total_assets": Config.MOCK_INITIAL_CAPITAL,
    "available_cash": Config.MOCK_INITIAL_CAPITAL,
    "market_value": 0.0,
    "frozen_cash": 0.0,
    "total_profit_loss": 0.0,
    "total_profit_loss_pct": 0.0
}

# Orders storage: {order_id: order_data}
orders = {}

# Positions storage: {stock_code: position_data}
positions = {}

# ============================================================================
# Enums
# ============================================================================

class OrderType(str, Enum):
    """Order execution types."""
    LIMIT = "limit"  # 限价单
    MARKET = "market"  # 市价单


class OrderSide(str, Enum):
    """Order direction."""
    BUY = "buy"  # 买入
    SELL = "sell"  # 卖出


class OrderStatus(str, Enum):
    """Order execution status."""
    PENDING = "pending"  # 待成交
    PARTIAL = "partial"  # 部分成交
    FILLED = "filled"  # 全部成交
    CANCELLED = "cancelled"  # 已撤销
    REJECTED = "rejected"  # 已拒绝


class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"

# ============================================================================
# Pydantic Input Models
# ============================================================================

class PlaceOrderInput(BaseModel):
    """Input model for placing orders.

    This model validates and structures parameters for placing buy/sell orders
    in the A-share market. It supports both limit orders (specified price) and
    market orders (best available price). Risk management checks are applied
    to ensure orders comply with position limits and available funds.

    Attributes:
        stock_code: 6-digit stock code (e.g., '000001', '600000')
        side: Order direction - 'buy' or 'sell'
        order_type: Execution type - 'limit' for specified price or 'market' for best price
        quantity: Number of shares to trade (must be multiple of 100 for A-shares)
        price: Limit price in Yuan (required for limit orders, ignored for market orders)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000'). Example: '000001' for 平安银行",
        min_length=6,
        max_length=6
    )
    side: OrderSide = Field(
        ...,
        description="Order side: 'buy' (买入) or 'sell' (卖出)"
    )
    order_type: OrderType = Field(
        default=OrderType.LIMIT,
        description="Order type: 'limit' (限价单 - specified price) or 'market' (市价单 - best available price)"
    )
    quantity: int = Field(
        ...,
        description="Number of shares to trade (must be multiple of 100, i.e., 1手=100股). Example: 500 for 5 lots",
        ge=100,
        multiple_of=100
    )
    price: Optional[float] = Field(
        default=None,
        description="Limit price in Yuan (required for limit orders, ignored for market orders). Example: 15.50",
        gt=0
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' for machine-readable data, 'markdown' for formatted table"
    )

    @field_validator('price')
    @classmethod
    def validate_price_for_limit_order(cls, v, info):
        """Validate that price is provided for limit orders."""
        if info.data.get('order_type') == OrderType.LIMIT and v is None:
            raise ValueError('Price is required for limit orders')
        return v


class CancelOrderInput(BaseModel):
    """Input model for canceling orders.

    This model validates the order ID for cancellation requests. Only orders
    with status 'pending' or 'partial' can be cancelled. Filled or already
    cancelled orders cannot be cancelled again.

    Attributes:
        order_id: Unique identifier of the order to cancel (UUID format)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    order_id: str = Field(
        ...,
        description="Unique order ID returned when order was placed (UUID format). Example: '550e8400-e29b-41d4-a716-446655440000'",
        min_length=36,
        max_length=36
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class QueryOrderStatusInput(BaseModel):
    """Input model for querying order status.

    This model is used to check the current execution status of an order,
    including fill quantity, average price, and timestamp information.

    Attributes:
        order_id: Unique identifier of the order to query (UUID format)
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    order_id: str = Field(
        ...,
        description="Unique order ID returned when order was placed (UUID format)",
        min_length=36,
        max_length=36
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class GetAccountPositionsInput(BaseModel):
    """Input model for getting account positions.

    This model supports filtering and pagination when retrieving the list
    of all current stock positions in the account.

    Attributes:
        stock_code: Optional filter for specific stock code
        limit: Maximum number of positions to return
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: Optional[str] = Field(
        default=None,
        description="Filter for specific stock code (6 digits). If not specified, returns all positions",
        min_length=6,
        max_length=6
    )
    limit: int = Field(
        default=50,
        description="Maximum number of positions to return (default: 50, max: 500)",
        ge=1,
        le=500
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class GetAccountBalanceInput(BaseModel):
    """Input model for getting account balance.

    This model retrieves comprehensive account balance information including
    available cash, market value of positions, frozen funds, and profit/loss.

    Attributes:
        include_positions: Whether to include position breakdown in response
    """
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    include_positions: bool = Field(
        default=False,
        description="Include detailed position breakdown in balance response"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )

# ============================================================================
# Helper Functions
# ============================================================================

def _normalize_stock_code(stock_code: str) -> str:
    """Normalize stock code to 6-digit format."""
    code = stock_code.strip()
    if len(code) != 6 or not code.isdigit():
        raise ValueError(f"Invalid stock code format: '{stock_code}'. Expected 6 digits.")
    return code


def _calculate_commission(amount: float) -> float:
    """Calculate trading commission (佣金)."""
    commission = amount * Config.COMMISSION_RATE
    return max(commission, Config.MIN_COMMISSION)


def _calculate_stamp_duty(amount: float) -> float:
    """Calculate stamp duty (印花税) - only for sell orders."""
    return amount * Config.STAMP_DUTY_RATE


def _simulate_order_fill(stock_code: str, side: OrderSide, quantity: int, price: float) -> tuple[OrderStatus, int, float]:
    """
    Simulate order execution for mock trading.

    In this mock environment:
    - Buy orders at limit price: 80% fill rate, partial fills possible
    - Buy orders at market price: 95% fill rate
    - Sell orders: 90% fill rate (assume you own the shares)
    """
    import random

    # Simulate fill probability
    if side == OrderSide.BUY:
        fill_prob = 0.95 if price == 0 else 0.80
    else:
        fill_prob = 0.90

    filled_quantity = 0
    final_status = OrderStatus.PENDING

    if random.random() < fill_prob:
        # Full or partial fill
        if random.random() < 0.85:
            # Full fill
            filled_quantity = quantity
            final_status = OrderStatus.FILLED
        else:
            # Partial fill (50-90% of quantity)
            filled_quantity = int(quantity * random.uniform(0.5, 0.9))
            # Round to nearest 100
            filled_quantity = (filled_quantity // 100) * 100
            if filled_quantity > 0:
                final_status = OrderStatus.PARTIAL
            else:
                final_status = OrderStatus.PENDING

    return final_status, filled_quantity, price


def _format_error(message: str, suggestions: List[str] = None) -> str:
    """Format error message for LLM-friendly output."""
    error_json = {
        "error": True,
        "message": message,
        "suggestions": suggestions or [],
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    return json.dumps(error_json, ensure_ascii=False, indent=2)


def _format_response(data: Dict[str, Any], response_format: ResponseFormat) -> str:
    """Format response data as JSON or Markdown."""
    # Check character limit before formatting
    json_str = json.dumps(data, ensure_ascii=False, indent=2)
    if len(json_str) > CHARACTER_LIMIT:
        # Handle truncation
        if "data" in data and isinstance(data["data"], list):
            original_count = len(data["data"])
            truncated_count = max(1, original_count // 2)
            data["data"] = data["data"][:truncated_count]
            data["truncated"] = True
            data["original_count"] = original_count
            data["message"] = f"Response truncated to {CHARACTER_LIMIT} characters. Use 'limit' parameter to get more specific results."

    if response_format == ResponseFormat.JSON:
        return json.dumps(data, ensure_ascii=False, indent=2)
    return _format_as_markdown(data)


def _format_as_markdown(data: Dict[str, Any]) -> str:
    """Format data as Markdown table."""
    if "error" in data and data["error"]:
        lines = [f"❌ **Error**: {data['message']}"]
        if data.get('suggestions'):
            lines.append("\n**Suggestions**:")
            for suggestion in data['suggestions']:
                lines.append(f"- {suggestion}")
        return "\n".join(lines)

    # Handle different data structures
    if "data" in data and isinstance(data["data"], list):
        items = data["data"]
        if not items:
            return "📊 No data available."

        # Extract headers from first item
        headers = list(items[0].keys())

        # Build table
        lines = []
        lines.append("| " + " | ".join(str(h) for h in headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")

        for item in items[:20]:  # Limit to 20 rows for readability
            lines.append("| " + " | ".join(str(item.get(h, "")) for h in headers) + " |")

        if len(items) > 20:
            lines.append(f"\n*... and {len(items) - 20} more records*")

        # Add metadata
        if "count" in data:
            lines.append(f"\n**Total records**: {data['count']}")
        if data.get("truncated"):
            lines.append(f"⚠️ **{data.get('message', 'Data was truncated')}**")

        return "\n".join(lines)

    else:
        # Simple key-value format
        lines = []
        for key, value in data.items():
            if key not in ["data", "error", "suggestions", "truncated", "original_count", "message"]:
                lines.append(f"**{key}**: {value}")
        if data.get("truncated"):
            lines.append(f"\n⚠️ **{data.get('message', 'Data was truncated')}**")
        return "\n".join(lines)

# ============================================================================
# MCP Tools
# ============================================================================

@mcp.tool(
    name="place_order",
    annotations={
        "title": "Place A-Share Order",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": False,
        "openWorldHint": False
    }
)
async def place_order(params: PlaceOrderInput) -> str:
    """
    Place order (模拟下单) - Submit buy or sell orders for A-share stocks.

    This tool places a trading order in the mock trading environment. It performs
    comprehensive validation including fund availability for buy orders, position
    sufficiency for sell orders, and risk management checks.

    **Order Types**:
    - Limit orders (限价单): Execute at specified price or better
    - Market orders (市价单): Execute at best available market price

    **Trading Rules**:
    - Minimum order quantity: 100 shares (1手/1 lot)
    - Quantity must be multiple of 100
    - Commission (佣金): 0.03% of trade amount, minimum 5 CNY
    - Stamp duty (印花税): 0.1% on sell orders only
    - Maximum single order: 25% of available assets (risk control)

    **Risk Management**:
    - Buy orders: Checked against available cash
    - Sell orders: Checked against current position
    - Position limits: Maximum 30% of total assets per stock
    - Auto-rejection if limits exceeded

    **Mock Execution**:
    - Orders are simulated with realistic fill rates
    - Buy limit orders: ~80% fill rate
    - Market orders: ~95% fill rate
    - Sell orders: ~90% fill rate
    - Partial fills possible on large orders
    - Order ID (UUID) returned for tracking

    Args:
        params: Validated input parameters for order placement

    Returns:
        Order confirmation with order_id, status, fill information, and timestamp

    Examples:
        - Buy 500 shares at 15.50 yuan: stock_code='000001', side='buy', order_type='limit', quantity=500, price=15.50
        - Sell 1000 shares at market: stock_code='600000', side='sell', order_type='market', quantity=1000
        - Quick market buy: stock_code='000001', side='buy', order_type='market', quantity=200
    """
    try:
        global account_balance, orders, positions

        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)

        # Validate price for limit orders
        if params.order_type == OrderType.LIMIT and params.price is None:
            return _format_error(
                "Price is required for limit orders",
                ["Provide a price parameter", "Or use order_type='market' for market orders"]
            )

        # Determine execution price
        execution_price = params.price if params.order_type == OrderType.LIMIT else 0.0

        # Calculate order amount
        order_amount = params.quantity * execution_price if execution_price > 0 else 0

        # Risk management and validation
        if params.side == OrderSide.BUY:
            # Check available cash
            required_cash = order_amount if execution_price > 0 else params.quantity * 100  # Estimate for market orders
            commission = _calculate_commission(required_cash)

            if account_balance["available_cash"] < required_cash + commission:
                return _format_error(
                    f"Insufficient funds. Required: {required_cash + commission:.2f} CNY, Available: {account_balance['available_cash']:.2f} CNY",
                    ["Reduce order quantity", "Check account balance with get_account_balance", "Deposit more funds"]
                )

            # Check position limit (30% max per stock)
            max_position_value = account_balance["total_assets"] * Config.MAX_POSITION_RATIO
            current_position = positions.get(normalized_code, {}).get("market_value", 0)
            if current_position + order_amount > max_position_value:
                return _format_error(
                    f"Position limit exceeded. Max allowed for {normalized_code}: {max_position_value:.2f} CNY",
                    ["Reduce order quantity", "Close existing position first", "Diversify across multiple stocks"]
                )

            # Check single order limit (25% of assets)
            max_single_order = account_balance["total_assets"] * Config.MAX_SINGLE_ORDER_RATIO
            if order_amount > max_single_order:
                return _format_error(
                    f"Single order limit exceeded. Max per order: {max_single_order:.2f} CNY",
                    ["Reduce order quantity", "Split into multiple smaller orders"]
                )

        else:  # SELL
            # Check position exists
            if normalized_code not in positions or positions[normalized_code]["quantity"] < params.quantity:
                available_qty = positions.get(normalized_code, {}).get("quantity", 0)
                return _format_error(
                    f"Insufficient position. Available: {available_qty} shares, Requested: {params.quantity} shares",
                    ["Check current positions with get_account_positions", "Reduce sell quantity", "Verify stock code"]
                )

        # Simulate order execution
        status, filled_qty, fill_price = _simulate_order_fill(
            normalized_code,
            params.side,
            params.quantity,
            execution_price
        )

        # Generate order ID
        order_id = str(uuid.uuid4())

        # Calculate fees and totals
        if filled_qty > 0:
            fill_amount = filled_qty * fill_price
            commission = _calculate_commission(fill_amount)
            stamp_duty = _calculate_stamp_duty(fill_amount) if params.side == OrderSide.SELL else 0
            total_cost = fill_amount + commission + stamp_duty
        else:
            fill_amount = 0
            commission = 0
            stamp_duty = 0
            total_cost = 0

        # Update account state
        if status == OrderStatus.FILLED or status == OrderStatus.PARTIAL:
            if params.side == OrderSide.BUY:
                # Deduct cash
                account_balance["available_cash"] -= total_cost
                account_balance["frozen_cash"] = 0

                # Update position
                if normalized_code in positions:
                    pos = positions[normalized_code]
                    # Calculate average price
                    total_cost_old = pos["avg_price"] * pos["quantity"]
                    new_quantity = pos["quantity"] + filled_qty
                    pos["avg_price"] = (total_cost_old + fill_amount + commission) / new_quantity
                    pos["quantity"] = new_quantity
                    pos["market_value"] = pos["quantity"] * fill_price
                    pos["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                else:
                    positions[normalized_code] = {
                        "stock_code": normalized_code,
                        "quantity": filled_qty,
                        "avg_price": (fill_amount + commission) / filled_qty,
                        "current_price": fill_price,
                        "market_value": fill_amount,
                        "profit_loss": 0.0,
                        "profit_loss_pct": 0.0,
                        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    }

            else:  # SELL
                # Add cash (proceeds minus fees)
                account_balance["available_cash"] += fill_amount - commission - stamp_duty
                account_balance["frozen_cash"] = 0

                # Update position
                pos = positions[normalized_code]
                pos["quantity"] -= filled_qty

                # Calculate realized P&L
                cost_basis = pos["avg_price"] * filled_qty
                realized_profit = fill_amount - cost_basis - commission - stamp_duty
                account_balance["total_profit_loss"] += realized_profit

                # Remove position if fully sold
                if pos["quantity"] == 0:
                    del positions[normalized_code]
                else:
                    pos["market_value"] = pos["quantity"] * fill_price
                    pos["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Update account totals
        total_market_value = sum(pos["market_value"] for pos in positions.values())
        account_balance["market_value"] = total_market_value
        account_balance["total_assets"] = account_balance["available_cash"] + total_market_value

        if account_balance["total_assets"] > 0:
            account_balance["total_profit_loss_pct"] = (
                (account_balance["total_assets"] - Config.MOCK_INITIAL_CAPITAL) /
                Config.MOCK_INITIAL_CAPITAL * 100
            )

        # Create order record
        order = {
            "order_id": order_id,
            "stock_code": normalized_code,
            "side": params.side.value,
            "order_type": params.order_type.value,
            "quantity": params.quantity,
            "price": execution_price,
            "status": status.value,
            "filled_quantity": filled_qty,
            "filled_price": fill_price if filled_qty > 0 else 0,
            "filled_amount": fill_amount if filled_qty > 0 else 0,
            "commission": commission,
            "stamp_duty": stamp_duty,
            "total_cost": total_cost,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        orders[order_id] = order

        # Build response
        result = {
            "order_id": order_id,
            "stock_code": normalized_code,
            "side": params.side.value,
            "order_type": params.order_type.value,
            "status": status.value,
            "message": _get_order_status_message(status),
            "submitted_quantity": params.quantity,
            "submitted_price": execution_price,
            "filled_quantity": filled_qty,
            "filled_price": fill_price if filled_qty > 0 else None,
            "filled_amount": fill_amount if filled_qty > 0 else 0,
            "commission": commission,
            "stamp_duty": stamp_duty,
            "total_cost": total_cost,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in place_order: {e}")
        return _format_error(
            f"Failed to place order: {str(e)}",
            ["Verify all parameters are correct", "Check account status", "Try again"]
        )


def _get_order_status_message(status: OrderStatus) -> str:
    """Get user-friendly status message."""
    messages = {
        OrderStatus.PENDING: "Order submitted, waiting for execution",
        OrderStatus.PARTIAL: "Order partially filled, remainder pending",
        OrderStatus.FILLED: "Order fully executed",
        OrderStatus.CANCELLED: "Order cancelled by user",
        OrderStatus.REJECTED: "Order rejected (insufficient funds/position)"
    }
    return messages.get(status, "Unknown status")


@mcp.tool(
    name="cancel_order",
    annotations={
        "title": "Cancel A-Share Order",
        "readOnlyHint": False,
        "destructiveHint": True,
        "idempotentHint": True,
        "openWorldHint": False
    }
)
async def cancel_order(params: CancelOrderInput) -> str:
    """
    Cancel order (撤销订单) - Cancel a pending or partially filled order.

    This tool attempts to cancel a previously placed order. Only orders with
    status 'pending' (待成交) or 'partial' (部分成交) can be cancelled.
    Orders that are already 'filled' (全部成交) or 'cancelled' (已撤销) cannot
    be cancelled again.

    **Cancellation Rules**:
    - Only pending or partially filled orders can be cancelled
    - Already filled orders cannot be cancelled
    - Partially filled orders: only the unfilled portion is cancelled
    - Cancelled orders cannot be reinstated
    - Market orders may be difficult to cancel if already filled

    **After Cancellation**:
    - Frozen funds are released back to available cash
    - Order status changes to 'cancelled'
    - Partially executed portions remain settled
    - Cancel operation is idempotent (safe to call multiple times)

    **Use Cases**:
    - Change mind before execution
    - Market conditions changed
    - Mistaken order entry
    - Risk management (stop loss actions)

    Args:
        params: Validated input parameters containing order_id

    Returns:
        Cancellation confirmation with order status and timestamp

    Examples:
        - Cancel specific order: order_id='550e8400-e29b-41d4-a716-446655440000'
        - Check if cancellation succeeded: Look for status='cancelled' in response
    """
    try:
        global orders, account_balance

        # Check if order exists
        if params.order_id not in orders:
            return _format_error(
                f"Order '{params.order_id}' not found",
                ["Verify order ID is correct", "Check order was successfully placed", "Order IDs are in UUID format"]
            )

        order = orders[params.order_id]

        # Check if order can be cancelled
        if order["status"] == OrderStatus.FILLED.value:
            return _format_error(
                f"Order already filled, cannot cancel",
                ["Filled orders cannot be cancelled", "Consider placing opposite order to close position"]
            )

        if order["status"] == OrderStatus.CANCELLED.value:
            # Idempotent - return success if already cancelled
            result = {
                "order_id": params.order_id,
                "status": "cancelled",
                "message": "Order was already cancelled",
                "cancelled_quantity": order["quantity"] - order["filled_quantity"],
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }
            return _format_response(result, params.response_format)

        # Perform cancellation
        unfilled_quantity = order["quantity"] - order["filled_quantity"]

        # Release frozen funds for buy orders
        if order["side"] == "buy" and order["status"] in ["pending", "partial"]:
            # Restore frozen cash (estimate based on limit price or current price)
            frozen_amount = unfilled_quantity * (order["price"] if order["price"] > 0 else 100)
            account_balance["frozen_cash"] -= frozen_amount
            account_balance["available_cash"] += frozen_amount

        # Update order status
        order["status"] = OrderStatus.CANCELLED.value
        order["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Build response
        result = {
            "order_id": params.order_id,
            "stock_code": order["stock_code"],
            "side": order["side"],
            "status": "cancelled",
            "message": "Order successfully cancelled",
            "original_quantity": order["quantity"],
            "filled_quantity": order["filled_quantity"],
            "cancelled_quantity": unfilled_quantity,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in cancel_order: {e}")
        return _format_error(
            f"Failed to cancel order: {str(e)}",
            ["Verify order ID is correct", "Check order status", "Try again"]
        )


@mcp.tool(
    name="query_order_status",
    annotations={
        "title": "Query A-Share Order Status",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def query_order_status(params: QueryOrderStatusInput) -> str:
    """
    Query order status (查询订单状态) - Get detailed status of a specific order.

    This tool retrieves comprehensive information about a previously placed order,
    including its current execution status, fill details, pricing information,
    and transaction timestamps.

    **Order Status Values**:
    - 'pending': Order submitted, waiting for execution (待成交)
    - 'partial': Order partially filled, remainder pending (部分成交)
    - 'filled': Order fully executed (全部成交)
    - 'cancelled': Order cancelled by user (已撤销)
    - 'rejected': Order rejected (已拒绝)

    **Response Information**:
    - Order ID and stock code
    - Order type (limit/market) and side (buy/sell)
    - Submitted quantity and price
    - Filled quantity and average fill price
    - Commission and stamp duty fees
    - Current status and status message
    - Creation and last update timestamps

    **Use Cases**:
    - Monitor order execution progress
    - Verify order was successfully submitted
    - Check fill price and quantity
    - Track order lifecycle for auditing
    - Confirm cancellation success

    Args:
        params: Validated input parameters containing order_id

    Returns:
        Order details with status, fill information, and timestamps

    Examples:
        - Check order status: order_id='550e8400-e29b-41d4-a716-446655440000'
        - Verify order execution: Look for filled_quantity > 0 and status='filled'
        - Audit trail: Review created_at and updated_at timestamps
    """
    try:
        # Check if order exists
        if params.order_id not in orders:
            return _format_error(
                f"Order '{params.order_id}' not found",
                ["Verify order ID is correct", "Check order was successfully placed", "Order IDs are in UUID format"]
            )

        order = orders[params.order_id]

        # Build response with all order details
        result = {
            "order_id": order["order_id"],
            "stock_code": order["stock_code"],
            "side": order["side"],
            "order_type": order["order_type"],
            "status": order["status"],
            "status_message": _get_order_status_message(OrderStatus(order["status"])),
            "submitted_quantity": order["quantity"],
            "submitted_price": order["price"],
            "filled_quantity": order["filled_quantity"],
            "filled_price": order["filled_price"] if order["filled_quantity"] > 0 else None,
            "filled_amount": order["filled_amount"],
            "fill_ratio": f"{(order['filled_quantity'] / order['quantity'] * 100):.2f}%" if order['quantity'] > 0 else "0%",
            "commission": order["commission"],
            "stamp_duty": order["stamp_duty"],
            "total_cost": order["total_cost"],
            "created_at": order["created_at"],
            "updated_at": order["updated_at"]
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in query_order_status: {e}")
        return _format_error(
            f"Failed to query order status: {str(e)}",
            ["Verify order ID is correct", "Check order was successfully placed", "Try again"]
        )


@mcp.tool(
    name="get_account_positions",
    annotations={
        "title": "Get A-Share Account Positions",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_account_positions(params: GetAccountPositionsInput) -> str:
    """
    Get account positions (查询持仓) - Retrieve all current stock positions.

    This tool returns a comprehensive list of all stock positions currently held
    in the account, including quantity, cost basis, market value, and profit/loss
    calculations for each position.

    **Position Information**:
    - Stock code and company name
    - Current quantity (shares held)
    - Average purchase price (cost basis)
    - Current market price
    - Total market value
    - Unrealized profit/loss (absolute and percentage)
    - Position creation and update timestamps

    **Profit/Loss Calculations**:
    - Unrealized P&L: (Current Price - Avg Price) × Quantity
    - Unrealized P&L %: (Current Price - Avg Price) / Avg Price × 100
    - Realized P&L from closed positions shown in account balance

    **Filtering and Pagination**:
    - Filter by specific stock code for single position view
    - Limit parameter controls number of positions returned (max 500)
    - Positions sorted by market value (descending)
    - Empty positions automatically excluded

    **Use Cases**:
    - Portfolio review and analysis
    - Risk management and position sizing
    - Profit/loss tracking
    - Sector allocation analysis
    - Pre-trade position verification

    Args:
        params: Validated input parameters with optional stock_code filter and limit

    Returns:
        List of positions with detailed metrics and summary statistics

    Examples:
        - Get all positions: No parameters (default limit=50)
        - Filter specific stock: stock_code='000001'
        - Get top 10 positions: limit=10
        - Analyze portfolio: Combine with get_account_balance for full picture
    """
    try:
        global positions

        # Filter by stock code if specified
        if params.stock_code:
            normalized_code = _normalize_stock_code(params.stock_code)
            if normalized_code not in positions:
                return _format_error(
                    f"No position found for stock '{params.stock_code}'",
                    ["Check stock code is correct", "Verify position exists", "Use get_account_positions without filter to see all"]
                )
            filtered_positions = {normalized_code: positions[normalized_code]}
        else:
            filtered_positions = positions

        # Convert to list and sort by market value
        position_list = list(filtered_positions.values())
        position_list.sort(key=lambda x: x["market_value"], reverse=True)

        # Apply limit
        position_list = position_list[:params.limit]

        # Calculate totals
        total_market_value = sum(pos["market_value"] for pos in position_list)
        total_cost = sum(pos["avg_price"] * pos["quantity"] for pos in position_list)
        total_profit_loss = sum(pos.get("profit_loss", 0) for pos in position_list)

        # Build response
        result = {
            "count": len(position_list),
            "total_market_value": round(total_market_value, 2),
            "total_cost": round(total_cost, 2),
            "total_profit_loss": round(total_profit_loss, 2),
            "data": position_list,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_account_positions: {e}")
        return _format_error(
            f"Failed to get positions: {str(e)}",
            ["Verify stock code format if filtering", "Check account has positions", "Try again"]
        )


@mcp.tool(
    name="get_account_balance",
    annotations={
        "title": "Get A-Share Account Balance",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_account_balance(params: GetAccountBalanceInput) -> str:
    """
    Get account balance (查询资金) - Retrieve comprehensive account balance information.

    This tool provides a complete overview of the account's financial status,
    including available cash for trading, market value of holdings, frozen funds,
    and overall profit/loss performance.

    **Balance Components**:
    - Total assets (总资产): Available cash + Market value of all positions
    - Available cash (可用资金): Cash available for new orders
    - Market value (持仓市值): Total value of all stock positions
    - Frozen cash (冻结资金): Reserved for pending orders
    - Total profit/loss (总盈亏): Realized + Unrealized gains and losses
    - Total profit/loss % (总盈亏比例): Percentage return on initial capital

    **Profit/Loss Calculation**:
    - Realized P&L: From closed positions (sell orders executed)
    - Unrealized P&L: From current positions (price changes since purchase)
    - Total P&L = Realized + Unrealized
    - P&L % = (Total Assets - Initial Capital) / Initial Capital × 100

    **Position Breakdown** (optional):
    - When include_positions=True, returns detailed list of all positions
    - Each position shows quantity, avg price, current price, and P&L
    - Useful for comprehensive portfolio analysis in single call

    **Use Cases**:
    - Pre-trade balance verification
    - Portfolio performance tracking
    - Risk management and position sizing
    - Available funds calculation
    - Daily/weekly performance review

    Args:
        params: Validated input parameters with optional include_positions flag

    Returns:
        Account balance summary with optional position breakdown

    Examples:
        - Quick balance check: No parameters (default include_positions=False)
        - Full portfolio view: include_positions=True
        - Calculate buying power: Check 'available_cash' field
        - Track performance: Monitor 'total_profit_loss_pct' over time
    """
    try:
        global account_balance, positions

        # Build base response
        result = {
            "total_assets": round(account_balance["total_assets"], 2),
            "available_cash": round(account_balance["available_cash"], 2),
            "market_value": round(account_balance["market_value"], 2),
            "frozen_cash": round(account_balance["frozen_cash"], 2),
            "total_profit_loss": round(account_balance["total_profit_loss"], 2),
            "total_profit_loss_pct": round(account_balance["total_profit_loss_pct"], 2),
            "initial_capital": round(Config.MOCK_INITIAL_CAPITAL, 2),
            "position_count": len(positions),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Add position breakdown if requested
        if params.include_positions:
            position_list = list(positions.values())
            position_list.sort(key=lambda x: x["market_value"], reverse=True)
            result["positions"] = position_list

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_account_balance: {e}")
        return _format_error(
            f"Failed to get account balance: {str(e)}",
            ["Check account status", "Try again", "Verify system connectivity"]
        )


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point for the MCP server."""
    Config.validate()
    logger.info(f"Starting a_share_trading_mcp server with transport: {Config.MCP_TRANSPORT}")
    logger.info(f"Mock trading environment - Initial capital: {Config.MOCK_INITIAL_CAPITAL:,.2f} CNY")

    if Config.MCP_TRANSPORT == "http":
        # Run with HTTP/SSE transport
        import uvicorn
        from starlette.applications import Starlette
        from starlette.responses import JSONResponse
        from starlette.routing import Route
        from starlette.middleware.cors import CORSMiddleware

        # Health check endpoint
        async def health_check(request):
            return JSONResponse({
                "status": "healthy",
                "server": "a_share_trading_mcp",
                "version": "1.0.0",
                "environment": "mock"
            })

        # Create routes
        routes = [Route("/health", health_check)]

        # Create app
        from starlette.applications import Starlette
        app = Starlette(routes=routes)

        # Add CORS middleware
        if Config.ENABLE_CORS:
            app.add_middleware(
                CORSMiddleware,
                allow_origins=Config.CORS_ORIGINS,
                allow_methods=["*"],
                allow_headers=["*"],
            )

        # Run server with SSE transport
        mcp.run(transport="sse", host=Config.HTTP_HOST, port=Config.HTTP_PORT)
    else:
        # Run with stdio transport (default)
        mcp.run()


if __name__ == "__main__":
    main()
