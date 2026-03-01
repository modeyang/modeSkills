#!/usr/bin/env python3
"""
Wave 5: Monitoring - Continuous monitoring and alerts

Responsible for:
- Real-time position monitoring
- Price alert management
- Performance tracking
- Automated notifications
"""
from typing import Dict, Any, List
from datetime import datetime, timedelta
import asyncio
from .base_wave import BaseWave, WaveContext


class AlertType:
    """Alert type constants"""
    PRICE_ALERT = "price_alert"
    STOP_LOSS = "stop_loss"
    TARGET_PRICE = "target_price"
    RISK_LIMIT = "risk_limit"
    MARKET_EVENT = "market_event"


class AlertSeverity:
    """Alert severity levels"""
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class Wave5Monitoring(BaseWave):
    """
    Wave 5: Monitoring Phase

    Provides continuous monitoring for positions and market conditions
    """

    def __init__(self):
        super().__init__("Wave5-Monitoring", 5)
        self.monitoring_active = False
        self.alerts = []

    async def execute(self, context: WaveContext) -> Dict[str, Any]:
        """
        Execute Wave 5: Start continuous monitoring

        Returns:
            Dict containing:
                - monitoring_status: Monitoring status
                - active_alerts: Current alerts
                - monitoring_config: Configuration settings
        """
        await self.pre_execute(context)

        try:
            # Get current positions
            positions = context.get("positions", [])
            updated_positions = context.get("position_updates", {}).get("updated_positions", positions)

            # Step 1: Initialize monitoring
            self.log("Initializing continuous monitoring", "INFO")
            monitoring_config = await self._initialize_monitoring(updated_positions, context)

            # Step 2: Check current alerts
            self.log("Checking for alerts", "INFO")
            current_alerts = await self._check_alerts(updated_positions, context)

            # Step 3: Set up monitoring tasks
            self.log("Setting up monitoring tasks", "INFO")
            monitoring_tasks = await self._setup_monitoring_tasks(updated_positions, monitoring_config)

            # Step 4: Generate monitoring report
            monitoring_report = self._generate_monitoring_report(
                updated_positions,
                current_alerts,
                monitoring_config
            )

            result = {
                "status": "success",
                "monitoring_active": True,
                "monitored_positions": len(updated_positions),
                "active_alerts": current_alerts,
                "monitoring_config": monitoring_config,
                "monitoring_tasks": monitoring_tasks,
                "monitoring_report": monitoring_report,
                "timestamp": datetime.now().isoformat()
            }

            await self.post_execute(context, result)
            return result

        except Exception as e:
            error_result = self.format_error(e)
            await self.post_execute(context, error_result)
            return error_result

    async def _initialize_monitoring(self, positions: List[Dict], context: WaveContext) -> Dict[str, Any]:
        """
        Initialize monitoring configuration

        Sets up:
            - Price alerts for all positions
            - Stop loss monitoring
            - Target price alerts
            - Risk limit checks
        """
        config = {
            "check_interval": 30,  # Check every 30 seconds
            "price_threshold": 0.02,  # 2% price change triggers alert
            "risk_check_interval": 300,  # Risk check every 5 minutes
            "alert_cooldown": 600,  # Alert cooldown: 10 minutes
            "notifications": {
                "enabled": True,
                "channels": ["log", "email"],  # Available: log, email, sms, webhook
                "severity_threshold": "warning"  # Minimum severity for notification
            },
            "monitored_stocks": []
        }

        # Add monitoring rules for each position
        for position in positions:
            stock_config = {
                "stock_code": position["stock_code"],
                "stock_name": position["stock_name"],
                "current_price": position["current_price"],
                "alerts": {
                    "stop_loss": position.get("stop_loss", position["cost_price"] * 0.95),
                    "target_price": position.get("target_price", position["cost_price"] * 1.10),
                    "price_high": position["current_price"] * 1.02,
                    "price_low": position["current_price"] * 0.98
                },
                "risk_limits": {
                    "max_loss": position["market_value"] * 0.05,
                    "max_gain": position["market_value"] * 0.10
                }
            }
            config["monitored_stocks"].append(stock_config)

        self.log(f"Monitoring initialized for {len(config['monitored_stocks'])} positions", "SUCCESS")

        return config

    async def _check_alerts(self, positions: List[Dict], context: WaveContext) -> List[Dict[str, Any]]:
        """
        Check for current alerts

        Checks:
            - Stop loss triggers
            - Target price reached
            - Significant price movements
            - Risk limit breaches
        """
        alerts = []

        for position in positions:
            # Get current market data
            market_data = await self._get_current_price(position["stock_code"])
            current_price = market_data.get("current_price", position["current_price"])

            # Check 1: Stop loss
            stop_loss = position.get("stop_loss", position["cost_price"] * 0.95)
            if current_price <= stop_loss:
                alerts.append({
                    "type": AlertType.STOP_LOSS,
                    "severity": AlertSeverity.CRITICAL,
                    "stock_code": position["stock_code"],
                    "stock_name": position["stock_name"],
                    "message": f"触发止损: 当前价¥{current_price:.2f} <= 止损价¥{stop_loss:.2f}",
                    "current_price": current_price,
                    "trigger_price": stop_loss,
                    "suggested_action": "sell",
                    "timestamp": datetime.now().isoformat()
                })

            # Check 2: Target price
            target_price = position.get("target_price", position["cost_price"] * 1.10)
            if current_price >= target_price:
                alerts.append({
                    "type": AlertType.TARGET_PRICE,
                    "severity": AlertSeverity.INFO,
                    "stock_code": position["stock_code"],
                    "stock_name": position["stock_name"],
                    "message": f"达到目标价: 当前价¥{current_price:.2f} >= 目标价¥{target_price:.2f}",
                    "current_price": current_price,
                    "target_price": target_price,
                    "suggested_action": "consider_taking_profit",
                    "timestamp": datetime.now().isoformat()
                })

            # Check 3: Price movement
            price_change_pct = (current_price - position["current_price"]) / position["current_price"]
            if abs(price_change_pct) >= 0.03:  # 3% movement
                alerts.append({
                    "type": AlertType.PRICE_ALERT,
                    "severity": AlertSeverity.WARNING if price_change_pct > 0 else AlertSeverity.INFO,
                    "stock_code": position["stock_code"],
                    "stock_name": position["stock_name"],
                    "message": f"价格波动: {price_change_pct*100:+.1f}%",
                    "current_price": current_price,
                    "previous_price": position["current_price"],
                    "change_pct": price_change_pct,
                    "timestamp": datetime.now().isoformat()
                })

            # Check 4: Risk limit (loss > 10%)
            profit_loss_pct = position.get("profit_loss_pct", 0)
            if profit_loss_pct < -10:
                alerts.append({
                    "type": AlertType.RISK_LIMIT,
                    "severity": AlertSeverity.CRITICAL,
                    "stock_code": position["stock_code"],
                    "stock_name": position["stock_name"],
                    "message": f"风险预警: 亏损{profit_loss_pct:.1f}%超过10%限制",
                    "current_loss": profit_loss_pct,
                    "suggested_action": "review_position",
                    "timestamp": datetime.now().isoformat()
                })

        # Sort by severity
        severity_order = {AlertSeverity.CRITICAL: 0, AlertSeverity.WARNING: 1, AlertSeverity.INFO: 2}
        alerts.sort(key=lambda x: severity_order.get(x["severity"], 3))

        if alerts:
            self.log(f"Found {len(alerts)} active alerts", "WARNING")
        else:
            self.log("No active alerts", "SUCCESS")

        return alerts

    async def _setup_monitoring_tasks(self, positions: List[Dict], config: Dict) -> List[Dict[str, Any]]:
        """
        Set up continuous monitoring tasks

        Creates:
            - Price check tasks
            - Risk monitoring tasks
            - Alert notification tasks
        """
        tasks = []

        # Task 1: Price monitoring
        tasks.append({
            "name": "price_monitoring",
            "type": "continuous",
            "interval": config["check_interval"],
            "description": f"Monitor prices for {len(positions)} positions every {config['check_interval']}s",
            "action": "check_price_alerts",
            "enabled": True
        })

        # Task 2: Risk monitoring
        tasks.append({
            "name": "risk_monitoring",
            "type": "periodic",
            "interval": config["risk_check_interval"],
            "description": f"Check risk limits every {config['risk_check_interval']}s",
            "action": "check_risk_limits",
            "enabled": True
        })

        # Task 3: Alert notification
        tasks.append({
            "name": "alert_notification",
            "type": "event_driven",
            "description": "Send notifications when alerts are triggered",
            "action": "send_alert_notifications",
            "enabled": config["notifications"]["enabled"]
        })

        # Task 4: Performance tracking
        tasks.append({
            "name": "performance_tracking",
            "type": "periodic",
            "interval": 3600,  # Every hour
            "description": "Track portfolio performance metrics",
            "action": "update_performance_metrics",
            "enabled": True
        })

        self.log(f"Set up {len(tasks)} monitoring tasks", "SUCCESS")

        return tasks

    async def _get_current_price(self, stock_code: str) -> Dict[str, Any]:
        """
        Get current price for a stock

        Args:
            stock_code: Stock code

        Returns:
            Current price data
        """
        # Call MCP server for real-time quote
        response = await self.call_mcp_tool(
            "a-share-market-data",
            "get_realtime_quote",
            {"params": {"stock_code": stock_code}}
        )

        # Simulated response
        return {
            "stock_code": stock_code,
            "current_price": 1680.00,
            "change": 30.00,
            "change_pct": 1.82,
            "volume": 1234567,
            "timestamp": datetime.now().isoformat()
        }

    def _generate_monitoring_report(
        self,
        positions: List[Dict],
        alerts: List[Dict],
        config: Dict
    ) -> str:
        """Generate monitoring status report"""
        report_parts = []

        report_parts.append("# 持仓监控报告")
        report_parts.append(f"\n生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_parts.append(f"监控股票: {len(positions)}只")

        # Summary
        critical_alerts = [a for a in alerts if a["severity"] == AlertSeverity.CRITICAL]
        warning_alerts = [a for a in alerts if a["severity"] == AlertSeverity.WARNING]

        report_parts.append(f"\n## 告警统计")
        report_parts.append(f"- 严重: {len(critical_alerts)}个")
        report_parts.append(f"- 警告: {len(warning_alerts)}个")
        report_parts.append(f"- 信息: {len(alerts) - len(critical_alerts) - len(warning_alerts)}个")

        # Active alerts
        if alerts:
            report_parts.append(f"\n## 活跃告警")
            for alert in alerts[:10]:  # Show top 10
                emoji = {
                    AlertSeverity.CRITICAL: "🔴",
                    AlertSeverity.WARNING: "🟡",
                    AlertSeverity.INFO: "🔵"
                }.get(alert["severity"], "•")

                report_parts.append(f"\n{emoji} **{alert['stock_name']}** ({alert['stock_code']})")
                report_parts.append(f"  - {alert['message']}")
                report_parts.append(f"  - 建议操作: {alert.get('suggested_action', '无')}")

        # Monitoring status
        report_parts.append(f"\n## 监控配置")
        report_parts.append(f"- 检查间隔: {config['check_interval']}秒")
        report_parts.append(f"- 价格阈值: {config['price_threshold']*100:.1f}%")
        report_parts.append(f"- 通知启用: {'是' if config['notifications']['enabled'] else '否'}")

        return "\n".join(report_parts)
