#!/usr/bin/env python3
"""
A-Share Portfolio Analysis MCP Server.

Provides comprehensive portfolio analysis tools for Chinese A-share investments,
including position concentration analysis, industry exposure evaluation, risk
assessment (VaR, drawdown, volatility), and performance metrics calculation.
"""
import asyncio
import json
import logging
import statistics
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel, Field, field_validator, ConfigDict

from config import Config

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("a_share_portfolio_mcp")

# Module-level constants
CHARACTER_LIMIT = Config.CHARACTER_LIMIT

# Initialize FastMCP server
mcp = FastMCP("a_share_portfolio_mcp")


# ============================================================================
# Enums
# ============================================================================

class ResponseFormat(str, Enum):
    """Output format for tool responses."""
    MARKDOWN = "markdown"
    JSON = "json"


# ============================================================================
# Pydantic Input Models
# ============================================================================

class PositionRatiosInput(BaseModel):
    """Input model for calculating position ratios."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    positions: List[Dict[str, Any]] = Field(
        ...,
        description="List of position dictionaries. Each position must contain 'stock_code' (6-digit), 'stock_name', 'current_price', 'shares', and 'market_value'. Example: [{'stock_code': '000001', 'stock_name': '平安银行', 'current_price': 10.5, 'shares': 1000, 'market_value': 10500}]",
        min_length=1
    )
    total_portfolio_value: Optional[float] = Field(
        default=None,
        description="Total portfolio market value in yuan. If not provided, will be calculated from sum of position market values",
        gt=0
    )
    include_industry: bool = Field(
        default=True,
        description="Whether to include industry concentration analysis (requires 'industry' field in positions)"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' for machine-readable data, 'markdown' for formatted report"
    )


class IndustryExposureInput(BaseModel):
    """Input model for analyzing industry exposure."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    positions: List[Dict[str, Any]] = Field(
        ...,
        description="List of position dictionaries. Each position must contain 'stock_code', 'stock_name', 'market_value', and 'industry'. Example: [{'stock_code': '000001', 'stock_name': '平安银行', 'market_value': 10500, 'industry': '银行'}]",
        min_length=1
    )
    benchmark_industries: Optional[Dict[str, float]] = Field(
        default=None,
        description="Optional benchmark industry weights (e.g., CSI 300 index weights). Dictionary mapping industry names to weight percentages (0-100). Example: {'银行': 15.5, '医药': 10.2}"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class PortfolioRiskInput(BaseModel):
    """Input model for evaluating portfolio risk."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    positions: List[Dict[str, Any]] = Field(
        ...,
        description="List of position dictionaries. Each position must contain 'stock_code', 'stock_name', 'market_value', and optionally 'daily_returns' (list of historical daily returns). Example: [{'stock_code': '000001', 'stock_name': '平安银行', 'market_value': 10500, 'daily_returns': [0.01, -0.005, 0.02, ...]}",
        min_length=1
    )
    confidence_level: float = Field(
        default=0.95,
        description="Confidence level for VaR calculation (default: 0.95, meaning 95% confidence). Typical values: 0.95, 0.99",
        ge=0.9,
        le=0.99
    )
    risk_free_rate: float = Field(
        default=0.03,
        description="Annual risk-free rate for Sharpe ratio calculation (default: 0.03 = 3%). Should be decimal (e.g., 0.03 for 3%)",
        ge=0,
        le=0.1
    )
    trading_days_per_year: int = Field(
        default=252,
        description="Number of trading days per year for annualization (default: 252 for A-share market)",
        ge=250,
        le=252
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


class PerformanceMetricsInput(BaseModel):
    """Input model for calculating performance metrics."""
    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra='forbid'
    )

    trades: List[Dict[str, Any]] = Field(
        ...,
        description="List of completed trade dictionaries. Each trade must contain 'stock_code', 'entry_price', 'exit_price', 'shares', 'entry_date', 'exit_date', and 'profit_loss' (can be positive or negative). Example: [{'stock_code': '000001', 'entry_price': 10.0, 'exit_price': 11.5, 'shares': 1000, 'entry_date': '2024-01-01', 'exit_date': '2024-01-15', 'profit_loss': 1500}]",
        min_length=1
    )
    initial_capital: float = Field(
        ...,
        description="Initial trading capital in yuan. Used to calculate total return percentage",
        gt=0
    )
    include_win_loss_distribution: bool = Field(
        default=True,
        description="Whether to include detailed win/loss distribution analysis (average win, average loss, largest win/loss)"
    )
    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Response format: 'json' or 'markdown'"
    )


# ============================================================================
# Helper Functions
# ============================================================================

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
            data["message"] = f"Response truncated to {CHARACTER_LIMIT} characters."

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


def _calculate_weights(positions: List[Dict]) -> Tuple[float, List[Dict]]:
    """Calculate portfolio weights from positions."""
    total_value = sum(p.get('market_value', 0) for p in positions)

    if total_value <= 0:
        raise ValueError("Total portfolio value must be positive")

    weighted_positions = []
    for pos in positions:
        weight = (pos.get('market_value', 0) / total_value) * 100
        weighted_positions.append({**pos, 'weight': round(weight, 2)})

    return total_value, weighted_positions


def _calculate_var(returns: List[float], confidence_level: float = 0.95) -> float:
    """
    Calculate Value at Risk (VaR) at specified confidence level.

    VaR estimates the maximum potential loss with a given confidence level
    over a specific time period. Uses historical simulation method.

    Args:
        returns: List of historical daily returns (as decimals, e.g., 0.01 for 1%)
        confidence_level: Confidence level (e.g., 0.95 for 95% confidence)

    Returns:
        VaR as a positive number representing potential loss percentage
    """
    if not returns:
        return 0.0

    # Use percentile method (historical simulation)
    var_percentile = (1 - confidence_level) * 100
    var = np.percentile(returns, var_percentile)

    # Return as positive number (loss)
    return abs(var)


def _calculate_max_drawdown(returns: List[float]) -> float:
    """
    Calculate Maximum Drawdown from cumulative returns.

    Maximum Drawdown measures the largest peak-to-valley decline in portfolio
    value. It's a critical risk metric showing the worst-case loss scenario.

    Args:
        returns: List of historical daily returns (as decimals)

    Returns:
        Maximum drawdown as a positive decimal (e.g., 0.15 for 15% drawdown)
    """
    if not returns:
        return 0.0

    # Calculate cumulative returns
    cumulative = np.cumprod(1 + np.array(returns))

    # Running maximum (peak values)
    running_max = np.maximum.accumulate(cumulative)

    # Drawdown at each point
    drawdown = (cumulative - running_max) / running_max

    # Maximum drawdown (most negative)
    max_dd = np.min(drawdown)

    # Return as positive number
    return abs(max_dd)


def _calculate_sharpe_ratio(
    returns: List[float],
    risk_free_rate: float,
    trading_days_per_year: int = 252
) -> float:
    """
    Calculate Sharpe Ratio for risk-adjusted return measurement.

    The Sharpe Ratio measures excess return per unit of risk, where excess
    return is return above risk-free rate and risk is standard deviation.

    Formula: (portfolio_return - risk_free_rate) / portfolio_volatility

    Args:
        returns: List of historical daily returns (as decimals)
        risk_free_rate: Annual risk-free rate (as decimal, e.g., 0.03 for 3%)
        trading_days_per_year: Number of trading days for annualization

    Returns:
        Sharpe ratio (higher is better; >1 is good, >2 is very good)
    """
    if not returns or len(returns) < 2:
        return 0.0

    # Convert to numpy array
    returns_array = np.array(returns)

    # Calculate annualized return
    avg_daily_return = np.mean(returns_array)
    annual_return = avg_daily_return * trading_days_per_year

    # Calculate annualized volatility
    daily_vol = np.std(returns_array, ddof=1)
    annual_vol = daily_vol * np.sqrt(trading_days_per_year)

    # Sharpe ratio
    if annual_vol == 0:
        return 0.0

    sharpe = (annual_return - risk_free_rate) / annual_vol
    return sharpe


def _calculate_volatility(returns: List[float], annualize: bool = True, trading_days_per_year: int = 252) -> float:
    """
    Calculate portfolio volatility (standard deviation of returns).

    Volatility measures the degree of variation in returns, serving as a
    primary risk indicator. Higher volatility = higher risk.

    Args:
        returns: List of historical daily returns (as decimals)
        annualize: Whether to annualize the volatility
        trading_days_per_year: Number of trading days for annualization

    Returns:
        Volatility as a decimal (e.g., 0.20 for 20% annual volatility)
    """
    if not returns or len(returns) < 2:
        return 0.0

    daily_vol = np.std(returns, ddof=1)

    if annualize:
        return daily_vol * np.sqrt(trading_days_per_year)

    return daily_vol


# ============================================================================
# MCP Tools
# ============================================================================

@mcp.tool(
    name="calculate_position_ratios",
    annotations={
        "title": "Calculate A-Share Portfolio Position Ratios",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def calculate_position_ratios(params: PositionRatiosInput) -> str:
    """
    Calculate position concentration ratios for A-share portfolio.

    This tool analyzes the concentration of your A-share investment portfolio
    by calculating the weight of each position as a percentage of total
    portfolio value. Position concentration analysis is crucial for risk
    management, as over-concentration in a single stock can lead to
    significant volatility and potential losses.

    The analysis provides:
    1. Single-stock concentration: Weight of each individual position
    2. Top holdings analysis: Concentration in top 3, 5, and 10 positions
    3. Industry concentration: If industry data is provided, calculates
       exposure to each industry sector
    4. Risk assessment: Identifies positions that exceed recommended
       concentration thresholds (typically >10% for single stock, >30% for
       single industry)

    Risk Management Guidelines:
    - Conservative: Single stock <5%, single industry <20%
    - Moderate: Single stock <10%, single industry <30%
    - Aggressive: Single stock <15%, single industry <40%

    The tool helps you:
    - Identify over-concentration risks before they cause problems
    - Rebalance portfolio to achieve optimal diversification
    - Align portfolio with risk tolerance and investment objectives
    - Compare concentration levels against institutional standards

    Args:
        params: Validated input parameters containing positions list and
                formatting options

    Returns:
        Position ratio analysis with concentration metrics, risk warnings,
        and recommendations for rebalancing if needed

    Examples:
        >>> positions = [
        ...     {'stock_code': '000001', 'stock_name': '平安银行',
        ...      'current_price': 10.5, 'shares': 1000, 'market_value': 10500, 'industry': '银行'},
        ...     {'stock_code': '600000', 'stock_name': '浦发银行',
        ...      'current_price': 8.2, 'shares': 2000, 'market_value': 16400, 'industry': '银行'}
        ... ]
        >>> await calculate_position_ratios(PositionRatiosInput(positions=positions))
    """
    try:
        # Calculate total value and weights
        total_value, weighted_positions = _calculate_weights(params.positions)

        # If total value provided separately, use it
        if params.total_portfolio_value:
            total_value = params.total_portfolio_value
            # Recalculate weights with provided total
            weighted_positions = []
            for pos in params.positions:
                weight = (pos.get('market_value', 0) / total_value) * 100
                weighted_positions.append({**pos, 'weight': round(weight, 2)})

        # Sort by weight descending
        weighted_positions.sort(key=lambda x: x['weight'], reverse=True)

        # Calculate concentration metrics
        top3_concentration = sum(p['weight'] for p in weighted_positions[:3])
        top5_concentration = sum(p['weight'] for p in weighted_positions[:5])
        top10_concentration = sum(p['weight'] for p in weighted_positions[:10])

        # Industry analysis (if requested and data available)
        industry_analysis = None
        if params.include_industry:
            industries = {}
            for pos in weighted_positions:
                industry = pos.get('industry', '未知')
                industries[industry] = industries.get(industry, 0) + pos['weight']

            # Sort industries by weight
            industry_analysis = [
                {'industry': ind, 'weight': round(weight, 2), 'count': sum(1 for p in weighted_positions if p.get('industry') == ind)}
                for ind, weight in sorted(industries.items(), key=lambda x: x[1], reverse=True)
            ]

        # Risk warnings
        warnings = []
        max_position = weighted_positions[0]
        if max_position['weight'] > 15:
            warnings.append(f"⚠️  **高风险**: '{max_position['stock_name']}' ({max_position['weight']}%) 超过15%单票集中度警戒线")
        elif max_position['weight'] > 10:
            warnings.append(f"⚠️  **中风险**: '{max_position['stock_name']}' ({max_position['weight']}%) 超过10%单票集中度")

        if industry_analysis:
            max_industry = industry_analysis[0]
            if max_industry['weight'] > 40:
                warnings.append(f"⚠️  **高风险**: '{max_industry['industry']}' ({max_industry['weight']}%) 超过40%行业集中度警戒线")
            elif max_industry['weight'] > 30:
                warnings.append(f"⚠️  **中风险**: '{max_industry['industry']}' ({max_industry['weight']}%) 超过30%行业集中度")

        # Build result
        result = {
            "total_portfolio_value": round(total_value, 2),
            "position_count": len(weighted_positions),
            "concentration_metrics": {
                "top3_concentration": round(top3_concentration, 2),
                "top5_concentration": round(top5_concentration, 2),
                "top10_concentration": round(top10_concentration, 2),
                "max_single_position": round(max_position['weight'], 2),
                "max_position_name": max_position['stock_name']
            },
            "positions": weighted_positions,
            "industry_exposure": industry_analysis,
            "risk_warnings": warnings if warnings else None,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in calculate_position_ratios: {e}")
        return _format_error(
            f"Failed to calculate position ratios: {str(e)}",
            ["Verify all positions have valid 'market_value'", "Check that values are positive numbers", "Ensure at least one position is provided"]
        )


@mcp.tool(
    name="analyze_industry_exposure",
    annotations={
        "title": "Analyze A-Share Portfolio Industry Exposure",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def analyze_industry_exposure(params: IndustryExposureInput) -> str:
    """
    Analyze industry distribution and sector exposure for A-share portfolio.

    This tool provides comprehensive industry exposure analysis by categorizing
    all portfolio positions by industry sector and calculating the percentage
    allocation to each industry. Understanding industry exposure is critical
    for portfolio diversification and risk management, as different industries
    have varying sensitivity to economic cycles, regulatory changes, and
    market conditions.

    The analysis includes:
    1. Industry breakdown: Complete list of industries with portfolio weights
    2. Concentration analysis: Identifies over-concentration in specific sectors
    3. Benchmark comparison: If benchmark provided, compares your industry
       allocation against market indices (e.g., CSI 300)
    4. Overweight/underweight analysis: Identifies sectors where you deviate
       significantly from benchmark
    5. Risk assessment: Evaluates cyclicality and correlation risk from
       industry concentration

    Industry Classification Standards:
    - Uses China Securities Index Co. (中证) industry classification
    - Supports 11 first-level industries: 金融, 医药, 科技, 消费, etc.
    - Can accommodate custom industry classifications

    Risk Considerations:
    - Cyclical industries (材料, 能源, 金融) tend to be more volatile
    - Defensive industries (医药, 必需消费) provide stability
    - Technology sectors offer growth potential with higher volatility
    - Regulatory risk varies significantly by industry

    The tool helps you:
    - Achieve optimal sector diversification
    - Align industry exposure with investment themes
    - Reduce systemic risk from over-concentration
    - Identify tactical overweigh/underweight opportunities

    Args:
        params: Validated input parameters containing positions with industry
                data and optional benchmark weights

    Returns:
        Industry exposure analysis with allocation breakdown, concentration
        metrics, benchmark comparison, and risk assessment

    Examples:
        >>> positions = [
        ...     {'stock_code': '000001', 'stock_name': '平安银行',
        ...      'market_value': 10500, 'industry': '金融'},
        ...     {'stock_code': '000002', 'stock_name': '万科A',
        ...      'market_value': 8000, 'industry': '房地产'}
        ... ]
        >>> benchmark = {'金融': 20.0, '房地产': 5.0, '医药': 15.0}
        >>> await analyze_industry_exposure(IndustryExposureInput(positions=positions, benchmark_industries=benchmark))
    """
    try:
        # Calculate total value and industry weights
        total_value = sum(p.get('market_value', 0) for p in params.positions)

        if total_value <= 0:
            return _format_error("Total portfolio value must be positive", ["Verify market_value fields are positive numbers"])

        # Aggregate by industry
        industry_weights = {}
        industry_stocks = {}
        for pos in params.positions:
            industry = pos.get('industry', '未知')
            weight = (pos.get('market_value', 0) / total_value) * 100

            industry_weights[industry] = industry_weights.get(industry, 0) + weight
            if industry not in industry_stocks:
                industry_stocks[industry] = []
            industry_stocks[industry].append(pos['stock_name'])

        # Build industry list
        industries = []
        for ind, weight in sorted(industry_weights.items(), key=lambda x: x[1], reverse=True):
            industries.append({
                'industry': ind,
                'weight': round(weight, 2),
                'count': len(industry_stocks[ind]),
                'stocks': industry_stocks[ind][:5]  # Show up to 5 stocks per industry
            })

        # Calculate concentration
        max_industry = industries[0]
        herfindahl_index = sum((w/100)**2 for w in industry_weights.values())  # HHI
        diversification_ratio = len(industries)  # Simple count

        # Benchmark comparison (if provided)
        benchmark_comparison = None
        if params.benchmark_industries:
            benchmark_comparison = []
            for ind_obj in industries:
                ind = ind_obj['industry']
                portfolio_weight = ind_obj['weight']
                benchmark_weight = params.benchmark_industries.get(ind, 0)

                diff = portfolio_weight - benchmark_weight
                status = "overweight" if diff > 5 else ("underweight" if diff < -5 else "neutral")

                benchmark_comparison.append({
                    'industry': ind,
                    'portfolio_weight': portfolio_weight,
                    'benchmark_weight': benchmark_weight,
                    'difference': round(diff, 2),
                    'status': status
                })

        # Risk warnings
        warnings = []
        if max_industry['weight'] > 40:
            warnings.append(f"⚠️  **高风险**: '{max_industry['industry']}' ({max_industry['weight']}%) 超过40%行业集中度警戒线")
        elif max_industry['weight'] > 30:
            warnings.append(f"⚠️  **中风险**: '{max_industry['industry']}' ({max_industry['weight']}%) 超过30%行业集中度")

        if herfindahl_index > 0.25:  # High concentration
            warnings.append(f"⚠️  **高集中度**: HHI指数 {herfindahl_index:.3f} 表明行业集中度较高")

        if diversification_ratio < 5:
            warnings.append(f"⚠️  **低多样化**: 仅覆盖 {diversification_ratio} 个行业,建议分散至至少8个行业")

        # Build result
        result = {
            "total_portfolio_value": round(total_value, 2),
            "industry_count": len(industries),
            "max_industry_exposure": {
                'industry': max_industry['industry'],
                'weight': max_industry['weight']
            },
            "concentration_metrics": {
                'herfindahl_index': round(herfindahl_index, 3),
                'diversification_ratio': diversification_ratio
            },
            "industries": industries,
            "benchmark_comparison": benchmark_comparison,
            "risk_warnings": warnings if warnings else None,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in analyze_industry_exposure: {e}")
        return _format_error(
            f"Failed to analyze industry exposure: {str(e)}",
            ["Verify all positions have 'industry' field", "Check that market_value fields are valid", "Ensure benchmark weights sum to ~100 if provided"]
        )


@mcp.tool(
    name="evaluate_portfolio_risk",
    annotations={
        "title": "Evaluate A-Share Portfolio Risk Metrics",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def evaluate_portfolio_risk(params: PortfolioRiskInput) -> str:
    """
    Evaluate comprehensive risk metrics for A-share portfolio.

    This tool provides advanced risk assessment using multiple quantitative
    measures essential for professional portfolio management. Risk evaluation
    goes beyond simple volatility to provide a complete picture of downside
    risk, tail risk, and risk-adjusted performance.

    Risk Metrics Calculated:

    1. Value at Risk (VaR) at 95% confidence level:
       - Estimates maximum potential loss with 95% confidence
       - Based on historical return distribution
       - Expressed as percentage of portfolio value
       - Example: VaR of 5% means there's a 5% chance of losing >5% in a day

    2. Maximum Drawdown (MDD):
       - Largest peak-to-valley decline in portfolio value
       - Measures worst-case loss from historical high
       - Critical for understanding pain tolerance
       - Example: MDD of 20% means portfolio once fell 20% from peak

    3. Volatility (Annualized Standard Deviation):
       - Measures dispersion of returns around mean
       - Annualized using sqrt(252) for A-share trading days
       - Higher volatility = higher risk
       - Example: 25% annual vol is typical for single-stock, 15% for diversified portfolio

    4. Sharpe Ratio:
       - Risk-adjusted return measure
       - Formula: (return - risk_free_rate) / volatility
       - Higher is better; >1 is good, >2 is excellent
       - Allows comparison across different portfolios/strategies

    Risk Categories:
    - Conservative: VaR <2%, MDD <10%, Vol <15%
    - Moderate: VaR 2-3%, MDD 10-20%, Vol 15-25%
    - Aggressive: VaR 3-5%, MDD 20-35%, Vol 25-40%
    - Speculative: VaR >5%, MDD >35%, Vol >40%

    Limitations and Considerations:
    - Historical metrics may not predict future risk accurately
    - VaR assumes normal distribution; actual tail risk may be higher
    - Correlations between stocks can change during market stress
    - A-share market has unique characteristics (price limits, retail dominance)

    The tool helps you:
    - Understand your portfolio's risk profile
    - Set appropriate position sizing and stop-loss levels
    - Allocate capital according to risk tolerance
    - Compare risk across different investment strategies

    Args:
        params: Validated input parameters containing positions with
                historical returns data and risk calculation options

    Returns:
        Comprehensive risk assessment including VaR, maximum drawdown,
        volatility, Sharpe ratio, and risk category classification

    Examples:
        >>> positions = [
        ...     {'stock_code': '000001', 'stock_name': '平安银行',
        ...      'market_value': 10500, 'daily_returns': [0.01, -0.005, 0.02, ...]},
        ...     {'stock_code': '600000', 'stock_name': '浦发银行',
        ...      'market_value': 16400, 'daily_returns': [0.008, -0.003, 0.015, ...]}
        ... ]
        >>> await evaluate_portfolio_risk(PortfolioRiskInput(positions=positions, confidence_level=0.95))
    """
    try:
        # Calculate portfolio weights
        total_value, weighted_positions = _calculate_weights(params.positions)

        # Calculate portfolio returns (weighted average of position returns)
        portfolio_returns = []

        # Check if any position has daily_returns
        has_return_data = any('daily_returns' in pos for pos in params.positions)

        if not has_return_data:
            return _format_error(
                "No historical return data provided",
                ["Add 'daily_returns' field to positions with list of historical daily returns",
                 "Returns should be decimals (e.g., 0.01 for 1%, -0.005 for -0.5%)",
                 "Provide at least 30 trading days of data for meaningful risk calculation"]
            )

        # Calculate portfolio daily returns (weighted by market value)
        min_length = min(len(p.get('daily_returns', [])) for p in params.positions if 'daily_returns' in p)

        if min_length < 30:
            return _format_error(
                f"Insufficient historical data: only {min_length} days provided",
                ["Provide at least 30 trading days (约1.5个月) of return data",
                 "More data (60+ days recommended) improves accuracy",
                 "Ensure all positions have same length of return history"]
            )

        # Calculate weighted portfolio returns for each day
        for i in range(min_length):
            daily_return = 0.0
            for pos in params.positions:
                if 'daily_returns' in pos and i < len(pos['daily_returns']):
                    weight = pos.get('market_value', 0) / total_value
                    daily_return += weight * pos['daily_returns'][i]
            portfolio_returns.append(daily_return)

        # Calculate risk metrics
        var = _calculate_var(portfolio_returns, params.confidence_level)
        mdd = _calculate_max_drawdown(portfolio_returns)
        volatility = _calculate_volatility(portfolio_returns, annualize=True, trading_days_per_year=params.trading_days_per_year)
        sharpe = _calculate_sharpe_ratio(portfolio_returns, params.risk_free_rate, params.trading_days_per_year)

        # Determine risk category
        if var < 0.02 and mdd < 0.10 and volatility < 0.15:
            risk_category = "保守型"
            risk_level = "低风险"
        elif var < 0.03 and mdd < 0.20 and volatility < 0.25:
            risk_category = "稳健型"
            risk_level = "中等风险"
        elif var < 0.05 and mdd < 0.35 and volatility < 0.40:
            risk_category = "进取型"
            risk_level = "高风险"
        else:
            risk_category = "激进型"
            risk_level = "极高风险"

        # Risk warnings
        warnings = []
        if var > 0.05:
            warnings.append(f"⚠️  **极端风险**: VaR {var*100:.2f}% 表明极端市场条件下单日可能损失超过5%")
        if mdd > 0.30:
            warnings.append(f"⚠️  **深度回撤**: 最大回撤 {mdd*100:.2f}% 表明历史上曾经历大幅下跌")
        if volatility > 0.35:
            warnings.append(f"⚠️  **高波动性**: 年化波动率 {volatility*100:.2f}% 远超市场平均水平")
        if sharpe < 0:
            warnings.append(f"⚠️  **负夏普比率**: 夏普比率 {sharpe:.2f} 表明组合经风险调整后表现逊于无风险收益")

        # Position-level risk contributions
        position_risks = []
        for pos in params.positions:
            if 'daily_returns' in pos and len(pos['daily_returns']) >= min_length:
                pos_returns = pos['daily_returns'][:min_length]
                pos_var = _calculate_var(pos_returns, params.confidence_level)
                pos_vol = _calculate_volatility(pos_returns, annualize=True)

                position_risks.append({
                    'stock_code': pos['stock_code'],
                    'stock_name': pos['stock_name'],
                    'weight': round((pos.get('market_value', 0) / total_value) * 100, 2),
                    'var': round(pos_var * 100, 2),
                    'volatility': round(pos_vol * 100, 2)
                })

        # Build result
        result = {
            "portfolio_value": round(total_value, 2),
            "data_period_days": min_length,
            "risk_category": risk_category,
            "risk_level": risk_level,
            "risk_metrics": {
                "var_95": round(var * 100, 2),
                "var_description": f"在{params.confidence_level*100:.0f}%置信水平下,单日最大潜在损失",
                "max_drawdown": round(mdd * 100, 2),
                "drawdown_description": "历史最大回撤(从峰值到谷底的最大跌幅)",
                "volatility_annual": round(volatility * 100, 2),
                "volatility_description": f"年化波动率(基于{params.trading_days_per_year}个交易日)",
                "sharpe_ratio": round(sharpe, 3),
                "sharpe_description": f"夏普比率(无风险收益率={params.risk_free_rate*100:.1f}%)"
            },
            "position_risk_contributions": position_risks if position_risks else None,
            "risk_warnings": warnings if warnings else None,
            "interpretation": {
                "var_implication": f"在100个交易日中,约有{int((1-params.confidence_level)*100)}个日子的损失可能超过{var*100:.2f}%",
                "drawdown_implication": f"历史上组合曾从高点下跌{mdd*100:.2f}%,需要上涨{mdd/(1-mdd)*100:.2f}%才能回本",
                "sharpe_interpretation": "夏普比率>1为良好,>2为优秀,<0表示经风险调整后表现不佳"
            },
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in evaluate_portfolio_risk: {e}")
        return _format_error(
            f"Failed to evaluate portfolio risk: {str(e)}",
            ["Verify daily_returns are provided as list of decimals", "Check that all positions have valid market_value", "Ensure sufficient historical data (30+ days)"]
        )


@mcp.tool(
    name="calculate_performance_metrics",
    annotations={
        "title": "Calculate A-Share Portfolio Performance Metrics",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True
    }
)
async def calculate_performance_metrics(params: PerformanceMetricsInput) -> str:
    """
    Calculate comprehensive performance metrics for A-share trading history.

    This tool provides detailed performance analysis based on completed trades,
    measuring both profitability and consistency of trading results. These
    metrics are essential for evaluating trading strategy effectiveness,
    identifying strengths and weaknesses, and making data-driven improvements.

    Performance Metrics Calculated:

    1. Win Rate (胜率):
       - Percentage of profitable trades
       - Formula: (winning_trades / total_trades) × 100%
       - Good traders typically maintain 50-60% win rate
       - Critical for consistency and psychological factors

    2. Profit Factor (盈亏比):
       - Ratio of gross profits to gross losses
       - Formula: total_profit / abs(total_loss)
       - Values >2 indicate excellent risk-reward management
       - Values <1 indicate losses exceed profits

    3. Average Win/Loss Ratio (平均盈亏比):
       - Average profit per winning trade vs average loss per losing trade
       - Formula: avg_win / abs(avg_loss)
       - Should be >1.5 for sustainable trading
       - More granular than profit factor

    4. Total Return:
       - Overall portfolio return percentage
       - Formula: (final_capital - initial_capital) / initial_capital × 100%
       - Includes all realized profits and losses

    5. Sharpe Ratio (if return data available):
       - Risk-adjusted performance measure
       - Accounts for volatility in returns
       - Allows comparison across different strategies

    Additional Statistics:
    - Total trades: Number of completed round-trip trades
    - Winning trades: Count and percentage of profitable trades
    - Losing trades: Count and percentage of unprofitable trades
    - Largest win: Maximum profit on single trade
    - Largest loss: Maximum loss on single trade
    - Average holding period: Mean days in position
    - Win/Loss distribution: Frequency analysis of profit/loss amounts

    Performance Benchmarks:
    - Excellent: Win rate >60%, Profit factor >3, Return >30% annually
    - Good: Win rate 50-60%, Profit factor 2-3, Return 15-30% annually
    - Average: Win rate 40-50%, Profit factor 1.5-2, Return 5-15% annually
    - Poor: Win rate <40%, Profit factor <1.5, Return <5% annually

    Risk Warnings:
    - Low win rate (<40%) suggests entry/exit timing issues
    - Profit factor <1 indicates strategy is losing money
    - High win rate but low profit factor suggests cutting winners short
    - Large maximum loss indicates poor risk management

    The tool helps you:
    - objectively evaluate trading performance
    - Identify areas needing improvement
    - Compare different strategies or time periods
    - Make informed decisions about strategy adjustments

    Args:
        params: Validated input parameters containing trade history with
                entry/exit data and formatting options

    Returns:
        Comprehensive performance metrics including win rate, profit factor,
        return statistics, and detailed win/loss distribution analysis

    Examples:
        >>> trades = [
        ...     {'stock_code': '000001', 'entry_price': 10.0, 'exit_price': 11.5,
        ...      'shares': 1000, 'entry_date': '2024-01-01', 'exit_date': '2024-01-15',
        ...      'profit_loss': 1500},
        ...     {'stock_code': '600000', 'entry_price': 8.0, 'exit_price': 7.5,
        ...      'shares': 2000, 'entry_date': '2024-01-05', 'exit_date': '2024-01-10',
        ...      'profit_loss': -1000}
        ... ]
        >>> await calculate_performance_metrics(PerformanceMetricsInput(trades=trades, initial_capital=100000))
    """
    try:
        if not params.trades:
            return _format_error("No trades provided for analysis", ["Provide at least one completed trade with profit_loss data"])

        # Separate winning and losing trades
        winning_trades = [t for t in params.trades if t.get('profit_loss', 0) > 0]
        losing_trades = [t for t in params.trades if t.get('profit_loss', 0) < 0]
        breakeven_trades = [t for t in params.trades if t.get('profit_loss', 0) == 0]

        total_trades = len(params.trades)
        winning_count = len(winning_trades)
        losing_count = len(losing_trades)

        # Calculate P&L totals
        total_profit = sum(t.get('profit_loss', 0) for t in winning_trades)
        total_loss = sum(t.get('profit_loss', 0) for t in losing_trades)
        net_profit = total_profit + total_loss  # total_loss is negative

        # Calculate win rate
        win_rate = (winning_count / total_trades * 100) if total_trades > 0 else 0

        # Calculate profit factor
        profit_factor = abs(total_profit / total_loss) if total_loss != 0 else float('inf') if total_profit > 0 else 0

        # Calculate average win/loss
        avg_win = total_profit / winning_count if winning_count > 0 else 0
        avg_loss = total_loss / losing_count if losing_count > 0 else 0
        avg_win_loss_ratio = abs(avg_win / avg_loss) if avg_loss != 0 else float('inf') if avg_win > 0 else 0

        # Calculate total return
        total_return = (net_profit / params.initial_capital * 100) if params.initial_capital > 0 else 0

        # Find largest win and loss
        largest_win = max((t.get('profit_loss', 0) for t in winning_trades), default=0)
        largest_loss = min((t.get('profit_loss', 0) for t in losing_trades), default=0)

        # Calculate average holding period
        holding_periods = []
        for trade in params.trades:
            try:
                entry = pd.to_datetime(trade.get('entry_date'))
                exit = pd.to_datetime(trade.get('exit_date'))
                days = (exit - entry).days
                if days >= 0:
                    holding_periods.append(days)
            except:
                continue
        avg_holding_period = sum(holding_periods) / len(holding_periods) if holding_periods else None

        # Calculate trade-by-trade returns for Sharpe ratio
        trade_returns = []
        for trade in params.trades:
            pl = trade.get('profit_loss', 0)
            if 'entry_price' in trade and 'shares' in trade:
                entry_value = trade['entry_price'] * trade['shares']
                if entry_value > 0:
                    ret = pl / entry_value
                    trade_returns.append(ret)

        # Calculate Sharpe ratio (simplified, using trade returns)
        sharpe_ratio = None
        if len(trade_returns) > 1:
            avg_return = statistics.mean(trade_returns)
            std_return = statistics.stdev(trade_returns) if len(trade_returns) > 1 else 0
            if std_return > 0:
                # Assume 252 trading days and risk-free rate of 3%
                rf_daily = 0.03 / 252
                sharpe_ratio = (avg_return - rf_daily) / std_return

        # Performance rating
        if win_rate > 60 and profit_factor > 3 and total_return > 30:
            rating = "优秀"
            rating_emoji = "⭐⭐⭐⭐⭐"
        elif win_rate > 50 and profit_factor > 2 and total_return > 15:
            rating = "良好"
            rating_emoji = "⭐⭐⭐⭐"
        elif win_rate > 40 and profit_factor > 1.5 and total_return > 5:
            rating = "一般"
            rating_emoji = "⭐⭐⭐"
        else:
            rating = "需改进"
            rating_emoji = "⭐⭐"

        # Risk warnings
        warnings = []
        if win_rate < 40:
            warnings.append(f"⚠️  **低胜率**: {win_rate:.1f}% 的胜率低于40%,建议重新评估入场时机")
        if profit_factor < 1:
            warnings.append(f"⚠️  **亏损策略**: 盈亏比{profit_factor:.2f} <1,总亏损超过总盈利")
        elif profit_factor < 1.5:
            warnings.append(f"⚠️  **风险收益不佳**: 盈亏比{profit_factor:.2f} <1.5,需要改善盈亏比")
        if avg_win_loss_ratio < 1:
            warnings.append(f"⚠️  **平均亏损大于平均盈利**: 平均盈亏比{avg_win_loss_ratio:.2f} <1,考虑及时止损")
        if largest_loss < -5000:  # Assuming reasonable trade size
            warnings.append(f"⚠️  **单笔大额亏损**: 最大亏损{largest_loss:.0f}元,需要加强风险控制")
        if sharpe_ratio is not None and sharpe_ratio < 0:
            warnings.append(f"⚠️  **负夏普比率**: 经风险调整后收益为负,策略不可持续")

        # Build win/loss distribution if requested
        win_loss_distribution = None
        if params.include_win_loss_distribution:
            # Categorize trades by profit/loss ranges
            profit_ranges = {
                '大盈 (>5000)': len([t for t in winning_trades if t.get('profit_loss', 0) > 5000]),
                '中盈 (2000-5000)': len([t for t in winning_trades if 2000 <= t.get('profit_loss', 0) <= 5000]),
                '小盈 (0-2000)': len([t for t in winning_trades if 0 < t.get('profit_loss', 0) < 2000]),
                '小亏 (-2000-0)': len([t for t in losing_trades if -2000 < t.get('profit_loss', 0) < 0]),
                '中亏 (-5000~-2000)': len([t for t in losing_trades if -5000 <= t.get('profit_loss', 0) <= -2000]),
                '大亏 (<-5000)': len([t for t in losing_trades if t.get('profit_loss', 0) < -5000])
            }
            win_loss_distribution = profit_ranges

        # Build result
        result = {
            "performance_summary": {
                "total_trades": total_trades,
                "winning_trades": winning_count,
                "losing_trades": losing_count,
                "breakeven_trades": len(breakeven_trades),
                "rating": rating,
                "rating_emoji": rating_emoji
            },
            "profitability_metrics": {
                "win_rate": round(win_rate, 2),
                "profit_factor": round(profit_factor, 2) if profit_factor != float('inf') else "∞",
                "avg_win_loss_ratio": round(avg_win_loss_ratio, 2) if avg_win_loss_ratio != float('inf') else "∞",
                "total_profit": round(total_profit, 2),
                "total_loss": round(total_loss, 2),
                "net_profit": round(net_profit, 2)
            },
            "return_metrics": {
                "total_return_pct": round(total_return, 2),
                "initial_capital": round(params.initial_capital, 2),
                "final_capital": round(params.initial_capital + net_profit, 2),
                "sharpe_ratio": round(sharpe_ratio, 3) if sharpe_ratio is not None else None
            },
            "trade_statistics": {
                "largest_win": round(largest_win, 2),
                "largest_loss": round(largest_loss, 2),
                "average_win": round(avg_win, 2),
                "average_loss": round(avg_loss, 2),
                "avg_holding_period_days": round(avg_holding_period, 1) if avg_holding_period else None
            },
            "win_loss_distribution": win_loss_distribution,
            "risk_warnings": warnings if warnings else None,
            "recommendations": _generate_performance_recommendations(win_rate, profit_factor, avg_win_loss_ratio, total_return),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        }

        return _format_response(result, params.response_format)

    except Exception as e:
        logger.error(f"Error in calculate_performance_metrics: {e}")
        return _format_error(
            f"Failed to calculate performance metrics: {str(e)}",
            ["Verify all trades have required fields (entry_price, exit_price, shares, profit_loss)",
             "Check that dates are in valid format (YYYY-MM-DD)",
             "Ensure initial_capital is positive"]
        )


def _generate_performance_recommendations(win_rate: float, profit_factor: float, avg_win_loss_ratio: float, total_return: float) -> List[str]:
    """Generate actionable recommendations based on performance metrics."""
    recommendations = []

    if win_rate < 45:
        recommendations.append("📌 提高胜率: 优化入场时机,等待更明确的信号再开仓")

    if profit_factor < 2:
        recommendations.append("📌 改善盈亏比: 及时止损(亏损<5%),让盈利充分运行(盈利>15%)")

    if avg_win_loss_ratio < 1.5:
        recommendations.append("📌 优化平均盈亏比: 平均盈利应至少是平均亏损的1.5倍")

    if total_return < 10:
        recommendations.append("📌 提升收益: 考虑增加仓位或优化持仓时间")

    if win_rate > 55 and profit_factor > 2:
        recommendations.append("✅ 保持良好表现: 当前策略有效,可考虑适当增加仓位")

    if not recommendations:
        recommendations.append("✅ 表现稳定: 继续执行当前交易纪律")

    return recommendations


# ============================================================================
# Main Entry Point
# ============================================================================

def main():
    """Main entry point for the MCP server."""
    logger.info("Starting a_share_portfolio_mcp server")
    mcp.run()


if __name__ == "__main__":
    main()
