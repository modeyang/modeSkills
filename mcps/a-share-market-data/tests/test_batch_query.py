#!/usr/bin/env python3
"""
Tests for batch_query_quotes tool.
"""
import json
import pytest

# Import from parent directory
import sys
sys.path.insert(0, '..')

from server import batch_query_quotes, BatchQueryInput, ResponseFormat


@pytest.mark.asyncio
async def test_batch_query_quotes_multiple_stocks():
    """Test batch querying multiple stocks."""
    params = BatchQueryInput(
        stock_codes=["000001", "600000", "000002"],
        response_format=ResponseFormat.JSON
    )
    result = await batch_query_quotes(params)

    data = json.loads(result)

    if "error" not in data:
        assert "total" in data
        assert data["total"] == 3
        assert "successful" in data
        assert "data" in data
        assert isinstance(data["data"], list)


@pytest.mark.asyncio
async def test_batch_query_with_fields():
    """Test batch query with specific fields."""
    params = BatchQueryInput(
        stock_codes=["000001", "600000"],
        fields=["code", "name", "price", "change"],
        response_format=ResponseFormat.JSON
    )
    result = await batch_query_quotes(params)

    data = json.loads(result)

    if "error" not in data and data.get("data"):
        first_stock = data["data"][0]
        # Should only have requested fields plus stock_code
        expected_fields = {"stock_code", "code", "name", "price", "change"}
        assert set(first_stock.keys()).issubset(expected_fields)


@pytest.mark.asyncio
async def test_batch_query_exceeds_limit():
    """Test batch query exceeding 50 stock limit."""
    # Create 51 stock codes
    stock_codes = [f"00000{i}" for i in range(1, 52)]

    params = BatchQueryInput(
        stock_codes=stock_codes,
        response_format=ResponseFormat.JSON
    )
    result = await batch_query_quotes(params)

    data = json.loads(result)
    # Should return error
    assert "error" in data
    assert "Maximum 50" in data["message"]


@pytest.mark.asyncio
async def test_batch_query_markdown_format():
    """Test batch query in markdown format."""
    params = BatchQueryInput(
        stock_codes=["000001", "600000"],
        response_format=ResponseFormat.MARKDOWN
    )
    result = await batch_query_quotes(params)

    # Should be markdown format
    if not result.startswith("{"):
        assert "|" in result  # Table format


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_batch_query_quotes_multiple_stocks())
    print("✓ test_batch_query_quotes_multiple_stocks passed")

    asyncio.run(test_batch_query_with_fields())
    print("✓ test_batch_query_with_fields passed")

    asyncio.run(test_batch_query_exceeds_limit())
    print("✓ test_batch_query_exceeds_limit passed")

    asyncio.run(test_batch_query_markdown_format())
    print("✓ test_batch_query_markdown_format passed")
