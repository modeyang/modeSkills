#!/usr/bin/env python3
"""
Wave 2: Planning - Parallel analysis and recommendation generation

Responsible for:
- Technical analysis of current positions
- Market trend analysis
- Trading opportunity identification
- Recommendation generation
"""
from typing import Dict, Any, List
from datetime import datetime
import asyncio
from .base_wave import BaseWave, WaveContext


class Wave2Planning(BaseWave):
    """
    Wave 2: Planning Phase

    Performs parallel analysis using Trading Analyst subagent
    and generates actionable trading recommendations.
    """

    def __init__(self):
        super().__init__("Wave2-Planning", 2)

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute Wave 2: Analyze and generate recommendations

        Returns:
            Dict containing:
                - technical_analysis: Technical indicators and signals
                - market_analysis: Market trend analysis
                - recommendations: Trading recommendations
                - opportunity_scan: New trading opportunities
        """
        await self.pre_execute(context)

        # Validate context
        if not self.validate_context(context, ["positions", "market_data"]):
            error_result = {
                "status": "error",
                "error": "Missing required context data from Wave 1"
            }
            await self.post_execute(context, error_result)
            return error_result

        try:
            # Step 1: Parallel analysis
            self.log("Starting parallel analysis", "INFO")

            results = await asyncio.gather(
                self._technical_analysis(context),
                self._market_analysis(context),
                self._opportunity_scan(context),
                return_exceptions=True
            )

            technical_analysis = self._extract_result(results[0], {})
            market_analysis = self._extract_result(results[1], {})
            opportunity_scan = self._extract_result(results[2], {})

            # Step 2: Generate recommendations
            self.log("Generating trading recommendations", "INFO")
            recommendations = await self._generate_recommendations(
                context,
                technical_analysis,
                market_analysis,
                opportunity_scan
            )

            # Step 3: Store in context
            context.set("technical_analysis", technical_analysis)
            context.set("market_analysis", market_analysis)
            context.set("recommendations", recommendations)

            result = {
                "status": "success",
                "technical_analysis": technical_analysis,
                "market_analysis": market_analysis,
                "opportunity_scan": opportunity_scan,
                "recommendations": recommendations,
                "timestamp": datetime.now().isoformat()
            }

            await self.post_execute(context, result)
            return result

        except Exception as e:
            error_result = self.format_error(e)
            await self.post_execute(context, error_result)
            return error_result

    async def _technical_analysis(self, context: WaveContext) -> Dict[str, Any]:
        """
        Perform technical analysis on current positions

        Analyzes:
            - Moving averages (MA5, MA10, MA20, MA60)
            - MACD signals
            - RSI indicators
            - Support/resistance levels
            - Volume analysis
        """
        self.log("Performing technical analysis", "INFO")

        positions = context.get("positions", [])

        analysis_results = []

        for position in positions:
            # Call Trading Analyst subagent for technical analysis
            response = await self.call_subagent(
                "trading-analyst",
                f"Analyze technical indicators for {position['stock_name']} ({position['stock_code']})"
            )

            # Simulated technical analysis
            analysis = {
                "stock_code": position["stock_code"],
                "stock_name": position["stock_name"],
                "current_price": position["current_price"],
                "indicators": {
                    "ma5": 1675.50,
                    "ma10": 1668.20,
                    "ma20": 1655.80,
                    "ma60": 1625.30,
                    "trend": "up" if position["current_price"] > position["cost_price"] else "down"
                },
                "macd": {
                    "dif": 5.23,
                    "dea": 4.18,
                    "bar": 2.10,
                    "signal": "bullish" if position["profit_loss"] > 0 else "bearish"
                },
                "rsi": {
                    "value": 58.5,
                    "signal": "neutral"
                },
                "support_resistance": {
                    "support": 1650.00,
                    "resistance": 1700.00
                },
                "recommendation": self._generate_technical_recommendation(position),
                "confidence": 0.75
            }

            analysis_results.append(analysis)

        self.log(f"Technical analysis completed for {len(analysis_results)} positions", "SUCCESS")

        return {
            "positions": analysis_results,
            "summary": self._summarize_technical_analysis(analysis_results)
        }

    async def _market_analysis(self, context: WaveContext) -> Dict[str, Any]:
        """
        Analyze overall market trends and sentiment

        Analyzes:
            - Market trend direction
            - Sector performance
            - Market breadth
            - Fund flow
            - Institutional activity
        """
        self.log("Performing market analysis", "INFO")

        market_data = context.get("market_data", {})

        # Simulated market analysis
        analysis = {
            "trend": {
                "direction": "震荡向上",
                "strength": "中等",
                "duration": "短期",
                "confidence": 0.65
            },
            "sector_analysis": [
                {
                    "name": "银行",
                    "trend": "up",
                    "strength": "强",
                    "reason": "政策利好，估值修复",
                    "action": "hold_or_increase"
                },
                {
                    "name": "新能源",
                    "trend": "down",
                    "strength": "弱",
                    "reason": "产能过剩担忧",
                    "action": "reduce_or_avoid"
                },
                {
                    "name": "半导体",
                    "trend": "up",
                    "strength": "强",
                    "reason": "国产替代加速",
                    "action": "opportunity"
                }
            ],
            "market_breadth": {
                "advance_decline_ratio": 1.2,
                "limit_up": 35,
                "limit_down": 12,
                "interpretation": "市场情绪偏多"
            },
            "fund_flow": {
                "net_inflow": "+15.6亿",
                "main_force": "+8.2亿",
                "retail": "+7.4亿",
                "interpretation": "资金净流入"
            },
            "institutional_activity": {
                "northbound": "+12.3亿",
                "etf_flow": "+5.6亿",
                "margin_trading": "+3.2亿"
            },
            "overall_sentiment": "谨慎乐观",
            "risk_level": "中等"
        }

        self.log("Market analysis completed", "SUCCESS")

        return analysis

    async def _opportunity_scan(self, context: WaveContext) -> Dict[str, Any]:
        """
        Scan for new trading opportunities

        Identifies:
            - Breakout stocks
            - Oversold stocks near support
            - Strong momentum stocks
            - Sector rotation opportunities
        """
        self.log("Scanning for trading opportunities", "INFO")

        # Simulated opportunity scan
        opportunities = {
            "breakout_stocks": [
                {
                    "code": "600xxx",
                    "name": "某突破股",
                    "breakout_price": 25.80,
                    "current_price": 26.50,
                    "volume_ratio": 2.3,
                    "reason": "突破前期阻力位",
                    "action": "buy",
                    "target_price": 28.50,
                    "stop_loss": 24.50
                }
            ],
            "oversold_stocks": [
                {
                    "code": "300xxx",
                    "name": "某超跌股",
                    "current_price": 18.50,
                    "support_level": 18.00,
                    "rsi": 28.5,
                    "reason": "超跌反弹机会",
                    "action": "buy_small",
                    "target_price": 21.00,
                    "stop_loss": 17.50
                }
            ],
            "momentum_stocks": [
                {
                    "code": "688xxx",
                    "name": "某强势股",
                    "current_price": 45.60,
                    "momentum_score": 8.5,
                    "reason": "强势整理后突破",
                    "action": "buy",
                    "target_price": 52.00,
                    "stop_loss": 42.00
                }
            ],
            "sector_rotation": [
                {
                    "from_sector": "新能源",
                    "to_sector": "半导体",
                    "reason": "板块轮动迹象",
                    "confidence": 0.7
                }
            ]
        }

        total_opportunities = (
            len(opportunities["breakout_stocks"]) +
            len(opportunities["oversold_stocks"]) +
            len(opportunities["momentum_stocks"])
        )

        self.log(f"Found {total_opportunities} potential opportunities", "SUCCESS")

        return opportunities

    async def _generate_recommendations(
        self,
        context: WaveContext,
        technical_analysis: Dict,
        market_analysis: Dict,
        opportunity_scan: Dict
    ) -> List[Dict[str, Any]]:
        """
        Generate actionable trading recommendations

        Combines all analyses to produce specific trade recommendations
        """
        positions = context.get("positions", [])
        account_info = context.get("account_info", {})
        recommendations = []

        # Generate position adjustment recommendations
        for position in positions:
            tech = next(
                (t for t in technical_analysis["positions"] if t["stock_code"] == position["stock_code"]),
                None
            )

            if not tech:
                continue

            rec = {
                "type": "position_adjustment",
                "stock_code": position["stock_code"],
                "stock_name": position["stock_name"],
                "action": tech["recommendation"]["action"],
                "quantity": tech["recommendation"].get("quantity", 0),
                "reason": tech["recommendation"]["reason"],
                "confidence": tech["confidence"],
                "current_price": position["current_price"],
                "target_price": tech["recommendation"].get("target_price"),
                "stop_loss": tech["recommendation"].get("stop_loss")
            }

            recommendations.append(rec)

        # Generate new position recommendations
        for opp_type in ["breakout_stocks", "oversold_stocks", "momentum_stocks"]:
            for opp in opportunity_scan.get(opp_type, []):
                rec = {
                    "type": "new_position",
                    "stock_code": opp["code"],
                    "stock_name": opp["name"],
                    "action": opp["action"],
                    "quantity": self._calculate_position_size(opp["current_price"], account_info),
                    "reason": opp["reason"],
                    "confidence": 0.7,
                    "current_price": opp["current_price"],
                    "target_price": opp["target_price"],
                    "stop_loss": opp["stop_loss"]
                }

                recommendations.append(rec)

        # Sort by confidence
        recommendations.sort(key=lambda x: x["confidence"], reverse=True)

        self.log(f"Generated {len(recommendations)} recommendations", "SUCCESS")

        return recommendations

    def _generate_technical_recommendation(self, position: Dict) -> Dict[str, Any]:
        """Generate recommendation based on position performance"""
        profit_loss_pct = position.get("profit_loss_pct", 0)

        if profit_loss_pct > 10:
            return {
                "action": "reduce",
                "quantity": int(position["quantity"] * 0.3),
                "reason": f"盈利{profit_loss_pct:.1f}%，建议部分止盈",
                "target_price": position["current_price"] * 1.05,
                "stop_loss": position["cost_price"]
            }
        elif profit_loss_pct < -8:
            return {
                "action": "hold_or_increase",
                "quantity": int(position["quantity"] * 0.2),
                "reason": f"亏损{profit_loss_pct:.1f}%，考虑补仓摊低成本",
                "target_price": position["cost_price"] * 1.1,
                "stop_loss": position["current_price"] * 0.95
            }
        else:
            return {
                "action": "hold",
                "quantity": 0,
                "reason": f"盈亏{profit_loss_pct:.1f}%，继续持有观察",
                "target_price": position["current_price"] * 1.1,
                "stop_loss": position["cost_price"] * 0.95
            }

    def _calculate_position_size(self, price: float, account_info: Dict) -> int:
        """Calculate position size based on risk management rules"""
        available_cash = account_info.get("available_cash", 0)
        max_position_ratio = 0.1  # Max 10% per position
        position_value = min(available_cash * max_position_ratio, 50000)  # Max ¥50k
        return int(position_value / price / 100) * 100  # Round to nearest 100 shares

    def _summarize_technical_analysis(self, analyses: List[Dict]) -> str:
        """Generate summary of technical analysis"""
        bullish_count = sum(1 for a in analyses if a["recommendation"]["action"] in ["reduce", "hold"])
        bearish_count = len(analyses) - bullish_count

        summary_parts = []
        summary_parts.append(f"技术分析完成: {len(analyses)}只股票")
        summary_parts.append(f"看多: {bullish_count}只, 看空: {bearish_count}只")

        avg_confidence = sum(a["confidence"] for a in analyses) / len(analyses) if analyses else 0
        summary_parts.append(f"平均置信度: {avg_confidence*100:.0f}%")

        return "\n".join(summary_parts)

    def _extract_result(self, result: Any, default: Any) -> Any:
        """Safely extract result from asyncio.gather return"""
        if isinstance(result, Exception):
            self.log(f"Error: {result}", "ERROR")
            return default
        return result
