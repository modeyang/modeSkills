"""Tests for Issue #144: provisional market forecast first report, breadth separation,
and wording gates.
"""
import copy
import datetime as dt
import importlib
import json
import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(SKILL / 'scripts'))

render = importlib.import_module('render')
metrics = importlib.import_module('metrics')
datasource = importlib.import_module('datasource')


def base_payload():
    return {
        'schema_version': 2,
        'target_date': '2026-11-11',
        'observed_at': '2026-11-11T09:25:00+08:00',
        'assembled_at': '2026-11-11T09:26:00+08:00',
        'run_started_at': '2026-11-11T09:26:02+08:00',
        'artifact_ready_at': '2026-11-11T09:26:03+08:00',
        'send_requested_at': None,
        'server_confirmed_at': None,
        'stage': 'final',
        'data_status': 'final',
        'degraded': False,
        'degraded_cause': None,
        'report_kind': 'first_report',
        'request': {
            'command': 'market.auction-snapshot',
            'stage': 'final',
            'codes': ['600519.SH', '000001.SZ', '300750.SZ', '601318.SH'],
            'source': 'hithink-finance',
        },
        'universe': [
            {'thscode': '600519.SH', 'ticker': '600519', 'name': '贵州茅台', 'source_roles': ['explicit']},
            {'thscode': '000001.SZ', 'ticker': '000001', 'name': '平安银行', 'source_roles': ['explicit']},
            {'thscode': '300750.SZ', 'ticker': '300750', 'name': '宁德时代', 'source_roles': ['explicit']},
            {'thscode': '601318.SH', 'ticker': '601318', 'name': '中国平安', 'source_roles': ['explicit']},
        ],
        'universe_source': {'kind': 'explicit'},
        'quotes': [
            {
                'thscode': '600519.SH', 'name': '贵州茅台', 'ticker': '600519',
                'auction_price': 1445.0, 'auction_pct': 1.5, 'auction_volume': 1000,
                'auction_amount': 1445000, 'auction_unmatched': 200, 'auction_volume_ratio': 1.2,
                'derived': {'pct_bucket': 'high_open', 'volume_ratio_bucket': '1-2',
                            'unmatched_share': 0.2, 'turnover_pct': 0.05, 'amount_to_float_cap_pct': 0.01},
            },
            {
                'thscode': '000001.SZ', 'name': '平安银行', 'ticker': '000001',
                'auction_price': 11.5, 'auction_pct': -0.8, 'auction_volume': 5000,
                'auction_amount': 57500, 'auction_unmatched': 100, 'auction_volume_ratio': 0.7,
                'derived': {'pct_bucket': 'low_open', 'volume_ratio_bucket': '0.5-1',
                            'unmatched_share': 0.02, 'turnover_pct': 0.03, 'amount_to_float_cap_pct': 0.005},
            },
            {
                'thscode': '300750.SZ', 'name': '宁德时代', 'ticker': '300750',
                'auction_price': 250.0, 'auction_pct': -1.2, 'auction_volume': 2000,
                'auction_amount': 500000, 'auction_unmatched': 50, 'auction_volume_ratio': 0.4,
                'derived': {'pct_bucket': 'low_open', 'volume_ratio_bucket': '<0.5',
                            'unmatched_share': 0.025, 'turnover_pct': 0.02, 'amount_to_float_cap_pct': 0.008},
            },
            {
                'thscode': '601318.SH', 'name': '中国平安', 'ticker': '601318',
                'auction_price': 55.0, 'auction_pct': -0.3, 'auction_volume': 3000,
                'auction_amount': 165000, 'auction_unmatched': 80, 'auction_volume_ratio': 0.6,
                'derived': {'pct_bucket': 'low_open', 'volume_ratio_bucket': '0.5-1',
                            'unmatched_share': 0.0267, 'turnover_pct': 0.02, 'amount_to_float_cap_pct': 0.006},
            },
        ],
        'sector_groups': [
            {'label': '白酒', 'count': 1, 'mean_pct': 1.5, 'limit_up_price_open': 0,
             'roles': ['explicit'], 'members': [{'thscode': '600519.SH', 'name': '贵州茅台', 'auction_pct': 1.5}]},
            {'label': '金融', 'count': 2, 'mean_pct': -0.55, 'limit_up_price_open': 0,
             'roles': ['explicit'], 'members': [{'thscode': '000001.SZ', 'name': '平安银行', 'auction_pct': -0.8},
                                                {'thscode': '601318.SH', 'name': '中国平安', 'auction_pct': -0.3}]},
            {'label': '新能源', 'count': 1, 'mean_pct': -1.2, 'limit_up_price_open': 0,
             'roles': ['explicit'], 'members': [{'thscode': '300750.SZ', 'name': '宁德时代', 'auction_pct': -1.2}]},
        ],
        'sentiment': metrics.sentiment([
            {'thscode': '600519.SH', 'auction_pct': 1.5, 'auction_volume_ratio': 1.2},
            {'thscode': '000001.SZ', 'auction_pct': -0.8, 'auction_volume_ratio': 0.7},
            {'thscode': '300750.SZ', 'auction_pct': -1.2, 'auction_volume_ratio': 0.4},
            {'thscode': '601318.SH', 'auction_pct': -0.3, 'auction_volume_ratio': 0.6},
        ]),
        'benchmark': None,
        'recheck_anchors': [
            {'kind': 'widest_gap_up', 'text': '贵州茅台(600519) 竞价 1.5%，量比 1.2；09:35 复核高开是否被回补'},
        ],
        'holdings_note': {},
        'gaps': [],
        'timing': {'elapsed_ms': 50, 'budget_ms': 1500, 'budget_status': 'ok'},
        'delivery': {
            'status': 'disabled',
            'reason': None,
            'detail': None,
            'idempotency_key': None,
            'artifact_digest': None,
            'contract_version': '2.0',
            'verified': False,
        },
    }


class ForecastContractTest(unittest.TestCase):
    def test_forecast_generation_when_breadth_missing_is_observation_only(self):
        """When market breadth is missing/insufficient, forecast.kind must be 'observation_only'

        and not provide directional conclusion.
        """
        payload = base_payload()
        forecast = metrics.derive_forecast(
            quotes=payload['quotes'],
            sentiment=payload['sentiment'],
            sector_groups=payload['sector_groups'],
            benchmark=payload['benchmark'],
            optional_evidence=None,
            anchors=payload['recheck_anchors'],
        )
        self.assertEqual(forecast['kind'], 'observation_only')
        self.assertIn('statement', forecast)
        self.assertIn('conditions', forecast)
        self.assertIn('support', forecast)
        self.assertIn('counter', forecast)
        self.assertIn('recheck_0935', forecast)
        self.assertTrue(isinstance(forecast['conditions'], list) and forecast['conditions'])
        self.assertTrue(isinstance(forecast['support'], list) and forecast['support'])
        self.assertTrue(isinstance(forecast['counter'], list) and forecast['counter'])
        self.assertTrue(isinstance(forecast['recheck_0935'], list) and forecast['recheck_0935'])

        # No directional judgement when observation_only
        for token in ('看多', '看空', '必涨', '必跌', '偏多', '偏空', '超预期', '建议买入'):
            self.assertNotIn(token, forecast['statement'])

    def test_forecast_generation_when_breadth_present_is_provisional_forecast(self):
        """When market breadth is present, forecast.kind is provisional_forecast with conditions,

        support, counter, and recheck point.
        """
        payload = base_payload()
        breadth_data = {
            'up': 3200,
            'down': 1100,
            'flat': 700,
            'total': 5000,
            'denominator': 5300,
            'coverage': '5000/5300',
            'observed_at': '2026-11-11T09:25:00+08:00',
        }
        forecast = metrics.derive_forecast(
            quotes=payload['quotes'],
            sentiment=payload['sentiment'],
            sector_groups=payload['sector_groups'],
            benchmark=payload['benchmark'],
            optional_evidence={'breadth': breadth_data},
            anchors=payload['recheck_anchors'],
        )
        self.assertEqual(forecast['kind'], 'provisional_forecast')
        self.assertTrue(len(forecast['statement']) > 0)
        self.assertTrue(len(forecast['conditions']) > 0)
        self.assertTrue(len(forecast['support']) > 0)
        self.assertTrue(len(forecast['counter']) > 0)
        self.assertTrue(len(forecast['recheck_0935']) > 0)

        # Counter evidence must be present even when market is strong
        self.assertTrue(any('下跌' in c or '低开' in c or '1100' in c for c in forecast['counter']),
                        f"Counter evidence missing: {forecast['counter']}")

    def test_forecast_renders_first_in_markdown_and_message(self):
        """Markdown and message body must render the same forecast content, and the first sentence

        under title must be this forecast.
        """
        payload = base_payload()
        render.ensure_forecast(payload)
        md = render.render_markdown(payload)
        msg = render.render_message(payload)

        # First line is title, next non-empty line starts with 暂定预判
        md_lines = [line.strip() for line in md.split('\n') if line.strip()]
        msg_lines = [line.strip() for line in msg.split('\n') if line.strip()]

        self.assertTrue(md_lines[0].startswith('# A 股集合竞价快照'))
        self.assertTrue(md_lines[1].startswith('暂定预判：'), f"MD line 1 should be forecast: {md_lines[1]}")

        self.assertTrue(msg_lines[0].startswith('A 股集合竞价速报'))
        self.assertTrue(msg_lines[1].startswith('暂定预判：'), f"Msg line 1 should be forecast: {msg_lines[1]}")

        # Extract forecast lines from MD and Message and verify consistency
        def extract_forecast_lines(text):
            lines = []
            capturing = False
            for line in text.split('\n'):
                line_s = line.strip()
                if line_s.startswith('暂定预判：'):
                    capturing = True
                if capturing:
                    if not line_s or line_s.startswith('- 目标交易日') or line_s.startswith('目标交易日') or line_s.startswith('##'):
                        break
                    lines.append(line_s)
            return lines

        md_fc = extract_forecast_lines(md)
        msg_fc = extract_forecast_lines(msg)
        self.assertEqual(md_fc, msg_fc, "Markdown and message forecast blocks must be identical")
        self.assertTrue(any(l.startswith('关键条件：') for l in md_fc))
        self.assertTrue(any(l.startswith('支持证据：') for l in md_fc))
        self.assertTrue(any(l.startswith('反向证据：') for l in md_fc))
        self.assertTrue(any(l.startswith('09:35 复核点：') for l in md_fc))

    def test_breadth_separation_sample_and_market_in_render(self):
        """Market breadth and sample breadth must be rendered separately with denominator,

        coverage, and timestamp; missing market breadth must be N/A without filling 0.
        """
        payload = base_payload()
        render.ensure_forecast(payload)
        md = render.render_markdown(payload)
        msg = render.render_message(payload)

        for text in (md, msg):
            self.assertIn('观察池样本宽度', text)
            self.assertIn('全市场宽度', text)
            # Market breadth is missing in base_payload
            self.assertIn('N/A', text)
            # Must not substitute sample breadth as market breadth
            self.assertNotIn('全市场宽度：4 只', text)

        # Now test when optional market breadth is present
        payload_with_breadth = base_payload()
        payload_with_breadth['optional_evidence'] = {
            'breadth': {
                'up': 2800,
                'down': 1600,
                'flat': 600,
                'total': 5000,
                'denominator': 5300,
                'coverage': '5000/5300',
                'observed_at': '2026-11-11T09:25:00+08:00',
            }
        }
        render.ensure_forecast(payload_with_breadth)
        md_b = render.render_markdown(payload_with_breadth)
        msg_b = render.render_message(payload_with_breadth)

        for text in (md_b, msg_b):
            self.assertIn('2800', text)
            self.assertIn('1600', text)
            self.assertIn('5000/5300', text)

    def test_wording_gate_rejects_forbidden_phrases_in_forecast(self):
        """Forbidden phrasing ('超预期', '资金净流入', '净流入', '建议买入', '目标价', '真实订单')

        in forecast must be rejected by gate_wording and validate_auction.
        """
        forbidden_samples = (
            '白酒板块超预期高开',
            '集合竞价主力资金净流入 5 亿元',
            '净流入明显，建议买入',
            '短线目标价看至 20 元',
            '真实订单推动高开',
            '买入指令明确',
            '卖出指令明确',
        )
        for phrase in forbidden_samples:
            payload = base_payload()
            payload['forecast'] = {
                'kind': 'observation_only',
                'statement': f'竞价情况：{phrase}',
                'conditions': ['09:35 观察承接'],
                'support': ['样本表现'],
                'counter': ['全市场宽度 N/A'],
                'recheck_0935': ['09:35 复核'],
            }
            # validate_auction should flag forbidden wording
            errors = render.validate_auction(payload)
            self.assertTrue(any('禁用措辞' in e or 'forbidden-wording' in e for e in errors),
                            f"Expected validation error for phrase '{phrase}', got: {errors}")

            # gate_wording should raise ContractError
            with self.assertRaises(render.ContractError) as caught:
                render.render_markdown(payload)
            self.assertEqual(caught.exception.code, 'forbidden-wording')

            with self.assertRaises(render.ContractError) as caught:
                render.render_message(payload)
            self.assertEqual(caught.exception.code, 'forbidden-wording')

    def test_observation_only_statement_cannot_have_directional_claims(self):
        """When forecast.kind == 'observation_only', statement cannot have directional claims."""
        payload = base_payload()
        payload['forecast'] = {
            'kind': 'observation_only',
            'statement': '全市场数据缺失，但暂定盘面偏多',
            'conditions': ['09:35 观察承接'],
            'support': ['样本表现'],
            'counter': ['全市场宽度 N/A'],
            'recheck_0935': ['09:35 复核'],
        }
        errors = render.validate_auction(payload)
        self.assertTrue(any('方向结论' in e or '偏多' in e for e in errors),
                        f"Expected error for directional claim in observation_only, got: {errors}")


if __name__ == '__main__':
    unittest.main()
