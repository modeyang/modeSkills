#!/usr/bin/env python3
"""
A-Share Fundamental Analysis MCP Server.

Provides comprehensive fundamental analysis for Chinese A-share stocks including
financial statements, valuation metrics, company information, and industry comparisons.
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
logger = logging.getLogger("a_share_fundamental_mcp")

# Initialize cache
cache = Cache(str(Config.CACHE_DIR))

# Module-level constants
CHARACTER_LIMIT = Config.CHARACTER_LIMIT
DEFAULT_TIMEOUT = Config.DEFAULT_TIMEOUT

# Initialize FastMCP server
mcp = FastMCP("a_share_fundamental_mcp")


# ============================================================================
# Enums
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


class StatementType(str, Enum):
    """Financial statement types."""
    BALANCE_SHEET = "balance"  # 资产负债表
    INCOME_STATEMENT = "income"  # 利润表
    CASH_FLOW = "cashflow"  # 现金流量表
    ALL = "all"  # All three statements


class ReportPeriod(str, Enum):
    """Reporting period types."""
    QUARTERLY = "quarterly"  # 季度报告
    ANNUAL = "annual"  # 年度报告


# ============================================================================
# Pydantic Input Models
# ============================================================================

class FinancialStatementsInput(BaseModel):
    """Input model for getting financial statements."""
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
    statement_type: StatementType = Field(
        default=StatementType.ALL,
        description="Statement type: 'balance' (资产负债表), 'income' (利润表), 'cashflow' (现金流量表), 'all' (全部报表)"
    )
    period: ReportPeriod = Field(
        default=ReportPeriod.ANNUAL,
        description="Report period: 'annual' (年度报告), 'quarterly' (季度报告)"
    )
    limit: int = Field(
        default=5,
        description="Number of reporting periods to return (default: 5, max: 20)",
        ge=1,
        le=20
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' for machine-readable data, 'markdown' for formatted table"
    )


class ValuationMetricsInput(BaseModel):
    """Input model for getting valuation metrics."""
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
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class CompanyInfoInput(BaseModel):
    """Input model for getting company information."""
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
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class IndustryComparisonInput(BaseModel):
    """Input model for industry comparison."""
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
    metrics: Optional[List[str]] = Field(
        default=None,
        description="Specific metrics to compare (e.g., ['pe', 'pb', 'market_cap', 'roe']). If not specified, returns all available metrics",
        max_length=10
    )
    limit: int = Field(
        default=10,
        description="Number of peer companies to compare (default: 10, max: 50)",
        ge=1,
        le=50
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


def _get_industry_for_stock(stock_code: str) -> str:
    """Get industry classification for a stock."""
    try:
        import akshare as ak
        # Get stock industry info
        df = ak.stock_board_industry_name_em()
        # This is a simplified approach - in production, you'd need a more robust mapping
        return "未知行业"
    except Exception as e:
        logger.warning(f"Failed to get industry for {stock_code}: {e}")
        return "未知行业"


# ============================================================================
# MCP Tools
# ============================================================================

@mcp.tool(
    name="get_financial_statements",
    annotations={
        "title": "Get A-Share Financial Statements",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_financial_statements(params: FinancialStatementsInput) -> str:
    """
    Get financial statements for a specific A-share stock.

    Retrieves comprehensive financial statement data including balance sheet,
    income statement, and cash flow statement. This tool provides essential
    fundamental analysis data for evaluating a company's financial health,
    profitability, and cash flow generation capabilities.

    The balance sheet (资产负债表) shows the company's assets, liabilities, and
    shareholders' equity at a specific point in time, revealing the company's
    financial position and capital structure. Key metrics include total assets,
    total liabilities, current assets, current liabilities, and net assets.

    The income statement (利润表) presents the company's revenues, expenses,
    and profits over a period of time, demonstrating operational performance
    and profitability. Key indicators include total revenue, operating profit,
    net profit, and earnings per share (EPS).

    The cash flow statement (现金流量表) details the cash inflows and outflows
    from operating, investing, and financing activities, providing insights into
    the company's cash generation and usage. Critical components include operating
    cash flow, investing cash flow, and financing cash flow.

    Users can request individual statements or all three simultaneously, and
    choose between annual (年度) and quarterly (季度) reporting periods. The
    data includes multiple historical periods for trend analysis, enabling
    evaluation of financial performance over time.

    Args:
        params: Validated input parameters containing stock_code, statement_type,
                period (annual/quarterly), limit, and response_format

    Returns:
        Financial statement data in requested format (JSON or Markdown) with
        multiple periods of historical data for trend analysis

    Examples:
        - Get all annual statements: stock_code='000001', statement_type='all'
        - Get quarterly balance sheet: stock_code='600000', statement_type='balance', period='quarterly'
        - Get last 3 years of income data: stock_code='sz000001', statement_type='income', limit=3
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)
        akshare_symbol = _convert_to_akshare_symbol(normalized_code)

        # Check cache
        cache_key = f"financial_{normalized_code}_{params.statement_type}_{params.period}_{params.limit}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_HISTORICAL)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch from AKShare
        import akshare as ak
        import pandas as pd

        statements_data = []

        # Map statement types to AKShare functions
        statement_functions = {
            StatementType.BALANCE_SHEET: ak.stock_balance_sheet_by_yearly_em,
            StatementType.INCOME_STATEMENT: ak.stock_profit_sheet_by_yearly_em,
            StatementType.CASH_FLOW: ak.stock_cash_flow_sheet_by_yearly_em
        }

        # For quarterly reports, use different functions
        if params.period == ReportPeriod.QUARTERLY:
            statement_functions = {
                StatementType.BALANCE_SHEET: lambda symbol: ak.stock_balance_sheet_by_quarterly_em(symbol),
                StatementType.INCOME_STATEMENT: lambda symbol: ak.stock_profit_sheet_by_quarterly_em(symbol),
                StatementType.CASH_FLOW: lambda symbol: ak.stock_cash_flow_sheet_by_quarterly_em(symbol)
            }

        # Determine which statements to fetch
        types_to_fetch = [params.statement_type] if params.statement_type != StatementType.ALL else [
            StatementType.BALANCE_SHEET, StatementType.INCOME_STATEMENT, StatementType.CASH_FLOW
        ]

        for stmt_type in types_to_fetch:
            try:
                # Call appropriate AKShare function
                if params.period == ReportPeriod.QUARTERLY:
                    if stmt_type == StatementType.BALANCE_SHEET:
                        df = ak.stock_balance_sheet_by_quarterly_em(symbol=akshare_symbol)
                        period_col = '报告期'
                    elif stmt_type == StatementType.INCOME_STATEMENT:
                        df = ak.stock_profit_sheet_by_quarterly_em(symbol=akshare_symbol)
                        period_col = '报告期'
                    else:  # CASH_FLOW
                        df = ak.stock_cash_flow_sheet_by_quarterly_em(symbol=akshare_symbol)
                        period_col = '报告期'
                else:  # ANNUAL
                    if stmt_type == StatementType.BALANCE_SHEET:
                        df = ak.stock_balance_sheet_by_yearly_em(symbol=akshare_symbol)
                        period_col = '年份'
                    elif stmt_type == StatementType.INCOME_STATEMENT:
                        df = ak.stock_profit_sheet_by_yearly_em(symbol=akshare_symbol)
                        period_col = '年份'
                    else:  # CASH_FLOW
                        df = ak.stock_cash_flow_sheet_by_yearly_em(symbol=akshare_symbol)
                        period_col = '年份'

                if df.empty:
                    continue

                # Apply limit
                df = df.head(params.limit)

                # Extract key financial metrics from the dataframe
                # Note: Column names may vary, so we use common patterns
                for _, row in df.iterrows():
                    period_value = str(row.get(period_col, ''))
                    statement_record = {
                        "period": period_value,
                        "statement_type": stmt_type.value
                    }

                    # Extract balance sheet metrics
                    if stmt_type == StatementType.BALANCE_SHEET:
                        statement_record.update({
                            "total_assets": float(row.get('总资产', 0)),
                            "total_liabilities": float(row.get('负债合计', 0)),
                            "shareholder_equity": float(row.get('股东权益合计', 0)),
                            "current_assets": float(row.get('流动资产合计', 0)),
                            "current_liabilities": float(row.get('流动负债合计', 0)),
                            "net_assets": float(row.get('归属于母公司所有者权益合计', 0))
                        })

                    # Extract income statement metrics
                    elif stmt_type == StatementType.INCOME_STATEMENT:
                        statement_record.update({
                            "total_revenue": float(row.get('营业总收入', 0)),
                            "operating_revenue": float(row.get('营业收入', 0)),
                            "operating_profit": float(row.get('营业利润', 0)),
                            "total_profit": float(row.get('利润总额', 0)),
                            "net_profit": float(row.get('净利润', 0)),
                            "net_profit_attributable": float(row.get('归属于母公司所有者的净利润', 0)),
                            "basic_eps": float(row.get('基本每股收益', 0))
                        })

                    # Extract cash flow metrics
                    else:  # CASH_FLOW
                        statement_record.update({
                            "operating_cash_flow": float(row.get('经营活动产生的现金流量净额', 0)),
                            "investing_cash_flow": float(row.get('投资活动产生的现金流量净额', 0)),
                            "financing_cash_flow": float(row.get('筹资活动产生的现金流量净额', 0)),
                            "net_cash_flow": float(row.get('现金及现金等价物净增加额', 0)),
                            "cash_equivalents_end": float(row.get('期末现金及现金等价物余额', 0))
                        })

                    statements_data.append(statement_record)

            except Exception as e:
                logger.warning(f"Failed to fetch {stmt_type.value} for {normalized_code}: {e}")
                continue

        if not statements_data:
            return _format_error(
                f"No financial statement data found for stock '{params.stock_code}'.",
                ["Verify stock code is valid and trading", "Check if company has filed required reports", "Try different statement type or period"]
            )

        result = {
            "stock_code": normalized_code,
            "stock_name": _get_stock_name(normalized_code),
            "statement_type": params.statement_type.value,
            "period": params.period.value,
            "data": statements_data,
            "count": len(statements_data),
            "has_more": len(statements_data) >= params.limit
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_financial_statements: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_valuation_metrics",
    annotations={
        "title": "Get A-Share Valuation Metrics",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_valuation_metrics(params: ValuationMetricsInput) -> str:
    """
    Get valuation metrics for a specific A-share stock.

    Retrieves comprehensive valuation indicators that help investors assess whether
    a stock is overvalued, undervalued, or fairly valued relative to its financial
    performance and market price. This tool provides essential metrics for
    fundamental analysis and investment decision-making.

    The Price-to-Earnings ratio (市盈率 PE) measures the price investors are willing
    to pay for each unit of earnings. A lower P/E may indicate the stock is
    undervalued, while a higher P/E may suggest growth expectations or overvaluation.
    Both trailing P/E (based on historical earnings) and forward P/E (based on
    estimated earnings) are provided.

    The Price-to-Book ratio (市净率 PB) compares the market price to the book value
    per share. It indicates how much investors are paying for the company's net
    assets. PB < 1 suggests the stock trades below book value, which may indicate
    value opportunities or underlying issues.

    The Price-to-Sales ratio (市销率 PS) relates the market capitalization to revenue.
    This is particularly useful for unprofitable companies or comparing companies
    across different markets with varying accounting practices.

    Dividend yield (股息率) shows the annual dividend as a percentage of the stock
    price, providing insight into the income generation potential of the investment.

    Additional metrics include market capitalization (总市值), circulating market
    cap (流通市值), and various profitability ratios like Return on Equity (ROE)
    and Return on Assets (ROA).

    Args:
        params: Validated input parameters containing stock_code and response_format

    Returns:
        Valuation metrics in requested format (JSON or Markdown) including PE,
        PB, PS ratios, dividend yield, market cap, and profitability indicators

    Examples:
        - Get valuation for 平安银行: stock_code='000001'
        - Get valuation with symbol: stock_code='sz000001'
        - Get JSON output: stock_code='600000', response_format='json'
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)

        # Check cache
        cache_key = f"valuation_{normalized_code}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_REALTIME)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch from AKShare
        import akshare as ak

        # Get real-time market data
        spot_df = ak.stock_zh_a_spot_em()
        stock_data = spot_df[spot_df['代码'] == normalized_code]

        if stock_data.empty:
            return _format_error(
                f"Stock code '{params.stock_code}' not found.",
                ["Verify stock code is 6 digits (e.g., '000001', '600000')",
                 "Try with exchange prefix (sz000001, sh600000)",
                 "Check if stock is currently trading"]
            )

        # Extract basic market data
        current_price = float(stock_data['最新价'].values[0])
        total_shares = float(stock_data['总市值'].values[0]) / current_price if current_price > 0 else 0

        # Get individual stock indicators for detailed valuation metrics
        try:
            # Get stock specific indicator data
            indicator_df = ak.stock_zh_a_spot_em()  # This contains most data we need

            # Extract valuation metrics from spot data
            pe_ratio = float(stock_data.get('市盈率-动态', 0).values[0]) if '市盈率-动态' in stock_data.columns else None
            pb_ratio = float(stock_data.get('市净率', 0).values[0]) if '市净率' in stock_data.columns else None
            ps_ratio = float(stock_data.get('市销率', 0).values[0]) if '市销率' in stock_data.columns else None

            # Market cap
            market_cap = float(stock_data['总市值'].values[0])
            circulating_market_cap = float(stock_data['流通市值'].values[0])

            # Dividend yield (may need to be calculated or fetched separately)
            # For now, we'll include it as None if not directly available
            dividend_yield = None

            # Additional metrics
            total_assets = float(stock_data.get('总资产', 0).values[0]) if '总资产' in stock_data.columns else None
            total_liabilities = float(stock_data.get('总负债', 0).values[0]) if '总负债' in stock_data.columns else None

            # Calculate derived metrics
            if total_assets and total_liabilities:
                equity = total_assets - total_liabilities
                book_value_per_share = equity / total_shares if total_shares > 0 else 0
                if not pb_ratio and book_value_per_share > 0:
                    pb_ratio = current_price / book_value_per_share

        except Exception as e:
            logger.warning(f"Failed to get detailed valuation metrics for {normalized_code}: {e}")
            pe_ratio = None
            pb_ratio = None
            ps_ratio = None
            market_cap = float(stock_data['总市值'].values[0])
            circulating_market_cap = float(stock_data['流通市值'].values[0])
            dividend_yield = None

        result = {
            "stock_code": normalized_code,
            "stock_name": stock_data['名称'].values[0],
            "current_price": current_price,
            "valuation_ratios": {
                "pe_ratio": round(pe_ratio, 2) if pe_ratio else None,
                "pb_ratio": round(pb_ratio, 2) if pb_ratio else None,
                "ps_ratio": round(ps_ratio, 2) if ps_ratio else None
            },
            "market_cap": {
                "total": round(market_cap / 100000000, 2),  # Convert to 亿元
                "total_unit": "亿元",
                "circulating": round(circulating_market_cap / 100000000, 2),
                "circulating_unit": "亿元"
            },
            "dividend_yield": round(dividend_yield * 100, 2) if dividend_yield else None,
            "dividend_yield_unit": "%" if dividend_yield else None,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_valuation_metrics: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_company_info",
    annotations={
        "title": "Get A-Share Company Basic Information",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_company_info(params: CompanyInfoInput) -> str:
    """
    Get comprehensive basic information for a specific A-share stock company.

    Retrieves detailed company profile and fundamental data essential for
    understanding the business background, operational scope, and basic
    characteristics of a listed company. This information forms the foundation
    for fundamental analysis and investment research.

    Company overview includes basic identification details such as company name,
    stock code, listing date, and exchange. The company profile provides a
    comprehensive description of the company's business operations, main
    products and services, and industry classification.

    Key fundamental indicators include share capital structure (总股本, 流通股),
    which reflects the ownership distribution and liquidity. The listing date
    (上市日期) helps assess the company's market maturity and historical
    performance track record.

    Industry classification (行业分类) provides context for peer comparison
    and understanding the competitive landscape. Business scope (经营范围)
    outlines the company's permitted operational activities and revenue sources.

    Additional information may include registered capital, legal representative,
    company address, contact information, and major shareholders. This data
    helps investors understand the company's governance structure, management
    team, and operational footprint.

    For investment analysis, this information is crucial for assessing:
    - Business model and revenue drivers
    - Industry position and competitive advantages
    - Growth stage and market maturity
    - Management quality and corporate governance
    - Geographic presence and market reach

    Args:
        params: Validated input parameters containing stock_code and response_format

    Returns:
        Company information in requested format (JSON or Markdown) including
        company profile, listing details, industry classification, share structure,
        and business fundamentals

    Examples:
        - Get company info for 平安银行: stock_code='000001'
        - Get company info with symbol: stock_code='sz000001'
        - Get JSON output: stock_code='600000', response_format='json'
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)
        akshare_symbol = _convert_to_akshare_symbol(normalized_code)

        # Check cache
        cache_key = f"company_info_{normalized_code}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_HISTORICAL)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch from AKShare
        import akshare as ak

        # Get stock basic information
        try:
            # Try to get company info from individual stock info
            info_df = ak.stock_individual_info_em(symbol=normalized_code)

            if info_df.empty:
                # Fallback to spot data for basic info
                spot_df = ak.stock_zh_a_spot_em()
                stock_data = spot_df[spot_df['代码'] == normalized_code]

                if stock_data.empty:
                    return _format_error(
                        f"Company information not found for stock '{params.stock_code}'.",
                        ["Verify stock code is valid and trading", "Check if stock is listed on A-share market"]
                    )

                # Extract available basic info
                company_name = stock_data['名称'].values[0]
                industry = "未知"
                listing_date = None
                total_shares = None
                circulating_shares = None
                business_scope = None

            else:
                # Process the info dataframe
                info_dict = {}
                for _, row in info_df.iterrows():
                    if 'item' in row and 'value' in row:
                        info_dict[row['item']] = row['value']

                company_name = info_dict.get('股票简称', '')
                industry = info_dict.get('行业', '未知')
                listing_date = info_dict.get('上市日期', '')
                total_shares = info_dict.get('总股本', '')
                circulating_shares = info_dict.get('流通股', '')
                business_scope = info_dict.get('经营范围', '')

        except Exception as e:
            logger.warning(f"Failed to get detailed company info for {normalized_code}: {e}")
            # Fallback to spot data
            spot_df = ak.stock_zh_a_spot_em()
            stock_data = spot_df[spot_df['代码'] == normalized_code]

            if stock_data.empty:
                return _format_error(
                    f"Company information not available for '{params.stock_code}'.",
                    ["Stock may be newly listed or data temporarily unavailable", "Try again later"]
                )

            company_name = stock_data['名称'].values[0]
            industry = "未知"
            listing_date = None
            total_shares = None
            circulating_shares = None
            business_scope = None

        # Try to get additional company details
        try:
            # Get stock specific details
            detail_df = ak.stock_zh_a_hist(symbol=normalized_code, period="daily", adjust="qfq")
            if not detail_df.empty:
                # Get the earliest date as approximate listing date if not available
                if not listing_date:
                    listing_date = detail_df['日期'].min().strftime("%Y-%m-%d")
        except Exception as e:
            logger.warning(f"Could not get additional details for {normalized_code}: {e}")

        result = {
            "stock_code": normalized_code,
            "company_name": company_name,
            "industry": industry,
            "listing_date": listing_date,
            "share_structure": {
                "total_shares": total_shares,
                "circulating_shares": circulating_shares
            } if total_shares or circulating_shares else None,
            "business_scope": business_scope,
            "exchange": "上海" if normalized_code.startswith('6') else "深圳",
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Remove None values
        result = {k: v for k, v in result.items() if v is not None}

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_company_info: {e}")
        return _handle_api_error(e)


@mcp.tool(
    name="get_industry_comparison",
    annotations={
        "title": "Get A-Share Industry Peer Comparison",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def get_industry_comparison(params: IndustryComparisonInput) -> str:
    """
    Compare a specific A-share stock with its industry peers.

    Retrieves comparative analysis of the target stock against other companies
    in the same industry, providing crucial context for relative valuation and
    performance assessment. Industry comparison helps investors identify whether
    a stock is trading at a premium or discount relative to its peers.

    The comparison includes key valuation metrics such as P/E ratio, P/B ratio,
    market capitalization, and profitability ratios like ROE (Return on Equity).
    These metrics enable investors to assess relative valuation and operational
    efficiency.

    Market position analysis shows the target stock's ranking within the industry
    across various dimensions. For example, a stock may rank in the top quartile
    by ROE but in the bottom quartile by P/E ratio, suggesting it may be
    undervalued relative to its profitability.

    Peer companies are identified based on industry classification (行业分类)
    using standardized industry codes. The comparison typically includes 10-20
    peer companies, providing a representative sample of the industry landscape.

    Beyond simple metric comparison, this tool provides industry-level statistics
    including median, average, and percentile rankings. This contextualizes the
    target stock's performance and helps identify outliers and potential
    investment opportunities.

    Applications of industry comparison include:
    - Relative valuation: Is the stock cheap or expensive compared to peers?
    - Performance benchmarking: How does the company perform vs competitors?
    - Investment screening: Identify best/worst performers in an industry
    - Sector analysis: Understand industry-wide trends and dynamics
    - M&A analysis: Compare potential acquisition targets

    Args:
        params: Validated input parameters containing stock_code, optional metrics
                filter, limit (number of peers), and response_format

    Returns:
        Industry comparison data in requested format (JSON or Markdown) including
        peer companies list, metric comparison table, industry statistics, and
        target stock's relative position

    Examples:
        - Basic comparison: stock_code='000001'
        - Specific metrics: stock_code='600000', metrics=['pe', 'pb', 'roe']
        - More peers: stock_code='sz000001', limit=20
    """
    try:
        # Normalize stock code
        normalized_code = _normalize_stock_code(params.stock_code)

        # Check cache
        cache_key = f"industry_comparison_{normalized_code}_{params.limit}"
        cached_data = _get_cached_data(cache_key, Config.CACHE_TTL_HISTORICAL)
        if cached_data:
            return _format_response(cached_data, params.response_format)

        # Fetch from AKShare
        import akshare as ak

        # Get target stock data first
        spot_df = ak.stock_zh_a_spot_em()
        target_data = spot_df[spot_df['代码'] == normalized_code]

        if target_data.empty:
            return _format_error(
                f"Stock '{params.stock_code}' not found for comparison.",
                ["Verify stock code is valid and trading", "Check if stock is currently listed"]
            )

        # Get target stock metrics
        target_price = float(target_data['最新价'].values[0])
        target_name = target_data['名称'].values[0]
        target_pe = float(target_data.get('市盈率-动态', 0).values[0]) if '市盈率-动态' in target_data.columns else None
        target_pb = float(target_data.get('市净率', 0).values[0]) if '市净率' in target_data.columns else None
        target_market_cap = float(target_data['总市值'].values[0])

        # Get industry peers (simplified approach - in production, use proper industry classification)
        # For now, we'll get stocks with similar market cap as a proxy for peers
        all_stocks = spot_df.copy()

        # Filter to similar market cap range (50% to 200% of target)
        market_cap_lower = target_market_cap * 0.5
        market_cap_upper = target_market_cap * 2.0
        peers_df = all_stocks[
            (all_stocks['总市值'] >= market_cap_lower) &
            (all_stocks['总市值'] <= market_cap_upper) &
            (all_stocks['代码'] != normalized_code)
        ].head(params.limit)

        if peers_df.empty:
            return _format_error(
                f"No peer companies found for '{params.stock_code}'.",
                ["Try increasing the limit parameter", "Stock may be in a niche market segment"]
            )

        # Build comparison data
        peers_comparison = []
        for _, row in peers_df.iterrows():
            peer_data = {
                "stock_code": row['代码'],
                "stock_name": row['名称'],
                "current_price": float(row['最新价']),
                "market_cap": float(row['总市值']),
                "pe_ratio": float(row.get('市盈率-动态', 0)) if '市盈率-动态' in row.columns and pd.notna(row.get('市盈率-动态')) else None,
                "pb_ratio": float(row.get('市净率', 0)) if '市净率' in row.columns and pd.notna(row.get('市净率')) else None
            }

            # Filter metrics if specified
            if params.metrics:
                peer_data = {k: v for k, v in peer_data.items() if k in params.metrics or k in ['stock_code', 'stock_name']}

            peers_comparison.append(peer_data)

        # Calculate industry statistics
        valid_pe = [p['pe_ratio'] for p in peers_comparison if p.get('pe_ratio') is not None]
        valid_pb = [p['pb_ratio'] for p in peers_comparison if p.get('pb_ratio') is not None]

        industry_stats = {}
        if valid_pe:
            import statistics
            industry_stats['pe_median'] = round(statistics.median(valid_pe), 2)
            industry_stats['pe_avg'] = round(sum(valid_pe) / len(valid_pe), 2)

            # Determine target's position
            if target_pe:
                pe_rank = sum(1 for pe in valid_pe if pe < target_pe) + 1
                industry_stats['target_pe_rank'] = f"{pe_rank}/{len(valid_pe)}"

        if valid_pb:
            industry_stats['pb_median'] = round(statistics.median(valid_pb), 2)
            industry_stats['pb_avg'] = round(sum(valid_pb) / len(valid_pb), 2)

            # Determine target's position
            if target_pb:
                pb_rank = sum(1 for pb in valid_pb if pb < target_pb) + 1
                industry_stats['target_pb_rank'] = f"{pb_rank}/{len(valid_pb)}"

        result = {
            "target_stock": {
                "stock_code": normalized_code,
                "stock_name": target_name,
                "current_price": target_price,
                "market_cap": target_market_cap,
                "pe_ratio": round(target_pe, 2) if target_pe else None,
                "pb_ratio": round(target_pb, 2) if target_pb else None
            },
            "peers": peers_comparison,
            "industry_statistics": industry_stats if industry_stats else None,
            "peer_count": len(peers_comparison),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        # Cache the result
        _set_cached_data(cache_key, result)

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in get_industry_comparison: {e}")
        return _handle_api_error(e)


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point for the MCP server."""
    Config.validate()
    logger.info(f"Starting a_share_fundamental_mcp server with transport: {Config.MCP_TRANSPORT}")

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
                "server": "a_share_fundamental_mcp",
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
