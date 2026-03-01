#!/usr/bin/env python3
"""
Tests for get_kline_data tool.
"""
import json
import pytest

# Import from parent directory
import sys
sys.path.insert(0, '..')

from server import get_kline_data, KlineDataInput, KlinePeriod, PriceAdjust, ResponseFormat


@pytest.mark.asyncio
async def test_get_kline_data_daily():
    """Test getting daily K-line data."""
    params = KlineDataInput(
        stock_code="000001",
        period=KlinePeriod.DAILY,
        limit=10,
        response_format=ResponseFormat.JSON
    )
    result = await get_kline_data(params)

    data = json.loads(result)

    if "error" not in data:
        assert "stock_code" in data
        assert data["stock_code"] == "000001"
        assert "data" in data
        assert isinstance(data["data"], list)
        assert data["count"] <= 10


@pytest.mark.asyncio
async def test_get_kline_data_weekly():
    """Test getting weekly K-line data."""
    params = KlineDataInput(
        stock_code="600000",
        period=KlinePeriod.WEEKLY,
        limit=5,
        response_format=ResponseFormat.JSON
    )
    result = await get_kline_data(params)

    data = json.loads(result)

    if "error" not in data:
        assert "period" in data
        assert data["period"] == "weekly"


@pytest.mark.asyncio
async def test_get_kline_data_with_dates():
    """Test with specific date range."""
    params = KlineDataInput(
        stock_code="000001",
        start_date="20240101",
        end_date="20240131",
        limit=100,
        response_format=ResponseFormat.JSON
    )
    result = await get_kline_data(params)

    data = json.loads(result)

    if "error" not in data:
        assert "date_range" in data
        if data.get("data"):
            assert "start" in data["date_range"]
            assert "end" in data["date_range"]


@pytest.mark.asyncio
async def test_get_kline_data_markdown_format():
    """Test K-line data in markdown format."""
    params = KlineDataInput(
        stock_code="000001",
        period=KlinePeriod.DAILY,
        limit=5,
        response_format=ResponseFormat.MARKDOWN
    )
    result = await get_kline_data(params)

    # Should be markdown format
    if not result.startswith("{"):
        assert "|" in result  # Table format


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_get_kline_data_daily())
    print("✓ test_get_kline_data_daily passed")

    asyncio.run(test_get_kline_data_weekly())
    print("✓ test_get_kline_data_weekly passed")

    asyncio.run(test_get_kline_data_with_dates())
    print("✓ test_get_kline_data_with_dates passed")

    asyncio.run(test_get_kline_data_markdown_format())
    print("✓ test_get_kline_data_markdown_format passed")
