"""Offline contract checks for the deployable workflow documentation."""
from __future__ import annotations

import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]


def read(relative: str) -> str:
    return (SKILL / relative).read_text(encoding="utf-8")


class WorkflowDocsTest(unittest.TestCase):
    def test_skill_and_readme_state_trigger_and_boundaries(self) -> None:
        for path in ("SKILL.md", "README.md"):
            with self.subTest(path=path):
                text = read(path)
                for token in ("触发", "普通问答", "不默认持续监控", "不写 INVESTRAG", "点名主题",
                              "Top10", "缺口", "缺失数据不代表没有风险", "仅供理论学习和理论练习使用，不构成投资建议"):
                    self.assertIn(token, text)

    def test_skill_workflow_order_is_market_to_holdings(self) -> None:
        body = read("SKILL.md").split("---\n", 2)[2]
        steps = ["1. **市场**", "2. **板块**", "3. **个股**", "4. **动量**",
                 "5. **变化更新**", "6. **持仓**"]
        positions = []
        for step in steps:
            self.assertIn(step, body)
            positions.append(body.index(step))
        self.assertEqual(positions, sorted(positions))

    def test_three_capability_tiers_and_limits_are_documented(self) -> None:
        text = read("SKILL.md")
        for token in ("分钟序列", "连续快照", "单次快照", "5/15/30", "VWAP",
                      "unavailable", "间隔", "未验证分钟级完整覆盖", "描述性"):
            self.assertIn(token, text)

    def test_script_interfaces_are_documented(self) -> None:
        for path in ("SKILL.md", "README.md"):
            with self.subTest(path=path):
                text = read(path)
                for token in ("intraday_metrics.py", "momentum", "theme_analysis.py",
                              "snapshot_store.py", "holdings_analysis.py"):
                    self.assertIn(token, text)

    def test_live_smoke_record_states_sources_times_and_degradation(self) -> None:
        text = read("references/live-smoke-20261113.md")
        for token in ("get_quote(000001)", "source=sina", "2026-11-13T16:11:00+08:00",
                      "2026-11-13T09:51:05Z", "get_market_review(A)",
                      "get_market_capabilities(A)", "北京时间", "未验证", "单次快照"):
            self.assertIn(token, text)
        self.assertNotIn("已验证分钟级完整覆盖", text)

    def test_direct_tool_flow_privacy_and_report_template_are_documented(self) -> None:
        skill = read('SKILL.md')
        readme = read('README.md')
        template = read('references/report-template.md')
        for token in ('get_trading_phase(CN)', 'get_market_review(A)', 'portfolio-sync',
                      'momentum_ranking', 'attention_order', 'news_unavailable'):
            self.assertIn(token, skill)
            self.assertIn(token, readme)
        for token in ('一次性完整报告', '增量更新', '市场', '行业与概念', '主题与个股',
                      '动量', '变化', '持仓', '不得进入公开服务'):
            self.assertIn(token, template)

    def test_analysis_references_match_reported_status_and_numeric_contracts(self) -> None:
        holdings = read('references/holdings-analysis.md')
        themes = read('references/theme-analysis.md')
        self.assertIn('`snapshot_status` 为 `unknown`', holdings)
        self.assertIn('快照时间缺失、无效', holdings)
        self.assertIn('unavailable', themes)
        self.assertIn('mixed', themes)
        self.assertNotIn('收入金额口径', themes)
        self.assertIn('输出不含收入金额或金额口径', themes)
        self.assertNotIn('可附原文链接、日期及收入金额口径', themes)

    def test_deployment_verification_is_recorded(self) -> None:
        text = read("README.md")
        for token in ("registry validate", "lock check", "profile resolve project/modeskills",
                      "0 错误", "0 差异", "通过"):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()
