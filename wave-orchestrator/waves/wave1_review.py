#!/usr/bin/env python3
"""
Wave 1: Review - Parallel data collection and validation

Responsible for:
- Fetching current positions from Data Steward
- Getting real-time market data from Market Watcher
- Collecting account status
- Data validation and deduplication
"""
from typing import Dict, Any, List
from datetime import datetime
import asyncio
from .base_wave import BaseWave, WaveContext


class Wave1Review(BaseWave):
    """
    Wave 1: Review Phase

    Collects all necessary data in parallel for decision making.
    This is the foundation wave that all other waves depend on.
    """

    def __init__(self):
        super().__init__("Wave1-Review", 1)

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute Wave 1: Collect all necessary data

        Returns:
            Dict containing:
                - positions: List of current holdings
                - market_data: Real-time market data
                - account_info: Account status and balance
                - validation_status: Data validation results
        """
        await self.pre_execute(context)

        try:
            # Step 1: Parallel data collection
            self.log("Starting parallel data collection", "INFO")

            results = await asyncio.gather(
                self._fetch_positions(context),
                self._fetch_market_data(context),
                self._fetch_account_info(context),
                return_exceptions=True
            )

            # Process results
            positions = self._extract_result(results[0], "positions")
            market_data = self._extract_result(results[1], "market_data")
            account_info = self._extract_result(results[2], "account_info")

            # Step 2: Data validation
            self.log("Validating collected data", "INFO")
            validation_result = await self._validate_data(
                positions, market_data, account_info
            )

            # Step 3: Store in context
            context.set("positions", positions)
            context.set("market_data", market_data)
            context.set("account_info", account_info)
            context.set("validation_result", validation_result)

            # Step 4: Generate summary
            summary = self._generate_summary(positions, market_data, account_info)

            result = {
                "status": "success",
                "positions": positions,
                "market_data": market_data,
                "account_info": account_info,
                "validation": validation_result,
                "summary": summary,
                "timestamp": datetime.now().isoformat()
            }

            await self.post_execute(context, result)
            return result

        except Exception as e:
            error_result = self.format_error(e)
            await self.post_execute(context, error_result)
            return error_result

    async def _fetch_positions(self, context: WaveContext) -> Dict[str, Any]:
        """
        Fetch current positions from Data Steward subagent

        Returns position data including:
            - stock_code: Stock symbol
            - quantity: Number of shares
            - cost_price: Average cost
            - current_price: Current market price
            - market_value: Total market value
            - profit_loss: Unrealized P&L
            - profit_loss_pct: P&L percentage
        """
        self.log("Fetching positions from Data Steward", "INFO")

        # Call Data Steward subagent
        response = await self.call_subagent(
            "data-steward",
            "Get current A-share positions with latest market prices"
        )

        # Simulated position data
        positions = [
            {
                "stock_code": "600519",
                "stock_name": "贵州茅台",
                "quantity": 100,
                "cost_price": 1650.00,
                "current_price": 1680.00,
                "market_value": 168000.00,
                "profit_loss": 3000.00,
                "profit_loss_pct": 1.82,
                "weight": 35.5
            },
            {
                "stock_code": "300750",
                "stock_name": "宁德时代",
                "quantity": 200,
                "cost_price": 185.00,
                "current_price": 178.50,
                "market_value": 35700.00,
                "profit_loss": -1300.00,
                "profit_loss_pct": -3.51,
                "weight": 7.5
            },
            {
                "stock_code": "601318",
                "stock_name": "中国平安",
                "quantity": 500,
                "cost_price": 42.50,
                "current_price": 44.20,
                "market_value": 22100.00,
                "profit_loss": 850.00,
                "profit_loss_pct": 4.00,
                "weight": 4.7
            }
        ]

        self.log(f"Retrieved {len(positions)} positions", "SUCCESS")

        return {
            "positions": positions,
            "total_market_value": sum(p["market_value"] for p in positions),
            "total_profit_loss": sum(p["profit_loss"] for p in positions)
        }

    async def _fetch_market_data(self, context: WaveContext) -> Dict[str, Any]:
        """
        Fetch real-time market data from Market Watcher subagent

        Returns:
            - index_data: Major indices (上证指数, 深证成指, 创业板指)
            - sector_data: Sector performance
            - market_sentiment: Overall market sentiment
            - hot_stocks: Active stocks
        """
        self.log("Fetching market data from Market Watcher", "INFO")

        # Call Market Watcher subagent
        response = await self.call_subagent(
            "market-watcher",
            "Get real-time A-share market data including indices, sectors, and sentiment"
        )

        # Simulated market data
        market_data = {
            "indices": [
                {
                    "name": "上证指数",
                    "code": "000001",
                    "current": 3085.23,
                    "change": 15.67,
                    "change_pct": 0.51
                },
                {
                    "name": "深证成指",
                    "code": "399001",
                    "current": 9988.45,
                    "change": 45.32,
                    "change_pct": 0.46
                },
                {
                    "name": "创业板指",
                    "code": "399006",
                    "current": 1985.67,
                    "change": -8.23,
                    "change_pct": -0.41
                }
            ],
            "sectors": [
                {"name": "银行", "change_pct": 1.2, "status": "up"},
                {"name": "新能源", "change_pct": -1.5, "status": "down"},
                {"name": "半导体", "change_pct": 2.3, "status": "up"},
                {"name": "医药", "change_pct": -0.8, "status": "down"}
            ],
            "market_sentiment": {
                "overall": "neutral",
                "score": 0.52,
                "description": "市场震荡整理,多空分歧明显"
            },
            "hot_stocks": [
                {"code": "600xxx", "name": "某热门股", "change_pct": 9.98},
                {"code": "300xxx", "name": "某热门股", "change_pct": -8.55}
            ]
        }

        self.log("Market data retrieved", "SUCCESS")

        return market_data

    async def _fetch_account_info(self, context: WaveContext) -> Dict[str, Any]:
        """
        Fetch account status from Data Steward

        Returns:
            - total_assets: Total account value
            - available_cash: Cash available for trading
            - frozen_cash: Frozen cash (pending orders)
            - market_value: Total market value of positions
            - account_type: Account type
            - risk_level: Current risk level
        """
        self.log("Fetching account info from Data Steward", "INFO")

        # Simulated account info
        account_info = {
            "total_assets": 500000.00,
            "available_cash": 125000.00,
            "frozen_cash": 0,
            "market_value": 375000.00,
            "account_type": "普通账户",
            "risk_level": "平衡型",
            "margin_ratio": 0.25,  # Cash position ratio
            "concentration": {
                "top3_holdings_ratio": 47.7,  # Top 3 holdings percentage
                "single_stock_max": 35.5      # Max single stock
            }
        }

        self.log(f"Account info: Total assets ¥{account_info['total_assets']:,.0f}", "SUCCESS")

        return account_info

    async def _validate_data(self, positions: List, market_data: Dict, account_info: Dict) -> Dict[str, Any]:
        """
        Validate collected data for consistency and completeness

        Checks:
            - Position market values match account market value
            - Real-time prices are available for all positions
            - No data anomalies or missing fields
        """
        validation_errors = []
        validation_warnings = []

        # Check 1: Position market value consistency
        positions_market_value = sum(p["market_value"] for p in positions)
        account_market_value = account_info.get("market_value", 0)

        if abs(positions_market_value - account_market_value) > 100:
            validation_errors.append(
                f"Position market value (¥{positions_market_value:,.0f}) "
                f"does not match account market value (¥{account_market_value:,.0f})"
            )

        # Check 2: Current price availability
        for pos in positions:
            if pos.get("current_price", 0) <= 0:
                validation_errors.append(
                    f"Missing or invalid current price for {pos['stock_name']} ({pos['stock_code']})"
                )

        # Check 3: Concentration warning
        if account_info["concentration"]["single_stock_max"] > 40:
            validation_warnings.append(
                f"High concentration: Single stock holds {account_info['concentration']['single_stock_max']:.1f}%"
            )

        # Check 4: Cash position warning
        if account_info["margin_ratio"] < 0.1:
            validation_warnings.append(
                f"Low cash position: Only {account_info['margin_ratio']*100:.1f}% cash available"
            )

        validation_result = {
            "status": "passed" if not validation_errors else "failed",
            "errors": validation_errors,
            "warnings": validation_warnings,
            "checked_at": datetime.now().isoformat()
        }

        if validation_errors:
            self.log(f"Validation failed with {len(validation_errors)} errors", "ERROR")
        elif validation_warnings:
            self.log(f"Validation passed with {len(validation_warnings)} warnings", "WARNING")
        else:
            self.log("Validation passed without issues", "SUCCESS")

        return validation_result

    def _generate_summary(self, positions: List, market_data: Dict, account_info: Dict) -> str:
        """Generate a human-readable summary"""
        summary_parts = []

        # Account overview
        summary_parts.append(f"总资产: ¥{account_info['total_assets']:,.0f}")
        summary_parts.append(f"持仓市值: ¥{account_info['market_value']:,.0f} ({account_info['market_value']/account_info['total_assets']*100:.1f}%)")
        summary_parts.append(f"可用资金: ¥{account_info['available_cash']:,.0f} ({account_info['margin_ratio']*100:.1f}%)")

        # Position summary
        profit_positions = [p for p in positions if p["profit_loss"] > 0]
        loss_positions = [p for p in positions if p["profit_loss"] < 0]

        summary_parts.append(f"\n持仓数量: {len(positions)}只")
        summary_parts.append(f"盈利: {len(profit_positions)}只")
        summary_parts.append(f"亏损: {len(loss_positions)}只")
        summary_parts.append(f"总盈亏: ¥{sum(p['profit_loss'] for p in positions):,.0f}")

        # Market overview
        shanghai = market_data["indices"][0]
        sentiment = market_data["market_sentiment"]
        summary_parts.append(f"\n上证指数: {shanghai['current']:.2f} ({shanghai['change_pct']:+.2f}%)")
        summary_parts.append(f"市场情绪: {sentiment['description']}")

        return "\n".join(summary_parts)

    def _extract_result(self, result: Any, key: str) -> Any:
        """Safely extract result from asyncio.gather return"""
        if isinstance(result, Exception):
            self.log(f"Error in {key}: {result}", "ERROR")
            return {} if key in ["market_data", "account_info"] else []
        return result
