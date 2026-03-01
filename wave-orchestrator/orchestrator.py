#!/usr/bin/env python3
"""
Wave Orchestrator - Main coordination engine for A股交易智能体

A 5-wave orchestration system that coordinates specialized Subagents
for intelligent A-share trading operations.

Wave Flow:
- Analysis: Wave 1 → Wave 2 → Wave 3
- Execution: Wave 1 → Wave 3 → Wave 4
- Monitoring: Wave 5 (continuous)
"""
import asyncio
import sys
from typing import Dict, Any, Optional
from datetime import datetime
from waves.wave1_review import Wave1Review
from waves.wave2_planning import Wave2Planning
from waves.wave3_validation import Wave3Validation
from waves.wave4_execution import Wave4Execution
from waves.wave5_monitoring import Wave5Monitoring
from waves.base_wave import WaveContext


class WaveOrchestrator:
    """
    Main orchestrator for 5-wave process

    Coordinates 5 specialized Subagents through a structured wave process
    for intelligent A-share trading operations.
    """

    def __init__(self):
        self.context: Optional[WaveContext] = None
        self.waves = {
            "wave1": Wave1Review(),
            "wave2": Wave2Planning(),
            "wave3": Wave3Validation(),
            "wave4": Wave4Execution(),
            "wave5": Wave5Monitoring()
        }
        self.execution_history = []

    async def process_request(self, user_request: str) -> Dict[str, Any]:
        """
        Process user request through appropriate waves

        Args:
            user_request: User's natural language request

        Returns:
            Final result with all wave outputs
        """
        print("=" * 70)
        print(f"🚀 A股交易智能体 - Wave Orchestrator")
        print("=" * 70)
        print(f"📝 用户请求: {user_request}")
        print(f"⏰ 开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 70)

        # Step 1: Identify request type
        request_type = self._identify_request_type(user_request)
        print(f"\n🔍 请求类型识别: {request_type.upper()}")

        # Step 2: Initialize context
        self.context = WaveContext(
            user_request=user_request,
            request_type=request_type
        )

        # Step 3: Execute waves based on request type
        try:
            if request_type == "analysis":
                results = await self._execute_analysis_flow()
            elif request_type == "execution":
                results = await self._execute_execution_flow()
            elif request_type == "monitoring":
                results = await self._execute_monitoring_flow()
            else:
                raise ValueError(f"Unknown request type: {request_type}")

            # Step 4: Store execution history
            self.execution_history.append({
                "request": user_request,
                "request_type": request_type,
                "timestamp": datetime.now().isoformat(),
                "results": results
            })

            # Step 5: Display final report
            print("\n" + "=" * 70)
            print("📊 执行完成")
            print("=" * 70)
            print(results.get("final_report", "执行完成"))
            print("=" * 70)

            return results

        except Exception as e:
            error_result = {
                "status": "error",
                "error": str(e),
                "error_type": type(e).__name__
            }
            print(f"\n❌ 执行失败: {e}")
            return error_result

    def _identify_request_type(self, request: str) -> str:
        """
        Identify the type of user request

        Returns:
            "analysis", "execution", or "monitoring"
        """
        request_lower = request.lower()

        # Execution keywords
        execution_keywords = ["买入", "卖出", "下单", "交易", "执行", "buy", "sell", "order", "trade"]
        if any(word in request_lower for word in execution_keywords):
            return "execution"

        # Monitoring keywords
        monitoring_keywords = ["监控", "提醒", "警报", "观察", "monitor", "alert", "watch"]
        if any(word in request_lower for word in monitoring_keywords):
            return "monitoring"

        # Default to analysis
        return "analysis"

    async def _execute_analysis_flow(self) -> Dict[str, Any]:
        """
        Execute analysis flow: Wave 1 → Wave 2 → Wave 3

        Used for: portfolio analysis, market overview, recommendations
        """
        print("\n🌊 执行分析流程: Wave 1 → Wave 2 → Wave 3")
        results = {}

        # Wave 1: Review (parallel data collection)
        print("\n" + "─" * 70)
        wave1_result = await self.waves["wave1"].execute(self.context)
        results["wave1"] = wave1_result

        if wave1_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 1 failed: " + wave1_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("数据收集失败", wave1_result)
            }

        # Wave 2: Planning (parallel analysis)
        print("\n" + "─" * 70)
        wave2_result = await self.waves["wave2"].execute(self.context)
        results["wave2"] = wave2_result

        if wave2_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 2 failed: " + wave2_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("分析失败", wave2_result)
            }

        # Wave 3: Validation (risk control)
        print("\n" + "─" * 70)
        wave3_result = await self.waves["wave3"].execute(self.context)
        results["wave3"] = wave3_result

        if wave3_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 3 failed: " + wave3_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("风控审核失败", wave3_result)
            }

        # Generate final report
        results["final_report"] = self._generate_analysis_report(results)
        results["status"] = "success"

        return results

    async def _execute_execution_flow(self) -> Dict[str, Any]:
        """
        Execute trading flow: Wave 1 → Wave 3 → Wave 4

        Used for: executing trades, placing orders
        """
        print("\n🌊 执行交易流程: Wave 1 → Wave 3 → Wave 4")
        results = {}

        # Wave 1: Review (data validation)
        print("\n" + "─" * 70)
        wave1_result = await self.waves["wave1"].execute(self.context)
        results["wave1"] = wave1_result

        if wave1_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 1 failed: " + wave1_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("数据验证失败", wave1_result)
            }

        # Wave 3: Validation (risk control - CRITICAL for trades)
        print("\n" + "─" * 70)
        wave3_result = await self.waves["wave3"].execute(self.context)
        results["wave3"] = wave3_result

        if wave3_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 3 failed: " + wave3_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("风控审核失败", wave3_result)
            }

        # Wave 4: Execution (only if approved)
        if wave3_result.get("decision_summary", {}).get("can_execute", False):
            print("\n" + "─" * 70)
            wave4_result = await self.waves["wave4"].execute(self.context)
            results["wave4"] = wave4_result

            if wave4_result.get("status") == "error":
                return {
                    "status": "error",
                    "error": "Wave 4 failed: " + wave4_result.get("error", "Unknown error"),
                    "final_report": self._format_error_report("订单执行失败", wave4_result)
                }
        else:
            print("\n❌ 交易被风控否决")
            print(f"原因: {wave3_result.get('decision_summary', {}).get('decision_reason', '未知原因')}")
            results["wave4"] = {
                "status": "rejected",
                "reason": wave3_result.get("decision_summary", {}).get("decision_reason", "风控否决")
            }

        # Generate final report
        results["final_report"] = self._generate_execution_report(results)
        results["status"] = "success"

        return results

    async def _execute_monitoring_flow(self) -> Dict[str, Any]:
        """
        Execute monitoring flow: Wave 5 (continuous)

        Used for: setting up continuous monitoring
        """
        print("\n🌊 执行监控流程: Wave 5 (continuous)")
        results = {}

        # Wave 5: Monitoring (continuous monitoring)
        print("\n" + "─" * 70)
        wave5_result = await self.waves["wave5"].execute(self.context)
        results["wave5"] = wave5_result

        if wave5_result.get("status") == "error":
            return {
                "status": "error",
                "error": "Wave 5 failed: " + wave5_result.get("error", "Unknown error"),
                "final_report": self._format_error_report("监控启动失败", wave5_result)
            }

        # Generate final report
        results["final_report"] = self._generate_monitoring_report(results)
        results["status"] = "success"

        return results

    def _generate_analysis_report(self, results: Dict) -> str:
        """Generate final analysis report"""
        report = []
        report.append("# A股交易分析报告\n")
        report.append(f"📅 生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        # Wave 1: Data summary
        report.append("\n## 一、持仓概览")
        wave1 = results.get("wave1", {})
        if wave1.get("status") == "success":
            summary = wave1.get("summary", "")
            report.append(summary)

        # Wave 2: Analysis and recommendations
        report.append("\n## 二、技术分析与建议")
        wave2 = results.get("wave2", {})
        if wave2.get("status") == "success":
            tech_analysis = wave2.get("technical_analysis", {})
            if tech_analysis.get("summary"):
                report.append(tech_analysis["summary"])

            recommendations = wave2.get("recommendations", [])
            if recommendations:
                report.append(f"\n📋 交易建议 ({len(recommendations)}个):")
                for i, rec in enumerate(recommendations[:10], 1):
                    action_emoji = {
                        "buy": "🟢",
                        "sell": "🔴",
                        "hold": "⏸️",
                        "reduce": "🟡"
                    }.get(rec.get("action", ""), "•")

                    report.append(
                        f"{i}. {action_emoji} **{rec['stock_name']}** ({rec['stock_code']}) - "
                        f"{rec.get('action', '').upper()} {rec.get('quantity', 0)}股\n"
                        f"   - 理由: {rec.get('reason', '')}\n"
                        f"   - 置信度: {rec.get('confidence', 0)*100:.0f}%"
                    )

        # Wave 3: Risk decision
        report.append("\n## 三、风控审核")
        wave3 = results.get("wave3", {})
        if wave3.get("status") == "success":
            decision_summary = wave3.get("decision_summary", {})
            decision = decision_summary.get("overall_decision", "UNKNOWN")
            reason = decision_summary.get("decision_reason", "")

            emoji = "✅" if "APPROVE" in decision else "❌"
            report.append(f"{emoji} 风控决定: {decision}")
            report.append(f"原因: {reason}")

            # Risk metrics
            risk_metrics = wave3.get("risk_metrics", {})
            if risk_metrics:
                report.append(f"\n📊 风险指标:")
                report.append(f"- 风险评分: {risk_metrics.get('overall_risk_score', 0)}/10")
                report.append(f"- 最大持仓: {risk_metrics.get('concentration', {}).get('max_single', 0)*100:.1f}%")
                report.append(f"- 波动率: {risk_metrics.get('volatility', {}).get('level', 'unknown')}")

        return "\n".join(report)

    def _generate_execution_report(self, results: Dict) -> str:
        """Generate execution confirmation report"""
        report = []
        report.append("# 交易执行确认")
        report.append(f"📅 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        wave4 = results.get("wave4", {})

        if wave4.get("status") == "rejected":
            report.append("\n❌ 交易被风控否决")
            report.append(f"原因: {wave4.get('reason', '未知原因')}")
        elif wave4.get("status") == "success":
            execution_summary = wave4.get("execution_summary", {})
            report.append(f"\n✅ 交易执行成功")
            report.append(f"- 成交订单: {execution_summary.get('successful', 0)}个")
            report.append(f"- 失败订单: {execution_summary.get('failed', 0)}个")
            report.append(f"- 成交金额: ¥{execution_summary.get('total_value', 0):,.2f}")

            # Executed orders
            executed_orders = wave4.get("executed_orders", [])
            if executed_orders:
                report.append(f"\n📋 成交明细:")
                for order in executed_orders:
                    action_emoji = "🟢" if order["action"] in ["buy", "buy_small"] else "🔴"
                    report.append(
                        f"{action_emoji} {order['stock_name']} - "
                        f"{order['action'].upper()} {order['filled_quantity']}股 "
                        f"@ ¥{order['filled_price']:.2f}"
                    )

            # Position updates
            position_updates = wave4.get("position_updates", {})
            if position_updates:
                report.append(f"\n📊 持仓变动:")
                report.append(f"- 新增: {len(position_updates.get('added', []))}只")
                report.append(f"- 修改: {len(position_updates.get('modified', []))}只")
                report.append(f"- 删除: {len(position_updates.get('removed', []))}只")

        return "\n".join(report)

    def _generate_monitoring_report(self, results: Dict) -> str:
        """Generate monitoring status report"""
        wave5 = results.get("wave5", {})

        if wave5.get("status") == "success":
            return wave5.get("monitoring_report", "监控已启动")
        else:
            return "监控启动失败"

    def _format_error_report(self, title: str, error_result: Dict) -> str:
        """Format error report"""
        return f"""# {title}

❌ 错误: {error_result.get('error', '未知错误')}
🔧 错误类型: {error_result.get('error_type', 'Unknown')}

请检查输入或联系系统管理员。
"""


# CLI interface
async def main():
    """Main entry point for CLI usage"""
    if len(sys.argv) < 2:
        print("Usage: python orchestrator.py \"your request\"")
        print("\nExample requests:")
        print("  - 分析我的持仓")
        print("  - 买入100股贵州茅台")
        print("  - 卖出我的宁德时代")
        print("  - 监控我的持仓")
        return

    user_request = " ".join(sys.argv[1:])
    orchestrator = WaveOrchestrator()

    await orchestrator.process_request(user_request)


if __name__ == "__main__":
    asyncio.run(main())
