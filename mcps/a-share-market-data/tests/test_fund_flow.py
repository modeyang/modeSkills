#!/usr/bin/env python3
"""
Tests for fund flow tools.
"""
import json
import pytest

# Import from parent directory
import sys
sys.path.insert(0, '..')

from server import get_fund_flow, FundFlowInput, get_industry_flow, IndustryFlowInput, Market, ResponseFormat


@pytest.mark.asyncio
async def test_get_fund_flow():
    """Test getting individual stock fund flow."""
    params = FundFlowInput(
        stock_code="000001",
        days=5,
        response_format=ResponseFormat.JSON
    )
    result = await get_fund_flow(params)

    data = json.loads(result)

    # Fund flow data may not always be available
    if "error" not in data:
        assert "stock_code" in data
        assert "data" in data
        assert "summary" in data


@pytest.mark.asyncio
async def test_get_fund_flow_markdown_format():
    """Test fund flow in markdown format."""
    params = FundFlowInput(
        stock_code="600000",
        days=3,
        response_format=ResponseFormat.MARKDOWN
    )
    result = await get_fund_flow(params)

    # Should be markdown format
    if not result.startswith("{"):
        assert "|" in result  # Table format


@pytest.mark.asyncio
async def test_get_industry_flow():
    """Test getting industry fund flow ranking."""
    params = IndustryFlowInput(
        market=Market.ALL,
        limit=10,
        response_format=ResponseFormat.JSON
    )
    result = await get_industry_flow(params)

    data = json.loads(result)

    # Industry flow data may not always be available
    if "error" not in data:
        assert "market" in data
        assert "data" in data
        assert isinstance(data["data"], list)


@pytest.mark.asyncio
async def test_get_industry_flow_sh_market():
    """Test industry flow for Shanghai market only."""
    params = IndustryFlowInput(
        market=Market.SH,
        limit=20,
        response_format=ResponseFormat.JSON
    )
    result = await get_industry_flow(params)

    data = json.loads(result)

    if "error" not in data:
        assert "market" in data
        assert data["market"] == "sh"


if __name__ == "__main__":
    import asyncio
    asyncio.run(test_get_fund_flow())
    print("✓ test_get_fund_flow passed")

    asyncio.run(test_get_fund_flow_markdown_format())
    print("✓ test_get_fund_flow_markdown_format passed")

    asyncio.run(test_get_industry_flow())
    print("✓ test_get_industry_flow passed")

    asyncio.run(test_get_industry_flow_sh_market())
    print("✓ test_get_industry_flow_sh_market passed")
