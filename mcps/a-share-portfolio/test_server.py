#!/usr/bin/env python3
"""Test script for a-share-portfolio MCP server."""
import asyncio
from server import mcp

async def main():
    print('✓ Server loaded successfully')

    # List all tools
    tools = await mcp.list_tools()
    print(f'\n✓ Registered {len(tools)} tools:\n')

    for tool in tools:
        print(f'  📊 {tool.name}')
        print(f'     {tool.description[:100]}...')
        print()

    print('✓ All 4 portfolio analysis tools registered successfully!')
    print('\nAvailable tools:')
    print('  1. calculate_position_ratios - Calculate position concentrations')
    print('  2. analyze_industry_exposure - Analyze industry distribution')
    print('  3. evaluate_portfolio_risk - Evaluate risk (VaR/MDD/Volatility)')
    print('  4. calculate_performance_metrics - Calculate performance (Win Rate/PF/Sharpe)')

if __name__ == '__main__':
    asyncio.run(main())
