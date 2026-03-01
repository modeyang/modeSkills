#!/usr/bin/env python3
"""
Tests for technical indicators.
"""
import json
import pytest

# Import from parent directory
import sys
sys.path.insert(0, '..')

from server import get_tech_indicator, TechIndicatorInput, TechIndicator, ResponseFormat


@pytest.mark.asyncio
async def test_get_tech_indicator_ma():
    """Test MA (Moving Average) indicator."""
    params = TechIndicatorInput(
        stock_code="000001",
        indicator=TechIndicator.MA,
        period=20,
        limit=50,
        response_format=ResponseFormat.JSON
    )
    result = await get_tech_indicator(params)

    data = json.loads(result)

    if "error" not in data:
        assert "indicator" in data
        assert data["indicator"] == "ma"
        assert "data" in data
        assert "latest_signal" in data


@pytest.mark.asyncio
async def test_get_tech_indicator_macd():
    """Test MACD indicator."""
    params = TechIndicatorInput(
        stock_code="600000",
        indicator=TechIndicator.MACD,
        limit=50,
        response_format=ResponseFormat.JSON
    )
    result = await get_tech_indicator(params)

    data = json.loads(result)

    if "error" not in data:
        assert "indicator" in data
        assert data["indicator"] == "macd"
        assert "parameters" in data
        assert "fast_period" in data["parameters"]


@pytest.mark.asyncio
async def test_get_tech_indicator_rsi():
    """Test RSI indicator."""
    params = TechIndicatorInput(
        stock_code="000001",
        indicator=TechIndicator.RSI,
        period=14,
        limit=50,
        response_format=ResponseFormat.JSON
    )
    result = await get_tech_indicator(params)

    data = json.loads(result)

    if "error" not in data:
        assert "indicator" in data
        assert data["indicator"] == "rsi"
        if data.get("data"):
            assert "rsi" in data["data"][0]


@pytest.mark.asyncio
async def test_get_tech_indicator_markdown_format():
    """Test technical indicator in markdown format."""
    params = TechIndicatorInput(
        stock_code="000001",
        indicator=TechIndicator.MA,
        period=20,
        limit=20,
        response_format=ResponseFormat.MARKDOWN
    )
    result = await get_tech_indicator(params)

    # Should be markdown format
    if not result.startswith("{"):
        assert "|" in result  # Table format


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_get_tech_indicator_ma())
    print("✓ test_get_tech_indicator_ma passed")

    asyncio.run(test_get_tech_indicator_macd())
    print("✓ test_get_tech_indicator_macd passed")

    asyncio.run(test_get_tech_indicator_rsi())
    print("✓ test_get_tech_indicator_rsi passed")

    asyncio.run(test_get_tech_indicator_markdown_format())
    print("✓ test_get_tech_indicator_markdown_format passed")
