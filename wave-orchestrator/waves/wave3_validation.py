#!/usr/bin/env python3
"""
Wave 3: Validation - Risk control and approval

Responsible for:
- Risk validation for all recommendations
- Position size checks
- Portfolio concentration validation
- Trading approval/rejection decisions
"""
from typing import Dict, Any, List
from datetime import datetime
from enum import Enum
from .base_wave import BaseWave, WaveContext


class RiskDecision(Enum):
    """Risk decision types"""
    APPROVE = "APPROVE"
    APPROVE_CONDITIONAL = "APPROVE_CONDITIONAL"
    REJECT = "REJECT"
    DEFER = "DEFER"


class Wave3Validation(BaseWave):
    """
    Wave 3: Validation Phase

    Performs risk control validation on all recommendations
    and makes approve/reject decisions.
    """

    def __init__(self):
        super().__init__("Wave3-Validation", 3)

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute Wave 3: Risk validation and approval

        Returns:
            Dict containing:
                - approved_orders: Orders approved for execution
                - rejected_orders: Orders rejected with reasons
                - risk_metrics: Current portfolio risk metrics
                - decision_summary: Summary of validation results
        """
        await self.pre_execute(context)

        # Validate context
        if not self.validate_context(context, ["recommendations", "account_info"]):
            error_result = {
                "status": "error",
                "error": "Missing required context data"
            }
            await self.post_execute(context, error_result)
            return error_result

        try:
            recommendations = context.get("recommendations", [])
            account_info = context.get("account_info", {})

            # Step 1: Calculate portfolio risk metrics
            self.log("Calculating portfolio risk metrics", "INFO")
            risk_metrics = await self._calculate_risk_metrics(context)

            # Step 2: Validate each recommendation
            self.log(f"Validating {len(recommendations)} recommendations", "INFO")
            approved_orders = []
            rejected_orders = []

            for rec in recommendations:
                validation_result = await self._validate_recommendation(rec, context, risk_metrics)

                if validation_result["decision"] in [RiskDecision.APPROVE, RiskDecision.APPROVE_CONDITIONAL]:
                    order = self._create_order(rec, validation_result)
                    approved_orders.append(order)
                else:
                    rejected_order = {
                        "stock_code": rec["stock_code"],
                        "stock_name": rec["stock_name"],
                        "action": rec["action"],
                        "reason": validation_result["reason"],
                        "risk_level": validation_result["risk_level"]
                    }
                    rejected_orders.append(rejected_order)

            # Step 3: Portfolio-level validation
            self.log("Performing portfolio-level validation", "INFO")
            portfolio_validation = await self._validate_portfolio(
                approved_orders, context, risk_metrics
            )

            # Step 4: Generate final decision
            decision_summary = self._generate_decision_summary(
                approved_orders,
                rejected_orders,
                risk_metrics,
                portfolio_validation
            )

            # Step 5: Store in context
            context.set("approved_orders", approved_orders)
            context.set("rejected_orders", rejected_orders)
            context.set("risk_metrics", risk_metrics)
            context.set("portfolio_validation", portfolio_validation)

            result = {
                "status": "success",
                "decision": decision_summary["overall_decision"],
                "approved_orders": approved_orders,
                "rejected_orders": rejected_orders,
                "risk_metrics": risk_metrics,
                "portfolio_validation": portfolio_validation,
                "decision_summary": decision_summary,
                "timestamp": datetime.now().isoformat()
            }

            await self.post_execute(context, result)
            return result

        except Exception as e:
            error_result = self.format_error(e)
            await self.post_execute(context, error_result)
            return error_result

    async def _calculate_risk_metrics(self, context: WaveContext) -> Dict[str, Any]:
        """
        Calculate current portfolio risk metrics

        Returns:
            - concentration: Position concentration metrics
            - volatility: Portfolio volatility
            - var: Value at Risk
            - beta: Portfolio beta
            - drawdown: Current drawdown
        """
        positions = context.get("positions", [])
        account_info = context.get("account_info", {})

        # Calculate concentration metrics
        total_value = sum(p["market_value"] for p in positions)
        concentration = {
            "top3_ratio": sum(p["market_value"] for p in sorted(positions, key=lambda x: x["market_value"], reverse=True)[:3]) / total_value if total_value > 0 else 0,
            "max_single": max(p["market_value"] for p in positions) / total_value if positions else 0,
            "industry_concentration": 0.35  # Simulated
        }

        # Simulated risk metrics
        risk_metrics = {
            "concentration": concentration,
            "volatility": {
                "daily": 0.015,
                "annualized": 0.238,
                "level": "medium"
            },
            "var": {
                "daily_95": -7500.00,  # Daily VaR at 95% confidence
                "weekly_95": -16700.00
            },
            "beta": 1.15,
            "drawdown": {
                "current": -0.025,
                "max": -0.082,
                "from_peak": 512000.00
            },
            "leverage": 1.0,  # No margin
            "liquidity": {
                "daily_turnover_ratio": 0.035,
                "level": "good"
            },
            "overall_risk_score": 6.5,  # 0-10 scale
            "risk_tolerance": account_info.get("risk_level", "中等")
        }

        self.log(f"Overall risk score: {risk_metrics['overall_risk_score']}/10", "INFO")

        return risk_metrics

    async def _validate_recommendation(
        self,
        rec: Dict,
        context: WaveContext,
        risk_metrics: Dict
    ) -> Dict[str, Any]:
        """
        Validate a single recommendation against risk rules

        Checks:
            - Position size limits
            - Concentration limits
            - Stop loss validation
            - Risk/reward ratio
            - Account constraints
        """
        validations = []
        risk_score = 0
        reasons = []

        # Check 1: Position size limit
        account_info = context.get("account_info", {})
        max_position_value = account_info.get("total_assets", 0) * 0.15  # Max 15% per position
        position_value = rec.get("quantity", 0) * rec.get("current_price", 0)

        if position_value > max_position_value:
            validations.append(False)
            risk_score += 3
            reasons.append(f"仓位过大: ¥{position_value:,.0f} > 限制¥{max_position_value:,.0f}")
        else:
            validations.append(True)

        # Check 2: Concentration limit
        current_positions = context.get("positions", [])
        same_stock = next((p for p in current_positions if p["stock_code"] == rec["stock_code"]), None)

        if same_stock:
            new_value = same_stock["market_value"] + position_value
            if new_value / account_info.get("total_assets", 1) > 0.20:
                validations.append(False)
                risk_score += 2
                reasons.append(f"单一持仓超限: {new_value/account_info.get('total_assets', 1)*100:.1f}% > 20%")
            else:
                validations.append(True)
        else:
            validations.append(True)

        # Check 3: Stop loss validation
        if rec.get("stop_loss"):
            stop_loss_pct = (rec["stop_loss"] - rec["current_price"]) / rec["current_price"]
            if stop_loss_pct < -0.08:  # More than 8% stop loss
                validations.append(False)
                risk_score += 1
                reasons.append(f"止损幅度过大: {stop_loss_pct*100:.1f}%")
            else:
                validations.append(True)
        else:
            validations.append(False)
            risk_score += 2
            reasons.append("未设置止损")

        # Check 4: Risk/reward ratio
        if rec.get("target_price") and rec.get("stop_loss"):
            reward = rec["target_price"] - rec["current_price"]
            risk = rec["current_price"] - rec["stop_loss"]
            rr_ratio = reward / risk if risk > 0 else 0

            if rr_ratio < 2.0:
                validations.append(False)
                risk_score += 1
                reasons.append(f"盈亏比不佳: {rr_ratio:.2f} < 2.0")
            else:
                validations.append(True)
        else:
            validations.append(True)  # Skip if data not available

        # Determine decision
        if all(validations):
            decision = RiskDecision.APPROVE
            risk_level = "low"
        elif risk_score <= 3:
            decision = RiskDecision.APPROVE_CONDITIONAL
            risk_level = "medium"
        else:
            decision = RiskDecision.REJECT
            risk_level = "high"

        return {
            "decision": decision,
            "risk_score": risk_score,
            "risk_level": risk_level,
            "reason": "; ".join(reasons) if reasons else "通过风控审核",
            "validations": validations
        }

    async def _validate_portfolio(
        self,
        approved_orders: List[Dict],
        context: WaveContext,
        risk_metrics: Dict
    ) -> Dict[str, Any]:
        """
        Portfolio-level validation

        Checks:
            - Total order value vs available cash
            - Portfolio concentration after execution
            - Overall risk score impact
        """
        validations = {}
        warnings = []

        # Check 1: Cash sufficiency
        account_info = context.get("account_info", {})
        buy_orders = [o for o in approved_orders if o["action"] in ["buy", "buy_small"]]

        total_buy_value = sum(
            o["quantity"] * o.get("price", context.get("market_data", {}).get("current_price", 0))
            for o in buy_orders
        )

        available_cash = account_info.get("available_cash", 0)
        if total_buy_value > available_cash:
            validations["cash_sufficiency"] = False
            warnings.append(f"资金不足: 需¥{total_buy_value:,.0f}, 可用¥{available_cash:,.0f}")
        else:
            validations["cash_sufficiency"] = True

        # Check 2: Concentration impact
        current_concentration = risk_metrics["concentration"]["max_single"]
        if current_concentration > 0.35:
            validations["concentration"] = False
            warnings.append(f"持仓集中度过高: {current_concentration*100:.1f}%")
        else:
            validations["concentration"] = True

        # Check 3: Risk score impact
        current_risk_score = risk_metrics["overall_risk_score"]
        if current_risk_score > 7.0:
            validations["risk_level"] = False
            warnings.append(f"整体风险过高: {current_risk_score}/10")
        else:
            validations["risk_level"] = True

        # Check 4: Order count limit
        if len(approved_orders) > 5:
            validations["order_count"] = False
            warnings.append(f"订单数量过多: {len(approved_orders)}单")
        else:
            validations["order_count"] = True

        passed = all(validations.values())

        return {
            "passed": passed,
            "validations": validations,
            "warnings": warnings,
            "total_orders": len(approved_orders),
            "total_value": total_buy_value
        }

    def _create_order(self, rec: Dict, validation: Dict) -> Dict[str, Any]:
        """Create an executable order from recommendation"""
        return {
            "stock_code": rec["stock_code"],
            "stock_name": rec["stock_name"],
            "action": rec["action"],
            "quantity": rec["quantity"],
            "price": rec.get("current_price"),
            "order_type": "limit",  # Limit order
            "time_in_force": "DAY",  # Day order
            "stop_loss": rec.get("stop_loss"),
            "target_price": rec.get("target_price"),
            "validation": validation,
            "status": "pending"
        }

    def _generate_decision_summary(
        self,
        approved_orders: List[Dict],
        rejected_orders: List[Dict],
        risk_metrics: Dict,
        portfolio_validation: Dict
    ) -> Dict[str, Any]:
        """Generate decision summary"""
        approved_count = len(approved_orders)
        rejected_count = len(rejected_orders)

        if not portfolio_validation["passed"]:
            overall_decision = "REJECT_PORTFOLIO"
            decision_reason = f"投资组合级别审核未通过: {'; '.join(portfolio_validation['warnings'])}"
        elif approved_count == 0:
            overall_decision = "REJECT_ALL"
            decision_reason = f"所有{rejected_count}个建议被风控否决"
        else:
            overall_decision = "APPROVE_PARTIAL" if rejected_count > 0 else "APPROVE_ALL"
            decision_reason = f"批准{approved_count}单, 否决{rejected_count}单"

        return {
            "overall_decision": overall_decision,
            "decision_reason": decision_reason,
            "approved_count": approved_count,
            "rejected_count": rejected_count,
            "risk_score": risk_metrics["overall_risk_score"],
            "portfolio_passed": portfolio_validation["passed"],
            "can_execute": portfolio_validation["passed"] and approved_count > 0
        }
