#!/usr/bin/env python3
"""
A-Share Market Data MCP Server.

Provides real-time quotes, K-line data, technical indicators, and fund flow
analysis for Chinese A-share stocks through MCP protocol and HTTP service.
"""
import asyncio
import json
import logging
import time
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from diskcache import Cache
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator, ConfigDict

from config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("a_share_market_data_mcp")

# Initialize cache
cache = Cache(str(Config.CACHE_DIR))

# Module-level constants
CHARACTER_LIMIT = Config.CHARACTER_LIMIT
DEFAULT_TIMEOUT = Config.DEFAULT_TIMEOUT

# Initialize FastMCP server
mcp = FastMCP("a_share_market_data_mcp")


# ============================================================================
# Enums
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class KlinePeriod(str, Enum):
    """K-line period types."""
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class PriceAdjust(str, Enum):
    """Price adjustment types."""
    QFQ = "qfq"  # Forward adjusted (前复权)
    HFQ = "hfq"  # Backward adjusted (后复权)
    NONE = "none"  # Unadjusted (不复权)


class TechIndicator(str, Enum):
    """Technical indicator types."""
    MA = "ma"
    MACD = "macd"
    RSI = "rsi"
    KDJ = "kdj"
    BOLL = "boll"
    CCI = "cci"
    ATR = "atr"
    VOLUME_MA = "volume_ma"


class Market(str, Enum):
    """Market types."""
    SH = "sh"  # Shanghai
    SZ = "sz"  # Shenzhen
    ALL = "all"  # All A-shares


# ============================================================================
# Pydantic Input Models
# ============================================================================

class RealtimeQuoteInput(BaseModel):
    """Input model for getting real-time stock quote."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000') or symbol with exchange prefix (e.g., 'sz000001', 'sh600000'). Examples: '000001' (平安银行), '600000' (浦发银行)",
        min_length=4,
        max_length=10
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' for machine-readable data, 'markdown' for formatted table"
    )


class KlineDataInput(BaseModel):
    """Input model for getting K-line data."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000') or symbol with exchange prefix",
        min_length=4,
        max_length=10
    )
    period: KlinePeriod = Field(
        default=KlinePeriod.DAILY,
        description="K-line period: 'daily' (日线), 'weekly' (周线), 'monthly' (月线)"
    )
    start_date: Optional[str] = Field(
        default=None,
        description="Start date in YYYYMMDD format (e.g., '20240101'). Defaults to 1 year ago",
        pattern=r'^\d{8}$'
    )
    end_date: Optional[str] = Field(
        default=None,
        description="End date in YYYYMMDD format (e.g., '20241231'). Defaults to today",
        pattern=r'^\d{8}$'
    )
    adjust: PriceAdjust = Field(
        default=PriceAdjust.QFQ,
        description="Price adjustment: 'qfq' (前复权), 'hfq' (后复权), 'none' (不复权)"
    )
    limit: int = Field(
        default=250,
        description="Maximum number of trading days to return (default: 250, max: 1000)",
        ge=1,
        le=1000
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class TechIndicatorInput(BaseModel):
    """Input model for getting technical indicators."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000') or symbol with exchange prefix",
        min_length=4,
        max_length=10
    )
    indicator: TechIndicator = Field(
        ...,
        description="Technical indicator type: 'ma' (移动平均), 'macd', 'rsi', 'kdj', 'boll' (布林带), 'cci', 'atr', 'volume_ma' (量均线)"
    )
    period: int = Field(
        default=14,
        description="Period for indicator calculation (default: 14, common values: 5, 10, 20, 60, 120)",
        ge=1,
        le=250
    )
    limit: int = Field(
        default=100,
        description="Maximum number of data points to return (default: 100, max: 500)",
        ge=1,
        le=500
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class BatchQueryInput(BaseModel):
    """Input model for batch querying real-time quotes."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_codes: List[str] = Field(
        ...,
        description="List of stock codes (6 digits each, max 50). Examples: ['000001', '600000', 'sz000001']",
        min_length=1,
        max_length=50
    )
    fields: Optional[List[str]] = Field(
        default=None,
        description="Specific fields to return. Available: ['code', 'name', 'price', 'change', 'change_pct', 'volume', 'amount', 'high', 'low']. Returns all if not specified",
        max_length=10
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class FundFlowInput(BaseModel):
    """Input model for getting individual stock fund flow."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    stock_code: str = Field(
        ...,
        description="6-digit stock code (e.g., '000001', '600000') or symbol with exchange prefix",
        min_length=4,
        max_length=10
    )
    days: int = Field(
        default=5,
        description="Number of trading days to retrieve (default: 5, max: 100)",
        ge=1,
        le=100
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class IndustryFlowInput(BaseModel):
    """Input model for getting industry fund flow."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    industry_code: Optional[str] = Field(
        default=None,
        description="Industry/sector code (e.g., 'BK0427' for 银行). If not specified, returns all industries ranking",
        min_length=1,
        max_length=10
    )
    market: Market = Field(
        default=Market.ALL,
        description="Market: 'sh' (上海), 'sz' (深圳), 'all' (全部A股)"
    )
    limit: int = Field(
        default=30,
        description="Number of top industries to return (default: 30, max: 100)",
        ge=1,
        le=100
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
    code = stock_code.lower().strip()
    # Remove exchange prefix
    if code.startswith(('sz', 'sh')):
        code = code[2:]
    # Ensure 6 digits
    if len(code) != 6 or not code.isdigit():
        raise ValueError(f"Invalid stock code format: '{stock_code}'. Expected 6 digits or 8 digits with exchange prefix.")
    return code


def _convert_to_akshare_symbol(stock_code: str) -> str:
    """Convert normalized code to AKShare symbol format."""
    if stock_code.startswith('6'):
        return f"sh{stock_code}"
    else:
        return f"sz{stock_code}"


def _get_stock_name(stock_code: str, df=None) -> str:
    """Get stock name from code."""
    try:
        if df is not None:
            matching = df[df['代码'] == stock_code]
            if not matching.empty:
                return matching['名称'].values[0]
        import akshare as ak
        spot_df = ak.stock_zh_a_spot_em()
        matching = spot_df[spot_df['代码'] == stock_code]
        if not matching.empty:
            return matching['名称'].values[0]
    except Exception as e:
        logger.warning(f"Failed to get stock name for {stock_code}: {e}")
    return ""


def _get_cached_data(key: str, ttl: int) -> Optional[Any]:
    """Get data from cache if available and not expired."""
    if not Config.ENABLE_CACHE:
        return None
    cached_item = cache.get(key)
    if cached_item:
        data, timestamp = cached_item
        age = time.time() - timestamp
        if age < ttl:
            logger.info(f"Cache hit for key: {key}")
            return data
        else:
            cache.delete(key)
    return None


def _set_cached_data(key: str, data: Any):
    """Store data in cache with timestamp."""
    if not Config.ENABLE_CACHE:
        return
    cache.set(key, (data, time.time()))
    logger.info(f"Cached data with key: {key}")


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
            data["message"] = f"Response truncated to {CHARACTER_LIMIT} characters. Use 'limit' parameter or filters to get more specific results."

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
        if "has_more" in data and data["has_more"]:
            lines.append("**Note**: More data available. Use 'limit' parameter to adjust.")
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


def _handle_api_error(e: Exception) -> str:
    """Consistent error formatting across all tools."""
    if isinstance(e, httpx.HTTPStatusError):
        if e.response.status_code == 404:
            return _format_error("Resource not found. Please check the stock code.", ["Verify stock code format (6 digits)", "Try with exchange prefix (sz000001, sh600000)"])
        elif e.response.status_code == 429:
            return _format_error("Rate limit exceeded. Please wait before making more requests.", ["Wait a few seconds before retrying", "Use batch query to reduce API calls"])
        return _format_error(f"API request failed with status {e.response.status_code}", ["Check network connection", "Try again later"])
    elif isinstance(e, httpx.TimeoutException):
        return _format_error("Request timed out. Please try again.", ["Check network connection", "Try again in a few moments"])
    elif isinstance(e, ValueError):
        return _format_error(f"Invalid input: {str(e)}", ["Check parameter values and formats", "Refer to tool documentation"])
    return _format_error(f"Unexpected error: {str(e)}", ["Try again", "Verify inputs", "Check data source availability"])


# ============================================================================
# Technical Indicator Calculation Helpers
# ============================================================================

def _calculate_ma(price_data: List[Dict], period: int) -> List[Dict]:
    """Calculate Simple Moving Average."""
    import pandas as pd
    df = pd.DataFrame(price_data)
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date')
    df['ma'] = df['close'].rolling(window=period).mean()
    df['ma_pct_change'] = ((df['close'] - df['ma']) / df['ma'] * 100).round(2)

    result = []
    for _, row in df.iterrows():
        if not pd.isna(row['ma']):
            result.append({
                "date": row['date'].strftime("%Y-%m-%d"),
                "price": round(row['close'], 2),
                f"ma{period}": round(row['ma'], 2),
                "pct_change": round(row['ma_pct_change'], 2),
                "signal": "买入" if row['close'] > row['ma'] else "卖出"
            })
    return result


def _calculate_macd(price_data: List[Dict]) -> List[Dict]:
    """Calculate MACD indicator."""
    import pandas as pd
    df = pd.DataFrame(price_data)
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date')

    ema12 = df['close'].ewm(span=12).mean()
    ema26 = df['close'].ewm(span=26).mean()
    dif = ema12 - ema26
    dea = dif.ewm(span=9).mean()
    macd = (dif - dea) * 2

    df['dif'] = dif
    df['dea'] = dea
    df['macd'] = macd
    df['signal'] = df.apply(
        lambda x: '金叉' if (x['dif'] > x['dea']) and (x['macd'] > 0)
        else ('死叉' if (x['dif'] < x['dea']) and (x['macd'] < 0) else '-'),
        axis=1
    )

    result = []
    for _, row in df.iterrows():
        if not pd.isna(row['macd']):
            result.append({
                "date": row['date'].strftime("%Y-%m-%d"),
                "dif": round(row['dif'], 3),
                "dea": round(row['dea'], 3),
                "macd": round(row['macd'], 3),
                "signal": row['signal']
            })
    return result


def _calculate_rsi(price_data: List[Dict], period: int) -> List[Dict]:
    """Calculate RSI (Relative Strength Index)."""
    import pandas as pd
    df = pd.DataFrame(price_data)
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date')

    delta = df['close'].diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / loss
    rsi = 100 - (100 / (1 + rs))

    df['rsi'] = rsi
    df['signal'] = df['rsi'].apply(
        lambda x: '超买' if x > 70 else ('超卖' if x < 30 else '中性')
    )

    result = []
    for _, row in df.iterrows():
        if not pd.isna(row['rsi']):
            result.append({
                "date": row['date'].strftime("%Y-%m-%d"),
                "rsi": round(row['rsi'], 2),
                "signal": row['signal']
            })
    return result


def _get_latest_signal(indicator_data: List[Dict], indicator_type: TechIndicator) -> Dict:
    """Get latest trading signal from indicator data."""
    if not indicator_data:
        return {"status": "无数据", "strength": "-", "date": "-"}

    latest = indicator_data[-1]
    signal_field = "signal" if "signal" in latest else "macd_signal"

    if indicator_type == TechIndicator.MACD:
        status = latest.get('signal', '-')
        strength = "强" if latest.get('macd', 0) > 0 else "弱"
    elif indicator_type == TechIndicator.RSI:
        status = latest.get('signal', '-')
        rsi_val = latest.get('rsi', 50)
        strength = "强" if rsi_val > 50 else "弱"
    else:
        status = latest.get('signal', '-')
        strength = "-"

    return {
        "status": status,
        "strength": strength,
        "date": latest.get('date', '-')
    }


def _get_indicator_params(indicator_type: TechIndicator, period: int) -> Dict:
    """Get indicator calculation parameters."""
    if indicator_type == TechIndicator.MA:
        return {"period": period}
    elif indicator_type == TechIndicator.MACD:
        return {"fast_period": 12, "slow_period": 26, "signal_period": 9}
    elif indicator_type == TechIndicator.RSI:
        return {"period": period}
    else:
        return {"period": period}


# ============================================================================
# MCP Tools
# ============================================================================

@mcp.tool(
    name="get_realtime_quote",
    annotations={
        "title": "Get A-Share Real-time Quote",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_realtime_quote(params: RealtimeQuoteInput) -> str:
    """
    Get real-time quote for a specific A-share stock.

    Retrieves current market data including price, change percentage, volume,
    turnover, and intraday high/low prices.

    Args:
        params: Validated input parameters containing stock_code and response_format

    Returns:
        Real-time quote data in requested format (JSON or Markdown)

    Examples:
        - Get quote for 平安银行: stock_code='000001'
        - Get quote with symbol: stock_code='sz000001'
        - Get JSON output: stock_code='600000', response_format='json'
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)

        # Check cache
        cache_key = f"realtime_{normalized_code}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_REALTIME)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch from AKShare
        import akshare as ak
        df = ak.stock_zh_a_spot_em()

        # Filter by stock code
        stock_data = df[df['代码'] == normalized_code]

        if stock_data.empty:
            return _format_error(
                f"Stock code '{params.stock_code}' not found.",
                ["Verify stock code is 6 digits (e.g., '000001', '600000')",
                 "Try with exchange prefix (sz000001, sh600000)",
                 "Check if stock is currently trading"]
            )

        # Extract relevant fields
        result = {
            "stock_code": normalized_code,
            "stock_name": stock_data['名称'].values[0],
            "current_price": float(stock_data['最新价'].values[0]),
            "change": float(stock_data['涨跌额'].values[0]),
            "change_percent": float(stock_data['涨跌幅'].values[0]),
            "volume": int(stock_data['成交量'].values[0]),
            "amount": float(stock_data['成交额'].values[0]),
            "high": float(stock_data['最高'].values[0]),
            "low": float(stock_data['最低'].values[0]),
            "open": float(stock_data['今开'].values[0]),
            "prev_close": float(stock_data['昨收'].values[0]),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "market": "上海" if normalized_code.startswith('6') else "深圳"
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_realtime_quote: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_kline_data",
    annotations={
        "title": "Get A-Share K-Line Data",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_kline_data(params: KlineDataInput) -> str:
    """
    Get historical K-line (candlestick) data for a specific A-share stock.

    Retrieves OHLC (Open, High, Low, Close) data with volume and turnover.

    Args:
        params: Validated input parameters for K-line data query

    Returns:
        K-line data with OHLC prices, volume, turnover, and calculated fields
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)
        # Note: stock_zh_a_hist expects just 6-digit code, no prefix needed

        # Fetch from AKShare
        import akshare as ak
        from datetime import datetime, timedelta

        # Build kwargs, only include dates if they are specified
        akshare_kwargs = {
            "symbol": normalized_code,  # Use 6-digit code directly
            "period": params.period.value,
            "adjust": params.adjust.value if params.adjust != PriceAdjust.NONE else ""
        }

        # If no dates specified, default to last 250 trading days (approx 1 year)
        if not params.start_date and not params.end_date:
            end_date = datetime.now()
            start_date = end_date - timedelta(days=365)  # Approx 250 trading days
            akshare_kwargs["start_date"] = start_date.strftime("%Y%m%d")
            akshare_kwargs["end_date"] = end_date.strftime("%Y%m%d")
        else:
            if params.start_date:
                akshare_kwargs["start_date"] = params.start_date
            if params.end_date:
                akshare_kwargs["end_date"] = params.end_date

        # Check cache (using actual dates including auto-generated ones)
        cache_key = f"kline_{normalized_code}_{params.period}_{params.adjust}_{akshare_kwargs.get('start_date', 'None')}_{akshare_kwargs.get('end_date', 'None')}_{params.limit}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_HISTORICAL)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        df = ak.stock_zh_a_hist(**akshare_kwargs)

        if df.empty:
            return _format_error(
                f"No K-line data found for stock '{params.stock_code}'.",
                ["Verify stock code is valid and trading", "Check date range format (YYYYMMDD)", "Try different period or adjustment type"]
            )

        # Apply limit
        df = df.head(params.limit)

        # Format data
        kline_data = []
        for _, row in df.iterrows():
            kline_data.append({
                "date": row['日期'].strftime("%Y-%m-%d"),
                "open": float(row['开盘']),
                "high": float(row['最高']),
                "low": float(row['最低']),
                "close": float(row['收盘']),
                "volume": int(row['成交量']),
                "amount": float(row['成交额'])
            })

        result = {
            "stock_code": normalized_code,
            "stock_name": _get_stock_name(normalized_code),
            "period": params.period.value,
            "adjust": params.adjust.value,
            "data": kline_data,
            "count": len(kline_data),
            "has_more": len(df) >= params.limit,
            "date_range": {
                "start": kline_data[0]['date'] if kline_data else None,
                "end": kline_data[-1]['date'] if kline_data else None
            }
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_kline_data: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_tech_indicator",
    annotations={
        "title": "Get A-Share Technical Indicator",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_tech_indicator(params: TechIndicatorInput) -> str:
    """
    Get technical indicator analysis for a specific A-share stock.

    Calculates and returns various technical indicators including moving averages,
    MACD, RSI, KDJ, Bollinger Bands, CCI, ATR, and volume moving averages.

    Args:
        params: Validated input parameters for technical indicator query

    Returns:
        Technical indicator values with trading signals and trend analysis
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)

        # Get historical price data (need extra data for calculation)
        kline_params = KlineDataInput(
            stock_code=params.stock_code,
            period=KlinePeriod.DAILY,
            limit=params.limit + 50,  # Get extra data for calculation
            response_format=ResponseFormat.JSON
        )

        # Get K-line data by calling the tool internally
        kline_result_str = await get_kline_data(kline_params)
        kline_data = json.loads(kline_result_str)

        if kline_data.get("error") or not kline_data.get("data"):
            return _format_error(
                f"Insufficient price data to calculate {params.indicator.value}.",
                ["Verify stock code is valid", "Check if stock has sufficient trading history"]
            )

        # Calculate indicator
        price_data = kline_data["data"]

        if params.indicator == TechIndicator.MA:
            indicator_data = _calculate_ma(price_data, params.period)
        elif params.indicator == TechIndicator.MACD:
            indicator_data = _calculate_macd(price_data)
        elif params.indicator == TechIndicator.RSI:
            indicator_data = _calculate_rsi(price_data, params.period)
        else:
            # For other indicators, return a placeholder
            return _format_error(
                f"Indicator '{params.indicator.value}' is not yet implemented.",
                ["Available indicators: ma, macd, rsi", "More indicators coming soon"]
            )

        result = {
            "stock_code": normalized_code,
            "stock_name": kline_data.get("stock_name", ""),
            "indicator": params.indicator.value,
            "parameters": _get_indicator_params(params.indicator, params.period),
            "data": indicator_data,
            "latest_signal": _get_latest_signal(indicator_data, params.indicator),
            "count": len(indicator_data)
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_tech_indicator: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="batch_query_quotes",
    annotations={
        "title": "Batch Query A-Share Real-time Quotes",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def batch_query_quotes(params: BatchQueryInput) -> str:
    """
    Batch query real-time quotes for multiple A-share stocks in a single call.

    Efficiently retrieves current market data for up to 50 stocks simultaneously.

    Args:
        params: Validated input parameters for batch query

    Returns:
        Batch quote data with success/failure counts and timestamp
    """
    try:
        if len(params.stock_codes) > 50:
            return _format_error(
                f"Maximum 50 stock codes allowed. You provided {len(params.stock_codes)}.",
                ["Split into multiple batches of 50 or fewer stocks"]
            )

        # Normalize all stock codes
        normalized_codes = [_normalize_stock_code(code) for code in params.stock_codes]

        # Fetch all stock data from AKShare
        import akshare as ak
        df = ak.stock_zh_a_spot_em()

        # Filter by requested stock codes
        filtered_df = df[df['代码'].isin(normalized_codes)]

        if filtered_df.empty:
            return _format_error(
                f"No matching stocks found for provided codes.",
                ["Verify stock codes are 6 digits (e.g., '000001', '600000')", "Check if stocks are currently trading"]
            )

        # Process results
        results = []
        failed_codes = []

        for code in normalized_codes:
            stock_data = filtered_df[filtered_df['代码'] == code]
            if stock_data.empty:
                failed_codes.append(code)
                continue

            quote_data = {
                "stock_code": code,
                "stock_name": stock_data['名称'].values[0],
                "current_price": float(stock_data['最新价'].values[0]),
                "change": float(stock_data['涨跌额'].values[0]),
                "change_percent": float(stock_data['涨跌幅'].values[0]),
                "volume": int(stock_data['成交量'].values[0]),
                "amount": float(stock_data['成交额'].values[0]),
                "high": float(stock_data['最高'].values[0]),
                "low": float(stock_data['最低'].values[0]),
                "open": float(stock_data['今开'].values[0]),
                "prev_close": float(stock_data['昨收'].values[0]),
                "market": "上海" if code.startswith('6') else "深圳"
            }

            # Filter fields if specified
            if params.fields:
                quote_data = {k: v for k, v in quote_data.items() if k in params.fields or k == 'stock_code'}

            results.append(quote_data)

        result = {
            "total": len(params.stock_codes),
            "successful": len(results),
            "failed": len(failed_codes),
            "data": results,
            "failed_codes": failed_codes if failed_codes else None,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in batch_query_quotes: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_fund_flow",
    annotations={
        "title": "Get A-Share Individual Stock Fund Flow",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_fund_flow(params: FundFlowInput) -> str:
    """
    Get fund flow data for a specific A-share stock.

    Retrieves capital flow information including main fund inflow/outflow,
    breakdown by fund size (super-large, large, medium, small), and ranking.

    Args:
        params: Validated input parameters for fund flow query

    Returns:
        Fund flow data with main net inflow, fund size breakdown, and ranking
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)
        # Determine market: 6=shanghai, 0/3=sz
        market = 'sh' if normalized_code.startswith('6') else 'sz'

        # Check cache
        cache_key = f"fund_flow_{normalized_code}_{params.days}"
        cached_data = _get_cached_data(cache_key, 300)  # 5 min cache
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch fund flow data from AKShare
        import akshare as ak

        # AKShare individual fund flow API
        try:
            df = ak.stock_individual_fund_flow(stock=normalized_code, market=market)
        except Exception:
            # If individual fund flow fails, try alternative
            return _format_error(
                f"Fund flow data not available for stock '{params.stock_code}'.",
                ["Stock may be suspended or delisted", "Data source may be temporarily unavailable", "Try a different stock code"]
            )

        if df.empty:
            return _format_error(
                f"No fund flow data available for '{params.stock_code}'.",
                ["Check if stock is actively trading", "Try reducing the 'days' parameter"]
            )

        # Apply date limit
        df = df.head(params.days)

        # Format data
        fund_flow_data = []
        for _, row in df.iterrows():
            fund_flow_data.append({
                "date": str(row.get('日期', '')),
                "main_net_inflow": float(row.get('主力净流入-净额', 0)),
                "main_net_inflow_pct": float(row.get('主力净流入-净占比', 0)),
                "super_large_net_inflow": float(row.get('超大单净流入-净额', 0)),
                "large_net_inflow": float(row.get('大单净流入-净额', 0)),
                "medium_net_inflow": float(row.get('中单净流入-净额', 0)),
                "small_net_inflow": float(row.get('小单净流入-净额', 0))
            })

        # Calculate summary
        if fund_flow_data:
            total_inflow = sum(d['main_net_inflow'] for d in fund_flow_data)
            avg_inflow = total_inflow / len(fund_flow_data)
            trend = "持续流入" if avg_inflow > 0 else ("持续流出" if avg_inflow < 0 else "震荡")
        else:
            total_inflow = 0
            avg_inflow = 0
            trend = "无数据"

        result = {
            "stock_code": normalized_code,
            "stock_name": _get_stock_name(normalized_code),
            "data": fund_flow_data,
            "summary": {
                "avg_main_net_inflow": round(avg_inflow, 2),
                "total_main_net_inflow": round(total_inflow, 2),
                "trend": trend
            },
            "count": len(fund_flow_data)
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_fund_flow: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_industry_flow",
    annotations={
        "title": "Get A-Share Industry Fund Flow",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_industry_flow(params: IndustryFlowInput) -> str:
    """
    Get industry/sector fund flow ranking data.

    Retrieves capital flow across different industries/sectors, showing which
    sectors are attracting or losing capital.

    Args:
        params: Validated input parameters for industry fund flow query

    Returns:
        Industry fund flow ranking with main net inflow, leading stocks, and rank
    """
    try:
        # Check cache
        cache_key = f"industry_flow_{params.market}_{params.limit}"
        cached_data = _get_cached_data(cache_key, 300)  # 5 min cache
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch sector fund flow ranking from AKShare
        import akshare as ak

        try:
            df = ak.stock_sector_fund_flow_rank(symbol="行业资金流")
        except Exception:
            return _format_error(
                f"Industry fund flow data not available.",
                ["Market may be closed", "Data source temporarily unavailable", "Try again later"]
            )

        if df.empty:
            return _format_error(
                f"No industry fund flow data found.",
                ["Check if market is open", "Verify data source availability"]
            )

        # Filter by industry code if specified
        if params.industry_code:
            df = df[df.get('行业代码', '') == params.industry_code]
            if df.empty:
                return _format_error(
                    f"Industry code '{params.industry_code}' not found.",
                    ["Verify industry code format", "Try without specific industry code to see all"]
                )

        # Apply limit
        df = df.head(params.limit)

        # Format data
        industry_data = []
        for idx, row in df.iterrows():
            industry_data.append({
                "rank": idx + 1,
                "industry_code": str(row.get('行业代码', '')),
                "industry_name": str(row.get('行业名称', '')),
                "main_net_inflow": float(row.get('主力净流入', row.get('net_inflow', 0))),
                "main_net_inflow_pct": float(row.get('主力净流入占比', row.get('net_inflow_pct', 0))),
                "super_large_net_inflow": float(row.get('超大单净流入', row.get('net_inflow_super', 0))),
                "large_net_inflow": float(row.get('大单净流入', row.get('net_inflow_large', 0))),
                "leading_stocks": str(row.get('领涨股票', row.get('leading_stocks', '')))
            })

        result = {
            "market": params.market.value,
            "data": industry_data,
            "count": len(industry_data),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_industry_flow: {e}")
        return _handle_api_error(e)


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point for the MCP server."""
    Config.validate()
    logger.info(f"Starting a_share_market_data_mcp server with transport: {Config.MCP_TRANSPORT}")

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
                "server": "a_share_market_data_mcp",
                "version": "1.0.0"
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
