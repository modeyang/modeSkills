"""Tests for to-ontology anti-drift boundary guards and turn-1 contract.

Validates that SKILL.md enforces tool isolation, scope gating, and formal
turn-1 deliverables, and provides a rerunnable validator for agent responses.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate_ontology_turn1_output(text: str) -> tuple[bool, list[str]]:
    """Validate whether an agent response adheres to the to-ontology turn-1 protocol.

    Returns (is_valid, error_list).
    """
    errors: list[str] = []

    # 1. Check for market noise leakage (prices, percentage changes, PE, limit ups)
    forbidden_market_patterns = [
        r'\b\d+\.\d+%',  # percentage change, e.g. +5.83%
        r'涨跌幅|主力资金|领涨股|涨停|换手率|PE-TTM|市盈率|量比|成交额',
        r'get_quote|get_sector_rankings|screen_stocks|get_financials|finQuery',
    ]
    for pattern in forbidden_market_patterns:
        matches = re.findall(pattern, text)
        if matches:
            errors.append(f"Forbidden market data/tool pattern found: {set(matches)}")

    # 2. Check for required Turn-1 sections
    if not re.search(r'研究问题|核心问题|Question|Step\s*1', text, re.IGNORECASE):
        errors.append("Missing Step 1: Research questions.")

    if not re.search(r'[a-z0-9_]+\.[a-z0-9_]+\.[a-z0-9_]+', text):
        errors.append("Missing Step 3-5: Formal node IDs conforming to root.segment.node.")

    if not re.search(r'direct|adjacent', text, re.IGNORECASE):
        errors.append("Missing Step 8: Exposure classification (direct/adjacent).")

    if not re.search(r'ontology\.cli\s+(init|validate|build|coverage)', text):
        errors.append("Missing Step 9-10: CLI verification/build instructions.")

    return len(errors) == 0, errors


class TestSkillAntiDriftSpec(unittest.TestCase):
    """Verify that SKILL.md encodes the anti-drift boundaries."""

    @classmethod
    def setUpClass(cls):
        cls.skill_text = (ROOT / 'SKILL.md').read_text(encoding='utf-8')

    def test_tool_isolation_guard(self):
        self.assertIn('执行门禁', self.skill_text)
        self.assertIn('工具隔离', self.skill_text)
        self.assertIn('get_quote', self.skill_text)
        self.assertIn('screen_stocks', self.skill_text)
        self.assertIn('finQuery', self.skill_text)
        self.assertIn('股票工具可用', self.skill_text)

    def test_scope_gate_guard(self):
        self.assertIn('粒度准入', self.skill_text)
        self.assertIn('顺周期消费', self.skill_text)
        self.assertIn('新质生产力', self.skill_text)
        self.assertIn('单一可竞争细分子赛道', self.skill_text)

    def test_turn1_contract_guard(self):
        self.assertIn('首轮输出契约', self.skill_text)
        self.assertIn('root.segment.node', self.skill_text)
        self.assertIn('definition', self.skill_text)
        self.assertIn('bottleneck', self.skill_text)
        self.assertIn('metrics', self.skill_text)
        self.assertIn('ontology.cli', self.skill_text)

    def test_redlines_enforce_anti_drift(self):
        self.assertIn('收到泛化主题时直接输出宏观复盘或概念综述，视为技能执行失败', self.skill_text)
        self.assertIn('调用任何实时股票行情工具或将行情涨跌混入图谱，视为红线违规', self.skill_text)


class TestAntiDriftResponseValidator(unittest.TestCase):
    """Verify the response validator correctly detects compliant vs drifting outputs."""

    def test_rejects_market_review_drift(self):
        bad_response = """
        ## 顺周期消费盘面复盘
        今日大盘白酒板块上涨 5.83%，贵州茅台 (600519) 涨幅 +2.80%，主力资金净流入 56 亿元。
        中证主要消费指数 PE-TTM 处于 37% 历史分位，短期存在估值修复机会。
        """
        valid, errors = validate_ontology_turn1_output(bad_response)
        self.assertFalse(valid)
        self.assertTrue(any('Forbidden market data' in e for e in errors))
        self.assertTrue(any('Missing Step 1' in e for e in errors))
        self.assertTrue(any('Missing Step 3-5' in e for e in errors))

    def test_accepts_compliant_turn1_ontology_skeleton(self):
        good_response = """
        # 产业链本体：白酒发酵与酿造

        ## 核心研究问题 (Step 1)
        1. 优质老熟基酒的物理产能上限受哪些储藏条件约束？
        2. 高端白酒与次高端白酒在陶坛老熟周期上的正交差异是什么？
        3. 哪些上市公司具备对应环节的 direct 营收暴露？

        ## 形式化节点定义 (Step 3-5)
        - ID: `liquor.aging.base_wine`
          - Segment: aging
          - Definition: 经陶坛储藏5年以上的固态法大曲纯粮基酒
          - Bottleneck: 陶坛老熟空间与时间沉淀约束
          - Metrics: 优质基酒储备量 (万吨)

        ## 业务级 Exposure (Step 8)
        | 公司 | Ticker | 业务线 | Role | Verification Status | Evidence Ref |
        | 贵州茅台 | 600519 | 茅台酒基酒储藏 | direct | verified | 01_sources/extracted/600519/2025.md |

        ## CLI 验证与构建指令 (Step 9-10)
        ```bash
        uv run --with pyyaml python -m ontology.cli init liquor-aging --name liquor --title "白酒产业链本体"
        uv run --with pyyaml python -m ontology.cli validate liquor-aging
        ```
        """
        valid, errors = validate_ontology_turn1_output(good_response)
        self.assertTrue(valid, f"Validation failed with errors: {errors}")
        self.assertEqual(len(errors), 0)


if __name__ == '__main__':
    unittest.main()
