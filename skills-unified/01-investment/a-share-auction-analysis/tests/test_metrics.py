"""Offline tests for T4: auction-only derived metrics, sector grouping, sentiment, anchors."""
import importlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
ENGINE = SKILL / 'scripts/auction_engine.py'
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
METRICS_DAY = FIXTURES / 'metrics_day'
WATCHLIST_METRICS = FIXTURES / 'watchlist_metrics'
WATCHLIST = FIXTURES / 'watchlist'
TARGET_DAY = '2026-11-11'
PRIOR_DAY = '2026-11-10'
DEFAULT_CODES = ['600519.SH', '000001.SZ', '300750.SZ', '601318.SH']

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
metrics = importlib.import_module('metrics')
render = importlib.import_module('render')
universe = importlib.import_module('universe')


def quote(**overrides):
    base = {'thscode': '600000.SH', 'ticker': '600000', 'name': '样本',
            'auction_pct': 1.0, 'auction_volume': 1000, 'auction_amount': 10000000.0,
            'auction_unmatched': 400, 'auction_turnover_pct': 0.5,
            'auction_volume_ratio': 1.5, 'float_market_cap': 10000000000.0}
    base.update(overrides)
    return base


def sanitized(directory, codes):
    """The exact quote dicts the engine hands to metrics for a fixture run."""
    snapshot = datasource.FixtureSource(directory).auction_final(codes)
    return snapshot['items']


def run_engine(*args, root=None):
    env = dict(os.environ)
    if root is not None:
        env['INVESTRAG_ROOT'] = str(root)
    result = subprocess.run([sys.executable, str(ENGINE), *args], text=True,
                            capture_output=True, env=env)
    return result


def artifact(directory, root=None, fixture=None, codes=None):
    out = Path(directory) / 'out'
    args = ['--today', '--fixture', str(fixture or METRICS_DAY), '--out-dir', str(out)]
    if codes:
        args += ['--codes', ','.join(codes)]
    result = run_engine(*args, root=root)
    if result.returncode != 0:
        return result, {}
    return result, json.loads((out / 'auction.json').read_text())


class DerivedMetricTest(unittest.TestCase):
    def test_derived_metrics_read_only_auction_fields(self):
        derived = metrics.derive(quote(auction_pct=10.02, auction_volume_ratio=3.2,
                                       auction_volume=1000, auction_unmatched=400,
                                       auction_amount=5000000.0, float_market_cap=5000000000.0))
        self.assertEqual(derived['pct_bucket'], 'limit_up_price_open')
        self.assertEqual(derived['volume_ratio_bucket'], '>=2')
        self.assertEqual(derived['unmatched_share'], 0.4)
        self.assertEqual(derived['turnover_pct'], 0.5)
        self.assertEqual(derived['amount_to_float_cap_pct'], 0.1)

    def test_pct_and_volume_ratio_buckets_cover_the_edges(self):
        cases = [(9.9, 'limit_up_price_open'), (10.5, 'limit_up_price_open'),
                 (9.89, 'high_open'), (0.01, 'high_open'), (0, 'flat_open'),
                 (-0.01, 'low_open'), (None, 'missing')]
        for value, expected in cases:
            with self.subTest(pct=value):
                self.assertEqual(metrics.pct_bucket(value), expected)
        ratios = [(2.0, '>=2'), (1.0, '1-2'), (0.5, '0.5-1'), (0.49, '<0.5'), (None, 'missing')]
        for value, expected in ratios:
            with self.subTest(ratio=value):
                self.assertEqual(metrics.volume_ratio_bucket(value), expected)

    def test_missing_numbers_degrade_to_none_instead_of_zero(self):
        derived = metrics.derive({'thscode': '600000.SH', 'auction_volume': 0,
                                  'auction_unmatched': 5, 'auction_amount': None,
                                  'float_market_cap': 0})
        self.assertIsNone(derived['unmatched_share'])
        self.assertIsNone(derived['amount_to_float_cap_pct'])
        self.assertEqual(derived['pct_bucket'], 'missing')
        self.assertEqual(derived['volume_ratio_bucket'], 'missing')

    def test_continuous_session_prices_cannot_change_the_derived_block(self):
        clean = quote()
        dirty = dict(clean, last_price=99.0, open_price=11.0, close_price=12.0)
        self.assertEqual(metrics.derive(dirty), metrics.derive(clean))


class SentimentTest(unittest.TestCase):
    def setUp(self):
        self.quotes = [
            quote(thscode='A.SH', auction_pct=10.0, auction_volume_ratio=2.5),
            quote(thscode='B.SH', auction_pct=10.04, auction_volume_ratio=1.8),
            quote(thscode='C.SZ', auction_pct=4.5, auction_volume_ratio=1.2),
            quote(thscode='D.SZ', auction_pct=0.0, auction_volume_ratio=0.76),
            quote(thscode='E.SZ', auction_pct=-3.2, auction_volume_ratio=0.4),
            quote(thscode='F.SH', auction_pct=None, auction_volume_ratio=None),
        ]
        self.quotes = [dict(row, name=row['thscode'])
                       for row in (dict(q, derived=metrics.derive(q)) for q in self.quotes)]
        self.sentiment = metrics.sentiment(self.quotes)

    def test_open_distribution_partitions_the_priced_sample(self):
        distribution = self.sentiment['open_distribution']
        self.assertEqual(self.sentiment['sample_size'], 6)
        self.assertEqual(self.sentiment['priced_sample_size'], 5)
        self.assertEqual(self.sentiment['missing_pct_count'], 1)
        self.assertEqual({bucket: row['count'] for bucket, row in distribution.items()},
                         {'limit_up_price_open': 2, 'high_open': 1,
                          'flat_open': 1, 'low_open': 1})
        self.assertEqual(distribution['high_open']['ratio'], 0.2)
        self.assertEqual(distribution['low_open']['ratio'], 0.2)
        self.assertEqual(sum(row['count'] for row in distribution.values()),
                         self.sentiment['priced_sample_size'])
        self.assertIsNone(metrics.sentiment([quote(auction_pct=None)])['open_distribution']
                          ['high_open']['ratio'])

    def test_limit_up_price_opens_are_listed_by_name(self):
        names = self.sentiment['open_distribution']['limit_up_price_open']['names']
        self.assertEqual(names, [{'thscode': 'B.SH', 'name': 'B.SH', 'auction_pct': 10.04},
                                 {'thscode': 'A.SH', 'name': 'A.SH', 'auction_pct': 10.0}])

    def test_sample_mean_and_median_come_from_the_priced_quotes(self):
        self.assertEqual(self.sentiment['mean_pct'], 4.268)
        self.assertEqual(self.sentiment['median_pct'], 4.5)

    def test_volume_ratio_buckets_are_counted_for_every_label(self):
        self.assertEqual(self.sentiment['volume_ratio_buckets'],
                         {'>=2': 1, '1-2': 2, '0.5-1': 1, '<0.5': 1, 'missing': 1})

    def test_thresholds_are_declared_uncalibrated_free_text(self):
        thresholds = self.sentiment['thresholds']
        self.assertEqual(thresholds['calibration'], 'none')
        self.assertEqual(thresholds['limit_up_price_open_pct'], 9.9)
        self.assertEqual(thresholds['volume_ratio_edges'], [0.5, 1.0, 2.0])
        self.assertIn('未校准', thresholds['note'])
        self.assertIn('人工核验', thresholds['note'])


class SectorGroupTest(unittest.TestCase):
    def setUp(self):
        self.quotes = [
            dict(quote(thscode='A.SH', name='甲', auction_pct=10.0),
                 derived=metrics.derive(quote(thscode='A.SH', auction_pct=10.0))),
            dict(quote(thscode='B.SH', name='乙', auction_pct=4.0),
                 derived=metrics.derive(quote(thscode='B.SH', auction_pct=4.0))),
            dict(quote(thscode='C.SZ', name='丙', auction_pct=-1.0),
                 derived=metrics.derive(quote(thscode='C.SZ', auction_pct=-1.0))),
            dict(quote(thscode='D.SZ', name='丁', auction_pct=2.0),
                 derived=metrics.derive(quote(thscode='D.SZ', auction_pct=2.0))),
        ]
        self.grouping = {'directions': {'A.SH': '内容线', 'B.SH': '内容线', 'C.SZ': '能源链'},
                         'roles': {'A.SH': ['sentiment_leader'], 'C.SZ': ['连板高度板']}}

    def test_groups_order_by_count_then_mean_pct(self):
        groups, gaps = metrics.sector_groups(self.quotes, self.grouping)
        self.assertEqual([(row['label'], row['count'], row['mean_pct']) for row in groups],
                         [('内容线', 2, 7.0), ('unclassified', 1, 2.0), ('能源链', 1, -1.0)])
        self.assertEqual(groups[0]['members'],
                         [{'thscode': 'A.SH', 'name': '甲', 'auction_pct': 10.0},
                          {'thscode': 'B.SH', 'name': '乙', 'auction_pct': 4.0}])
        self.assertEqual(groups[0]['limit_up_price_open'], 1)
        self.assertEqual(groups[0]['roles'], ['sentiment_leader'])
        self.assertEqual(len(gaps), 1)

    def test_unclassified_bucket_is_explicit_and_records_a_gap(self):
        groups, gaps = metrics.sector_groups(self.quotes, self.grouping)
        unclassified = next(row for row in groups if row['label'] == 'unclassified')
        self.assertEqual(unclassified['label'], 'unclassified')
        self.assertEqual([row['thscode'] for row in unclassified['members']], ['D.SZ'])
        self.assertEqual(len(gaps), 1)
        self.assertIn('1 只', gaps[0])
        self.assertIn('direction', gaps[0])

    def test_blank_or_unknown_direction_is_never_guessed(self):
        grouping = {'directions': {'A.SH': '   ', 'B.SH': '内容线'}, 'roles': {}}
        groups, _ = metrics.sector_groups(self.quotes, grouping)
        labels = {row['label']: row['count'] for row in groups}
        self.assertEqual(labels, {'unclassified': 3, '内容线': 1})
        self.assertEqual(metrics.sector_groups(self.quotes, {})[0][0]['label'], 'unclassified')

    def test_empty_groups_are_omitted_and_nothing_is_padded(self):
        groups, _ = metrics.sector_groups(self.quotes[:1], {'directions': {'A.SH': '内容线'}})
        self.assertEqual([row['label'] for row in groups], ['内容线'])
        self.assertEqual(groups[0]['count'], 1)
        self.assertEqual(metrics.sector_groups([], self.grouping), ([], []))

    def test_grouping_is_deterministic(self):
        self.assertEqual(metrics.sector_groups(self.quotes, self.grouping),
                         metrics.sector_groups(self.quotes, self.grouping))


class BenchmarkTest(unittest.TestCase):
    def raw(self):
        return json.loads((METRICS_DAY / 'auction-benchmark.json').read_text())['data']

    def test_baseline_is_context_only_and_sanitized(self):
        raw = self.raw()
        raw['item'][0]['last_price'] = 12.0
        raw['item'][0]['limit_up_times'] = 7
        context, gaps = metrics.benchmark_context(raw, PRIOR_DAY)
        self.assertEqual(gaps, [])
        self.assertEqual(context['role'], 'context_only')
        self.assertEqual(context['requested_date'], PRIOR_DAY)
        self.assertEqual(context['date'], PRIOR_DAY)
        self.assertEqual(context['item_count'], 6)
        self.assertEqual(len(context['items']), 6)
        self.assertEqual(sorted(context['items'][0]),
                         ['auction_pct', 'name', 'tags', 'thscode', 'ticker'])
        self.assertNotIn('limit_up_times', json.dumps(context, ensure_ascii=False))

    def test_tag_distribution_is_counted_deterministically(self):
        context, _ = metrics.benchmark_context(self.raw(), PRIOR_DAY)
        counts = {row['tag']: row['count'] for row in context['tags']}
        self.assertEqual(counts['制冷空调设备'], 2)
        self.assertEqual(sum(counts.values()), 12)
        self.assertEqual(context['tags'][0]['count'], 2)
        keys = [(-row['count'], row['tag']) for row in context['tags']]
        self.assertEqual(keys, sorted(keys))

    def test_date_mismatch_is_reported_as_a_gap(self):
        raw = dict(self.raw(), date='2026-11-09')
        context, gaps = metrics.benchmark_context(raw, PRIOR_DAY)
        self.assertEqual(context['date'], '2026-11-09')
        self.assertEqual(len(gaps), 1)
        self.assertIn('2026-11-09', gaps[0])

    def test_empty_response_yields_no_baseline_numbers(self):
        context, _ = metrics.benchmark_context({}, PRIOR_DAY)
        self.assertIsNone(context['date'])
        self.assertEqual(context['item_count'], 0)
        self.assertEqual(context['items'], [])
        self.assertEqual(context['tags'], [])


class RecheckAnchorTest(unittest.TestCase):
    def setUp(self):
        self.quotes = [
            dict(quote(thscode='A.SH', name='甲', auction_pct=10.0, auction_volume_ratio=2.0),
                 derived=metrics.derive(quote(thscode='A.SH', auction_pct=10.0))),
            dict(quote(thscode='B.SH', name='乙', auction_pct=10.04, auction_volume_ratio=1.0),
                 derived=metrics.derive(quote(thscode='B.SH', auction_pct=10.04))),
            dict(quote(thscode='C.SZ', name='丙', auction_pct=6.0, auction_volume_ratio=1.2),
                 derived=metrics.derive(quote(thscode='C.SZ', auction_pct=6.0))),
            dict(quote(thscode='D.SZ', name='丁', auction_pct=-4.0, auction_volume_ratio=0.4),
                 derived=metrics.derive(quote(thscode='D.SZ', auction_pct=-4.0))),
        ]

    def test_anchor_kinds_and_order_follow_the_data(self):
        anchors = metrics.recheck_anchors(self.quotes, {'D.SZ'})
        self.assertEqual([(row['kind'], row['thscode']) for row in anchors],
                         [('limit_up_price_open', 'B.SH'), ('limit_up_price_open', 'A.SH'),
                          ('widest_gap_up', 'C.SZ'), ('risk_gap_down', 'D.SZ')])
        for row in anchors:
            self.assertIn('09:35 复核', row['text'])
            self.assertIn(row['name'], row['text'])

    def test_anchors_are_bounded_and_deterministic(self):
        many = [dict(quote(thscode=f'{index:06d}.SZ', name=f'样本{index}',
                           auction_pct=10.0 + index / 100.0),
                     derived={}) for index in range(10)]
        anchors = metrics.recheck_anchors(many, set())
        self.assertLessEqual(len(anchors), 5)
        self.assertEqual(anchors, metrics.recheck_anchors(many, set()))
        self.assertNotIn('risk_gap_down', [row['kind'] for row in anchors])

    def test_risk_anchor_requires_a_risk_role_and_a_gap_down(self):
        self.assertEqual(metrics.recheck_anchors(self.quotes, set()), [
            row for row in metrics.recheck_anchors(self.quotes, set())
            if row['kind'] != 'risk_gap_down'])
        self.assertNotIn('risk_gap_down',
                         [row['kind'] for row in metrics.recheck_anchors(self.quotes, {'A.SH'})])


class PriorTradingDayTest(unittest.TestCase):
    def test_malformed_calendar_entries_are_skipped(self):
        calendar = {'20261109', '20261110', '20261111', 'BAD', '', '2026111', 20261110}
        self.assertEqual(
            engine.prior_trading_day(calendar, engine.dt.date(2026, 11, 11)),
            engine.dt.date(2026, 11, 10))

    def test_no_earlier_day_yields_no_prior(self):
        self.assertIsNone(engine.prior_trading_day({'20261111'}, engine.dt.date(2026, 11, 11)))


class LadderBaselineTest(unittest.TestCase):
    def raw(self):
        """The recorded special limit-up-ladder response, in datasource's sanitized shape."""
        envelope = json.loads((METRICS_DAY / 'limit-up-ladder.json').read_text())
        return datasource.sanitize_ladder(envelope)

    def test_prior_day_height_tiers_and_continuation_rate(self):
        baseline, gaps = metrics.ladder_baseline(self.raw(), PRIOR_DAY)
        self.assertEqual(gaps, [])
        self.assertEqual(baseline['role'], 'context_only')
        self.assertEqual(baseline['calibration'], 'none')
        self.assertEqual(baseline['date'], PRIOR_DAY)
        self.assertEqual(baseline['max_board_num'], 7)
        self.assertEqual(baseline['tier_counts'], {'seven_over': 1, 'six_board': 0,
                                                   'five_board': 0, 'four_board': 0,
                                                   'three_board': 4, 'two_board': 15})
        self.assertEqual(baseline['entry_count'], 20)
        self.assertEqual(baseline['continuation'], {'observed': 20, 'sealed': 7, 'rate': 0.35})
        self.assertIn('近似代理', baseline['note'])

    def test_the_current_day_null_seals_are_never_counted_as_zero(self):
        """The newest ladder day has seal_nextday=null; asking for it must yield a gap, not 0."""
        baseline, gaps = metrics.ladder_baseline(
            self.raw(), TARGET_DAY)
        self.assertIsNone(baseline['continuation']['rate'])
        self.assertEqual(baseline['continuation']['observed'], 0)
        self.assertEqual(len(gaps), 1)
        self.assertIn('seal_nextday', gaps[0])

    def test_missing_day_or_empty_ladder_is_a_gap_not_a_zero(self):
        baseline, gaps = metrics.ladder_baseline(self.raw(), '2026-01-05')
        self.assertIsNone(baseline)
        self.assertIn('连板梯队缺口', gaps[0])

        empty, gaps = metrics.ladder_baseline(
            {'items': [{'date': PRIOR_DAY, 'boards': {}}]}, PRIOR_DAY)
        self.assertIsNone(empty['max_board_num'])
        self.assertEqual(empty['entry_count'], 0)
        self.assertIn('梯队为空', gaps[0])

    def test_ladder_entries_follow_the_documented_shape(self):
        baseline, _ = metrics.ladder_baseline(self.raw(), PRIOR_DAY)
        for tier in metrics.LADDER_TIERS:
            self.assertIn(tier, baseline['tier_counts'])
        self.assertEqual(sum(baseline['tier_counts'].values()), baseline['entry_count'])

    def test_sanitizer_keeps_only_ladder_fields(self):
        envelope = json.loads((METRICS_DAY / 'limit-up-ladder.json').read_text())
        envelope['data']['item'][0]['boards']['two_board'][0]['last_price'] = 12.0
        day = datasource.sanitize_ladder(envelope)['items'][0]
        entry = day['boards']['two_board'][0]
        self.assertNotIn('last_price', entry)
        self.assertIn('board_num', entry)
        self.assertTrue(set(entry) <= set(datasource.LADDER_FIELDS))


class EarlierDayRuleTest(unittest.TestCase):
    def test_watchlist_direction_and_roles_are_exposed_as_a_grouping_input(self):
        assembled = universe.from_watchlist(TARGET_DAY, base=WATCHLIST_METRICS)
        grouping = assembled['grouping']
        self.assertEqual(grouping['directions']['601595.SH'], '影视院线·游戏·文化传媒')
        self.assertEqual(grouping['directions']['002931.SZ'], '机器人·通用设备')
        self.assertNotIn('002578.SZ', grouping['directions'], '不得凭空给无 direction 的代码分组')
        # purpose order decides role order: bellwether before risk
        self.assertEqual(grouping['roles']['002578.SZ'], ['连板高度板', '高位背离'])
        self.assertEqual(grouping['roles']['601595.SH'], ['sentiment_leader'])

    def test_universe_rows_carry_only_declared_freeze_fields(self):
        # 2.3 起 universe 行带上声明过的方向/条件/阈值，仍然不猜测未声明的字段。
        assembled = universe.from_watchlist(TARGET_DAY, base=WATCHLIST_METRICS)
        expected = ['condition_text', 'declared_role', 'direction', 'invalidation_text',
                    'name', 'source_roles', 'threshold', 'thscode', 'ticker']
        for row in assembled['universe']:
            self.assertEqual(sorted(row), expected)
            declared = assembled['grouping']['directions'].get(row['thscode'])
            self.assertEqual(row['direction'], declared)
            self.assertIsNone(row['threshold'], '未声明的阈值必须为 None，不解析自由文本')

    def test_conflicting_directions_keep_the_first_and_record_a_gap(self):
        with tempfile.TemporaryDirectory() as root:
            path = (Path(root) / universe.DAILY / '2026-11-10' / 'watchlist.json')
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({'target_trade_date': TARGET_DAY,
                                        'created_at': '2026-11-10T20:00:00+08:00',
                                        'published_at': '2026-11-10T20:00:00+08:00',
                                        'core_candidates': {'items': [
                                            {'code': '600519.SH', 'direction': '内容线'}]},
                                        'bellwether': {'items': [
                                            {'code': '600519.SH', 'direction': '机器人'}]}}),
                            encoding='utf-8')
            assembled = universe.from_watchlist(TARGET_DAY, base=root)
        self.assertEqual(assembled['grouping']['directions'], {'600519.SH': '内容线'})
        self.assertTrue(any('方向冲突' in gap for gap in assembled['gaps']))

    def test_dropped_codes_leave_no_grouping_entries(self):
        assembled = universe.from_watchlist(TARGET_DAY, base=FIXTURES / 'watchlist_cap')
        kept = {row['thscode'] for row in assembled['universe']}
        self.assertTrue(set(assembled['grouping']['directions']) <= kept)
        self.assertTrue(set(assembled['grouping']['roles']) <= kept)


class EngineMetricsTest(unittest.TestCase):
    def test_offline_run_exposes_groups_sentiment_benchmark_and_anchors(self):
        with tempfile.TemporaryDirectory() as directory:
            result, payload = artifact(directory, root=WATCHLIST_METRICS)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertIsNotNone(payload)

            groups = payload['sector_groups']
            self.assertEqual([(row['label'], row['count'], row['mean_pct']) for row in groups],
                             [('影视院线·游戏·文化传媒', 3, 8.18),
                              ('机器人·通用设备', 1, 10.01),
                              ('保险', 1, 0.0),
                              ('unclassified', 1, -3.2)])
            self.assertEqual([row['limit_up_price_open'] for row in groups], [2, 1, 0, 0])
            self.assertIn('1 只无 watchlist direction，归入 unclassified（不按名称或行情猜测板块/题材）',
                          payload['gaps'])
            self.assertIn('601188.SH 未返回竞价数据', payload['gaps'])

            sentiment = payload['sentiment']
            self.assertEqual(sentiment['sample_size'], 6)
            self.assertEqual(sentiment['priced_sample_size'], 6)
            self.assertEqual(sentiment['open_distribution']['limit_up_price_open']['count'], 3)
            self.assertEqual(sentiment['open_distribution']['limit_up_price_open']['ratio'], 0.5)
            self.assertEqual(sentiment['open_distribution']['high_open']['ratio'], 0.1667)
            self.assertEqual(sentiment['open_distribution']['flat_open']['ratio'], 0.1667)
            self.assertEqual(sentiment['open_distribution']['low_open']['ratio'], 0.1667)
            self.assertEqual([row['thscode'] for row in
                              sentiment['open_distribution']['limit_up_price_open']['names']],
                             ['600715.SH', '002931.SZ', '601595.SH'])
            self.assertEqual(sentiment['mean_pct'], 5.225)
            self.assertEqual(sentiment['median_pct'], 7.25)
            self.assertEqual(sentiment['volume_ratio_buckets'],
                             {'>=2': 2, '1-2': 2, '0.5-1': 1, '<0.5': 1, 'missing': 0})

            benchmark = payload['benchmark']
            self.assertEqual(benchmark['role'], 'context_only')
            self.assertEqual(benchmark['requested_date'], PRIOR_DAY)
            self.assertEqual(benchmark['date'], PRIOR_DAY)
            self.assertEqual(benchmark['item_count'], 6)
            self.assertIn('仅作对照', benchmark['note'])
            self.assertNotIn('竞价基准缺口', ' '.join(payload['gaps']))

            ladder = benchmark['ladder']
            self.assertEqual(ladder['role'], 'context_only')
            self.assertEqual(ladder['calibration'], 'none')
            self.assertEqual(ladder['date'], PRIOR_DAY)
            self.assertEqual(ladder['max_board_num'], 7)
            self.assertEqual(ladder['tier_counts']['two_board'], 15)
            self.assertEqual(ladder['continuation']['rate'], 0.35)
            # The baseline is rendered in the 前一日基准 section and in the Feishu body.
            markdown = render.render_markdown(payload)
            message = render.render_message(payload)
            self.assertIn('连板高度：7 板', markdown)
            self.assertIn('连板高度 7 板', message)
            for text in (markdown, message):
                self.assertIn('0.35', text)
                self.assertNotIn('未取得前一日梯队', text)

            self.assertEqual([(row['kind'], row['thscode']) for row in payload['recheck_anchors']],
                             [('limit_up_price_open', '600715.SH'),
                              ('limit_up_price_open', '002931.SZ'),
                              ('limit_up_price_open', '601595.SH'),
                              ('widest_gap_up', '002343.SZ'),
                              ('risk_gap_down', '002578.SZ')])
            self.assertEqual([sorted(row) for row in payload['quotes'][:1]],
                             [['auction_amount', 'auction_pct', 'auction_price',
                               'auction_turnover_pct', 'auction_unmatched', 'auction_volume',
                               'auction_volume_ratio', 'auction_yesterday_ratio_pct', 'derived',
                               'float_market_cap', 'name', 'pre_close_price', 'thscode', 'ticker']])

    def test_every_number_in_the_artifact_is_recomputable_from_its_quotes(self):
        with tempfile.TemporaryDirectory() as directory:
            result, payload = artifact(directory, root=WATCHLIST_METRICS)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            quotes = payload['quotes']
            priced = [row['auction_pct'] for row in quotes if row['auction_pct'] is not None]
            sentiment = payload['sentiment']
            self.assertEqual(sentiment['sample_size'], len(quotes))
            self.assertEqual(sentiment['mean_pct'], round(statistics.fmean(priced), 4))
            self.assertEqual(sentiment['median_pct'], round(statistics.median(priced), 4))
            self.assertEqual(sentiment['open_distribution']['limit_up_price_open']['count'],
                             sum(1 for value in priced if value >= 9.9))
            for group in payload['sector_groups']:
                values = [row['auction_pct'] for row in group['members']
                          if row['auction_pct'] is not None]
                self.assertEqual(group['mean_pct'], round(statistics.fmean(values), 4))
                self.assertEqual(group['limit_up_price_open'],
                                 sum(1 for value in values if value >= 9.9))
                self.assertEqual(group['count'], len(group['members']))
            self.assertEqual(payload['benchmark']['item_count'], len(payload['benchmark']['items']))

    def test_benchmark_failure_is_a_gap_not_an_invented_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / 'fixture'
            fixture.mkdir()
            for name in ('auction-snapshot.json', 'calendar.json'):
                (fixture / name).write_text((METRICS_DAY / name).read_text())
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(fixture),
                                '--out-dir', str(out), root=WATCHLIST_METRICS)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text())
            self.assertIsNone(payload['benchmark'])
            gaps = [gap for gap in payload['gaps'] if gap.startswith('竞价基准缺口')]
            self.assertEqual(len(gaps), 1)
            self.assertIn('auction-benchmark.json', gaps[0])
            self.assertNotIn('2026-11-10', json.dumps(payload['benchmark'] or {}))

    def test_empty_benchmark_response_is_a_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / 'fixture'
            fixture.mkdir()
            for name in ('auction-snapshot.json', 'calendar.json'):
                (fixture / name).write_text((METRICS_DAY / name).read_text())
            (fixture / 'auction-benchmark.json').write_text(json.dumps(
                {'ok': True, 'command': 'market.auction-benchmark',
                 'data': {'date': PRIOR_DAY, 'item': []}}))
            out = Path(directory) / 'out'
            result = run_engine('--today', '--fixture', str(fixture),
                                '--out-dir', str(out), root=WATCHLIST_METRICS)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            payload = json.loads((out / 'auction.json').read_text())
            self.assertEqual(payload['benchmark']['item_count'], 0)
            gaps = [gap for gap in payload['gaps'] if gap.startswith('竞价基准缺口')]
            self.assertEqual(len(gaps), 1)
            self.assertIn('0 条', gaps[0])

    def test_benchmark_is_requested_for_the_prior_trading_day(self):
        calls = []

        class RecordingSource(datasource.FixtureSource):
            def auction_benchmark(self, date=None):
                calls.append(date)
                return super().auction_benchmark(date)

        with tempfile.TemporaryDirectory() as directory:
            source = RecordingSource(METRICS_DAY)
            args = engine.argparse.Namespace(
                today=True, codes=['601595.SH'], codes_file=None,
                out_dir=str(Path(directory) / 'out'), fixture=str(METRICS_DAY),
                json=False, deliver=False)
            self.assertEqual(engine.run(args, source), 0)
        self.assertEqual(calls, [PRIOR_DAY])

    def test_explicit_codes_do_not_invent_sector_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            result, payload = artifact(directory, codes=DEFAULT_CODES,
                                       fixture=FIXTURES / 'trading_day')
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual([(row['label'], row['count']) for row in payload['sector_groups']],
                             [('unclassified', 4)])
            self.assertIn('4 只无 watchlist direction，归入 unclassified（不按名称或行情猜测板块/题材）',
                          payload['gaps'])
            self.assertEqual([(row['kind'], row['thscode']) for row in payload['recheck_anchors']],
                             [('widest_gap_up', '600519.SH')])
            self.assertEqual(payload['sentiment']['open_distribution']['flat_open']['count'], 1)
            self.assertEqual(payload['benchmark']['date'], PRIOR_DAY)

    def test_sector_groups_from_the_plain_watchlist_fixture(self):
        with tempfile.TemporaryDirectory() as directory:
            result, payload = artifact(directory, root=WATCHLIST,
                                       fixture=FIXTURES / 'trading_day')
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual([(row['label'], row['count']) for row in payload['sector_groups']],
                             [('白酒·食品饮料', 1), ('银行', 1)])
            self.assertFalse([gap for gap in payload['gaps'] if 'unclassified' in gap])


if __name__ == '__main__':
    unittest.main()
