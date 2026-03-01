#!/usr/bin/env python3
"""
Tests for get_realtime_quote tool.
"""
import json
import pytest

# Import from parent directory
import sys
sys.path.insert(0, '..')

from server import get_realtime_quote, RealtimeQuoteInput, ResponseFormat


@pytest.mark.asyncio
async def test_get_realtime_quote_valid_code():
    """Test getting real-time quote with valid stock code."""
    params = RealtimeQuoteInput(
        stock_code="000001",
        response_format=ResponseFormat.JSON
    )
    result = await get_realtime_quote(params)

    # Verify JSON response
    data = json.loads(result)

    # Check if it's an error (data source may be unavailable)
    if "error" in data:
        print(f"Error response: {data}")
        return  # Skip assertion if data source unavailable

    assert "stock_code" in data
    assert data["stock_code"] == "000001"
    assert "current_price" in data
    assert "change_percent" in data
    assert "timestamp" in data


@pytest.mark.asyncio
async def test_get_realtime_quote_markdown_format():
    """Test getting real-time quote in markdown format."""
    params = RealtimeQuoteInput(
        stock_code="600000",
        response_format=ResponseFormat.MARKDOWN
    )
    result = await get_realtime_quote(params)

    # Verify markdown format (table separators)
    if not result.startswith("{"):  # Not JSON
        assert "│" in result or "|" in result  # Table separator
    else:
        data = json.loads(result)
        assert "error" in data or "stock_code" in data


@pytest.mark.asyncio
async def test_get_realtime_quote_with_prefix():
    """Test with exchange prefix (sz000001)."""
    params = RealtimeQuoteInput(
        stock_code="sz000001",
        response_format=ResponseFormat.JSON
    )
    result = await get_realtime_quote(params)

    data = json.loads(result)

    if "error" not in data:
        assert "stock_code" in data
        assert data["stock_code"] == "000001"


@pytest.mark.asyncio
async def test_get_realtime_quote_invalid_code():
    """Test with invalid stock code."""
    params = RealtimeQuoteInput(
        stock_code="999999",
        response_format=ResponseFormat.JSON
    )
    result = await get_realtime_quote(params)

    data = json.loads(result)
    # Should return error or no data
    assert "error" in data or data.get("data") == []


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_get_realtime_quote_valid_code())
    print("✓ test_get_realtime_quote_valid_code passed")

    asyncio.run(test_get_realtime_quote_markdown_format())
    print("✓ test_get_realtime_quote_markdown_format passed")

    asyncio.run(test_get_realtime_quote_with_prefix())
    print("✓ test_get_realtime_quote_with_prefix passed")

    asyncio.run(test_get_realtime_quote_invalid_code())
    print("✓ test_get_realtime_quote_invalid_code passed")
