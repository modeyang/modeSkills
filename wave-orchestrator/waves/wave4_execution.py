#!/usr/bin/env python3
"""
Wave 4: Execution - Trade execution and order management

Responsible for:
- Order submission
- Execution monitoring
- Filled order tracking
- Position updates
"""
from typing import Dict, Any, List
from datetime import datetime
import asyncio
from .base_wave import BaseWave, WaveContext


class OrderStatus:
    """Order status constants"""
    PENDING = "pending"
    SUBMITTED = "submitted"
    PARTIAL_FILLED = "partial_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"
    FAILED = "failed"


class Wave4Execution(BaseWave):
    """
    Wave 4: Execution Phase

    Executes approved orders and tracks their status
    """

    def __init__(self):
        super().__init__("Wave4-Execution", 4)

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute Wave 4: Submit and monitor orders

        Returns:
            Dict containing:
                - executed_orders: Successfully executed orders
                - failed_orders: Failed orders with reasons
                - execution_summary: Execution statistics
                - position_updates: Updated position information
        """
        await self.pre_execute(context)

        # Validate context
        if not self.validate_context(context, ["approved_orders"]):
            error_result = {
                "status": "error",
                "error": "No approved orders to execute"
            }
            await self.post_execute(context, error_result)
            return error_result

        try:
            approved_orders = context.get("approved_orders", [])

            if not approved_orders:
                result = {
                    "status": "success",
                    "message": "No orders to execute",
                    "executed_orders": [],
                    "failed_orders": [],
                    "execution_summary": self._generate_empty_summary()
                }
                await self.post_execute(context, result)
                return result

            # Step 1: Submit orders in parallel
            self.log(f"Submitting {len(approved_orders)} orders", "INFO")
            submission_results = await asyncio.gather(
                *[self._submit_order(order, context) for order in approved_orders],
                return_exceptions=True
            )

            # Step 2: Process submission results
            executed_orders = []
            failed_orders = []

            for i, result in enumerate(submission_results):
                if isinstance(result, Exception):
                    failed_orders.append({
                        "order": approved_orders[i],
                        "reason": f"Submission error: {result}"
                    })
                elif result["status"] == OrderStatus.FAILED:
                    failed_orders.append(result)
                else:
                    executed_orders.append(result)

            # Step 3: Monitor execution
            if executed_orders:
                self.log(f"Monitoring {len(executed_orders)} orders", "INFO")
                await asyncio.sleep(2)  # Simulate execution time
                monitored_orders = await self._monitor_execution(executed_orders)
            else:
                monitored_orders = []

            # Step 4: Update positions
            self.log("Updating position information", "INFO")
            position_updates = await self._update_positions(monitored_orders, context)

            # Step 5: Store in context
            context.set("executed_orders", monitored_orders)
            context.set("position_updates", position_updates)

            # Step 6: Generate execution summary
            execution_summary = self._generate_execution_summary(
                monitored_orders,
                failed_orders,
                position_updates
            )

            result = {
                "status": "success",
                "executed_orders": monitored_orders,
                "failed_orders": failed_orders,
                "position_updates": position_updates,
                "execution_summary": execution_summary,
                "timestamp": datetime.now().isoformat()
            }

            await self.post_execute(context, result)
            return result

        except Exception as e:
            error_result = self.format_error(e)
            await self.post_execute(context, error_result)
            return error_result

    async def _submit_order(self, order: Dict, context: WaveContext) -> Dict[str, Any]:
        """
        Submit a single order to the broker

        Args:
            order: Order dictionary
            context: Wave context

        Returns:
            Order submission result
        """
        self.log(f"Submitting {order['action']} order for {order['stock_name']}", "INFO")

        # Call Trade Executor subagent
        response = await self.call_subagent(
            "trade-executor",
            f"Submit {order['action']} order: {order['stock_name']} {order['quantity']}股 @ ¥{order['price']:.2f}"
        )

        # Simulate order submission
        submission_result = {
            "order_id": f"ORD{datetime.now().strftime('%Y%m%d%H%M%S')}{order['stock_code']}",
            "stock_code": order["stock_code"],
            "stock_name": order["stock_name"],
            "action": order["action"],
            "quantity": order["quantity"],
            "price": order["price"],
            "order_type": order.get("order_type", "limit"),
            "status": OrderStatus.SUBMITTED,
            "submitted_at": datetime.now().isoformat(),
            "validation": order.get("validation", {})
        }

        # Simulate execution result
        import random
        execution_delay = random.uniform(0.5, 3.0)
        filled_price = order["price"] * random.uniform(0.995, 1.005)

        submission_result.update({
            "filled_quantity": order["quantity"],
            "filled_price": round(filled_price, 2),
            "execution_time": round(execution_delay, 2),
            "status": OrderStatus.FILLED,
            "filled_at": datetime.now().isoformat()
        })

        self.log(f"Order filled: {order['stock_name']} {order['quantity']}股 @ ¥{filled_price:.2f}", "SUCCESS")

        return submission_result

    async def _monitor_execution(self, orders: List[Dict]) -> List[Dict]:
        """
        Monitor order execution status

        Args:
            orders: List of submitted orders

        Returns:
            List of orders with updated status
        """
        monitored_orders = []

        for order in orders:
            # In real implementation, would poll broker API
            # For simulation, assume all filled
            order["monitoring_complete"] = True
            order["final_status"] = order["status"]
            monitored_orders.append(order)

        self.log(f"Monitoring complete: {len(monitored_orders)} orders", "SUCCESS")

        return monitored_orders

    async def _update_positions(self, executed_orders: List[Dict], context: WaveContext) -> Dict[str, Any]:
        """
        Update positions based on executed orders

        Args:
            executed_orders: List of executed orders
            context: Wave context

        Returns:
            Updated position information
        """
        current_positions = context.get("positions", []).copy()
        position_updates = {
            "added": [],
            "modified": [],
            "removed": [],
            "cash_impact": 0.0
        }

        for order in executed_orders:
            if order["status"] != OrderStatus.FILLED:
                continue

            stock_code = order["stock_code"]

            if order["action"] in ["buy", "buy_small"]:
                # Buy order - add or modify position
                existing = next(
                    (p for p in current_positions if p["stock_code"] == stock_code),
                    None
                )

                if existing:
                    # Update existing position
                    old_quantity = existing["quantity"]
                    old_cost = existing["cost_price"]

                    new_quantity = old_quantity + order["filled_quantity"]
                    new_cost = ((old_quantity * old_cost) + (order["filled_quantity"] * order["filled_price"])) / new_quantity

                    existing["quantity"] = new_quantity
                    existing["cost_price"] = round(new_cost, 2)
                    existing["current_price"] = order["filled_price"]
                    existing["market_value"] = round(new_quantity * order["filled_price"], 2)

                    position_updates["modified"].append({
                        "stock_code": stock_code,
                        "stock_name": order["stock_name"],
                        "change": f"+{order['filled_quantity']}股 @ ¥{order['filled_price']:.2f}"
                    })
                else:
                    # Add new position
                    new_position = {
                        "stock_code": stock_code,
                        "stock_name": order["stock_name"],
                        "quantity": order["filled_quantity"],
                        "cost_price": order["filled_price"],
                        "current_price": order["filled_price"],
                        "market_value": round(order["filled_quantity"] * order["filled_price"], 2),
                        "profit_loss": 0.0,
                        "profit_loss_pct": 0.0,
                        "weight": 0.0
                    }
                    current_positions.append(new_position)

                    position_updates["added"].append({
                        "stock_code": stock_code,
                        "stock_name": order["stock_name"],
                        "quantity": order["filled_quantity"],
                        "cost_price": order["filled_price"]
                    })

                # Update cash impact
                position_updates["cash_impact"] -= order["filled_quantity"] * order["filled_price"]

            elif order["action"] in ["sell", "reduce"]:
                # Sell order - reduce or remove position
                existing = next(
                    (p for p in current_positions if p["stock_code"] == stock_code),
                    None
                )

                if existing:
                    if existing["quantity"] <= order["filled_quantity"]:
                        # Complete sell - remove position
                        current_positions.remove(existing)
                        position_updates["removed"].append({
                            "stock_code": stock_code,
                            "stock_name": order["stock_name"],
                            "quantity": existing["quantity"]
                        })
                    else:
                        # Partial sell - update position
                        existing["quantity"] -= order["filled_quantity"]
                        existing["market_value"] = round(existing["quantity"] * order["filled_price"], 2)

                        position_updates["modified"].append({
                            "stock_code": stock_code,
                            "stock_name": order["stock_name"],
                            "change": f"-{order['filled_quantity']}股 @ ¥{order['filled_price']:.2f}"
                        })

                    # Update cash impact
                    position_updates["cash_impact"] += order["filled_quantity"] * order["filled_price"]

        # Store updated positions
        position_updates["updated_positions"] = current_positions

        self.log(f"Position updates: {len(position_updates['added'])} added, {len(position_updates['modified'])} modified, {len(position_updates['removed'])} removed", "SUCCESS")

        return position_updates

    def _generate_execution_summary(
        self,
        executed_orders: List[Dict],
        failed_orders: List[Dict],
        position_updates: Dict
    ) -> Dict[str, Any]:
        """Generate execution summary"""
        total_orders = len(executed_orders) + len(failed_orders)
        success_rate = len(executed_orders) / total_orders if total_orders > 0 else 0

        total_value = sum(
            o["filled_quantity"] * o["filled_price"]
            for o in executed_orders
            if o["status"] == OrderStatus.FILLED
        )

        summary = {
            "total_orders": total_orders,
            "successful": len(executed_orders),
            "failed": len(failed_orders),
            "success_rate": round(success_rate * 100, 1),
            "total_value": round(total_value, 2),
            "cash_impact": round(position_updates.get("cash_impact", 0), 2),
            "positions_added": len(position_updates.get("added", [])),
            "positions_modified": len(position_updates.get("modified", [])),
            "positions_removed": len(position_updates.get("removed", []))
        }

        return summary

    def _generate_empty_summary(self) -> Dict[str, Any]:
        """Generate summary for no orders"""
        return {
            "total_orders": 0,
            "successful": 0,
            "failed": 0,
            "success_rate": 0.0,
            "total_value": 0.0,
            "cash_impact": 0.0,
            "positions_added": 0,
            "positions_modified": 0,
            "positions_removed": 0,
            "message": "No orders were executed"
        }
