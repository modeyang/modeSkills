"""#150 离线验收：持仓逐只多维竞价事实、单位核验、缺字段与真实零值。"""
import importlib
import re
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / 'scripts'))
holdings = importlib.import_module('holdings')
render = importlib.import_module('render')

CONSISTENT = {'thscode': '603186.SH', 'name': '华正新材', 'auction_price': 116.8,
              'auction_pct': -5.0792, 'auction_volume': 2040, 'auction_amount': 23827200,
              'auction_unmatched': 157, 'auction_turnover_pct': 0.1301,
              'auction_volume_ratio': 1.3664, 'auction_yesterday_ratio_pct': 1.2256,
              'pre_close_price': 123.05, 'quantity': 999, 'cost': 1}
ENTRIES = [{'thscode': '603186.SH', 'ticker': '603186', 'name': '华正新材'}]
EVIDENCE = {'date': '2026-11-19', 'source_time': '2026-11-19T06:22:58+00:00',
            'fetched_at': '2026-11-19T14:23:00+08:00'}


def analyze(quotes, entries=None, assembled=None):
    preloaded = (entries if entries is not None else ENTRIES, EVIDENCE, 'portfolio-sync', [])
    return holdings.analyze('2026-11-20', quotes, assembled=assembled, preloaded=preloaded)


class HoldingFactsTest(unittest.TestCase):
    def test_units_are_verified_only_when_amount_matches_price_volume(self):
        note = analyze([CONSISTENT])
        item = note['items'][0]
        self.assertEqual(item['amount_unit'], 'yuan')
        self.assertEqual(item['volume_unit'], 'hand')

        broken = dict(CONSISTENT, auction_amount=1.0)
        item = analyze([broken])['items'][0]
        self.assertIsNone(item['amount_unit'])
        self.assertIn('N/A（金额单位未核实）', render._holding_line(item))

    def test_missing_field_is_null_and_real_zero_stays_zero(self):
        quote = dict(CONSISTENT, auction_turnover_pct=0, auction_volume_ratio=None)
        item = analyze([quote])['items'][0]
        self.assertEqual(item['auction_turnover_pct'], 0)
        self.assertIsNone(item['auction_volume_ratio'])
        self.assertEqual(item['missing_fields'], ['auction_volume_ratio'])

        missing_quote = analyze([{'thscode': '603186.SH', 'name': '华正新材'}])['items'][0]
        self.assertIsNone(missing_quote['auction_price'])
        self.assertIn('auction_price', missing_quote['missing_fields'])

    def test_yesterday_ratio_is_always_na_with_a_caliber_gap(self):
        item = analyze([CONSISTENT])['items'][0]
        self.assertIsNone(item['yesterday_ratio'])
        self.assertEqual(item['yesterday_caliber'], 'unverified')
        self.assertTrue(any('相对昨日指标口径未核实' in gap for gap in analyze([CONSISTENT])['gaps']))

    def test_unmatched_keeps_raw_value_without_direction_claims(self):
        item = analyze([CONSISTENT])['items'][0]
        self.assertEqual(item['auction_unmatched'], 157)
        self.assertEqual(item['unmatched_caliber'], 'raw-unverified')
        text = render._holding_line(item)
        for word in ('封单', '压单', '净流入', '主力'):
            self.assertNotIn(word, text)

    def test_watchlist_and_reader_mismatch_is_reported_not_merged(self):
        assembled = {'universe': [{'thscode': '000001.SZ', 'source_roles': ['holdings']},
                                 {'thscode': '603186.SH', 'source_roles': ['holdings']}],
                     'source': {'path': 'x', 'matched': True}}
        note = analyze([CONSISTENT], assembled=assembled)
        self.assertEqual(note['mismatch']['status'], 'unknown')
        self.assertEqual(note['mismatch']['only_in_watchlist'], ['000001.SZ'])
        self.assertEqual(note['mismatch']['only_in_reader'], [])
        self.assertEqual(note['coverage'], 'unknown')
        self.assertTrue(any('持仓不一致' in gap for gap in note['gaps']))

    def test_freshness_carries_source_and_publish_times(self):
        note = analyze([CONSISTENT])
        self.assertEqual(note['freshness']['source_time'], EVIDENCE['source_time'])
        self.assertEqual(note['freshness']['published_at'], EVIDENCE['fetched_at'])

    def test_private_fields_never_enter_the_note(self):
        text = repr(analyze([CONSISTENT]))
        for token in ('quantity', 'cost', "'pnl'", 'account'):
            self.assertIsNone(re.search(token, text))


if __name__ == '__main__':
    unittest.main()
