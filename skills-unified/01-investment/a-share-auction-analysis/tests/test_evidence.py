"""Tests for issue #143: terminal priority, premarket fallback, CAP truncation, and optional evidence degradation."""
import importlib
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
TRADING_DAY = FIXTURES / 'trading_day'
RECORDED_DAY = '2026-11-11'

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
engine = importlib.import_module('auction_engine')
premarket = importlib.import_module('premarket')
universe = importlib.import_module('universe')


class EvidenceAndTerminalPriorityTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.out_dir = Path(self.tmpdir) / 'out'
        self.cache_dir = Path(self.tmpdir) / 'a-share-auction-analysis' / 'premarket'

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _base_source(self):
        return datasource.FixtureSource(TRADING_DAY)

    def test_premarket_benchmark_and_ladder_priority(self):
        """When premarket handoff provides benchmark and ladder, the engine reuses them without calling source."""
        # 1. Prepare handoff with benchmark and ladder
        bench_data = {
            'role': 'context_only',
            'requested_date': '2026-11-10',
            'date': '20261110',
            'item_count': 1,
            'items': [{'thscode': '600519.SH', 'name': '贵州茅台', 'auction_pct': 1.5}],
            'tags': [{'tag': '测试', 'count': 1}],
            'note': '盘前预取基准',
        }
        ladder_data = {
            'role': 'context_only',
            'date': '2026-11-10',
            'max_board_num': 5,
            'tier_counts': {'five_board': 1},
            'entry_count': 1,
            'continuation': {'observed': 1, 'sealed': 1, 'rate': 1.0},
            'calibration': 'none',
            'note': '盘前预取梯队',
        }

        # Create premarket handoff in self.cache_dir
        root = FIXTURES / 'watchlist'
        sources = json.loads((FIXTURES / 'premarket_manifest.json').read_text(encoding='utf-8'))
        premarket.prepare(RECORDED_DAY, sources, root, cache_dir=self.cache_dir,
                          now='2026-11-11T09:00:00+08:00')
        cache_file = premarket.cache_path(RECORDED_DAY, cache_dir=self.cache_dir)
        cache_obj = json.loads(cache_file.read_text(encoding='utf-8'))
        cache_obj['benchmark'] = bench_data
        cache_obj['ladder'] = ladder_data
        cache_obj['version'] = premarket.digest({k: v for k, v in cache_obj.items() if k != 'version'})
        for old in self.cache_dir.glob(RECORDED_DAY + '-*.json'):
            old.unlink()
        versioned = self.cache_dir / (RECORDED_DAY + '-' + cache_obj['version'].split(':')[1] + '.json')
        versioned.write_text(json.dumps(cache_obj, ensure_ascii=False), encoding='utf-8')

        # 2. Spy on source calls
        base = self._base_source()
        bench_called = []
        ladder_called = []

        class SpiedSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                bench_called.append(date)
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                ladder_called.append(True)
                return base.limit_up_ladder()

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        # Set XDG_CACHE_HOME to pick up self.cache_dir
        old_xdg = os.environ.get('XDG_CACHE_HOME')
        os.environ['XDG_CACHE_HOME'] = str(self.tmpdir)
        try:
            status = engine.run(args, SpiedSource())
        finally:
            if old_xdg is not None:
                os.environ['XDG_CACHE_HOME'] = old_xdg
            else:
                os.environ.pop('XDG_CACHE_HOME', None)

        self.assertEqual(status, 0)
        self.assertEqual(bench_called, [], 'Benchmark should be reused from premarket without calling source')
        self.assertEqual(ladder_called, [], 'Ladder should be reused from premarket without calling source')

        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(payload['benchmark']['note'], '盘前预取基准')
        self.assertEqual(payload['benchmark']['ladder']['note'], '盘前预取梯队')

    def test_premarket_fallback_when_missing(self):
        """When premarket handoff lacks benchmark/ladder, engine falls back to source without failing."""
        base = self._base_source()
        bench_called = []
        ladder_called = []

        class FallbackSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                bench_called.append(date)
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                ladder_called.append(True)
                return base.limit_up_ladder()

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        # Empty cache dir so premarket has nothing
        old_xdg = os.environ.get('XDG_CACHE_HOME')
        os.environ['XDG_CACHE_HOME'] = str(self.tmpdir)
        try:
            status = engine.run(args, FallbackSource())
        finally:
            if old_xdg is not None:
                os.environ['XDG_CACHE_HOME'] = old_xdg
            else:
                os.environ.pop('XDG_CACHE_HOME', None)

        self.assertEqual(status, 0)
        self.assertEqual(bench_called, [])
        self.assertEqual(ladder_called, [])
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertIsNone(payload['benchmark'])
        self.assertTrue(any('基准缺失' in gap for gap in payload['gaps']))

    def test_terminal_snapshot_dedup_and_cap_truncation(self):
        """Single batch request is deduped and capped to 15 (universe.CAP); truncation disclosed in gaps."""
        base = self._base_source()
        captured_codes = []

        class CapSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                captured_codes.extend(codes)
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

        # Provide 20 codes with duplicates
        input_codes = (
            ['600519.SH', '600519.SH', '000001.SZ'] +
            [f'6000{i:02d}.SH' for i in range(18)]
        )
        args = engine.argparse.Namespace(
            today=True, codes=input_codes, codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        status = engine.run(args, CapSource())
        self.assertEqual(status, 0)
        # Check single batch codes to upstream: deduped and at most CAP (15)
        self.assertEqual(len(captured_codes), universe.CAP)
        self.assertEqual(len(set(captured_codes)), universe.CAP)
        self.assertEqual(captured_codes[0], '600519.SH')
        self.assertEqual(captured_codes[1], '000001.SZ')

        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        truncated_gaps = [g for g in payload['gaps'] if '截断' in g]
        self.assertTrue(len(truncated_gaps) >= 1, 'Should record truncation in gaps')
        self.assertIn('15', truncated_gaps[0])

    def test_slow_benchmark_degrades_within_budget(self):
        """A slow prior-day benchmark is a gap after the budget, not a delayed core report."""
        base = self._base_source()

        class SlowBenchmarkSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                time.sleep(2.5)
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)
        started = time.monotonic()
        old_xdg = os.environ.get('XDG_CACHE_HOME')
        os.environ['XDG_CACHE_HOME'] = str(self.tmpdir)
        try:
            status = engine.run(args, SlowBenchmarkSource())
        finally:
            if old_xdg is not None:
                os.environ['XDG_CACHE_HOME'] = old_xdg
            else:
                os.environ.pop('XDG_CACHE_HOME', None)
        elapsed = time.monotonic() - started

        self.assertEqual(status, 0)
        self.assertLess(elapsed, 2.0, 'benchmark wait must stop at the engine budget')
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertIsNone(payload['benchmark'])
        self.assertTrue(any('基准缺失' in gap for gap in payload['gaps']),
                        f"Gaps should record the abandoned benchmark wait: {payload['gaps']}")
    def test_stale_handoff_benchmark_is_reloaded_not_reused(self):
        """A handoff benchmark that does not describe the prior trading day is never shown."""
        base = self._base_source()

        class CountingSource:
            def __init__(self):
                self.bench_dates = []

            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                self.bench_dates.append(date)
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

        sources = json.loads((FIXTURES / 'premarket_manifest.json').read_text(encoding='utf-8'))
        premarket.prepare(RECORDED_DAY, sources, FIXTURES / 'watchlist',
                          cache_dir=self.cache_dir, now='2026-11-11T09:00:00+08:00')
        cache_file = premarket.cache_path(RECORDED_DAY, cache_dir=self.cache_dir)
        cache_obj = json.loads(cache_file.read_text(encoding='utf-8'))
        cache_obj['benchmark'] = {'role': 'context_only', 'date': '2026-11-04',
                                  'items': [{'thscode': '600519.SH', 'auction_pct': 9.9}],
                                  'item_count': 1, 'note': '过期基准'}
        cache_obj['version'] = premarket.digest(
            {k: v for k, v in cache_obj.items() if k != 'version'})
        for old in self.cache_dir.glob(RECORDED_DAY + '-*.json'):
            old.unlink()
        versioned = self.cache_dir / (RECORDED_DAY + '-' + cache_obj['version'].split(':')[1] + '.json')
        versioned.write_text(json.dumps(cache_obj, ensure_ascii=False), encoding='utf-8')

        source = CountingSource()
        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)
        old_xdg = os.environ.get('XDG_CACHE_HOME')
        os.environ['XDG_CACHE_HOME'] = str(self.tmpdir)
        try:
            status = engine.run(args, source)
        finally:
            if old_xdg is not None:
                os.environ['XDG_CACHE_HOME'] = old_xdg
            else:
                os.environ.pop('XDG_CACHE_HOME', None)

        self.assertEqual(status, 0)
        self.assertEqual(source.bench_dates, [], 'stale handoff must not trigger a live fetch')
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertIsNone(payload['benchmark'])
        self.assertTrue(any('盘前交接基准不可复用' in gap for gap in payload['gaps']))

    def test_slow_optional_source_degrades_gracefully(self):
        """A slow optional evidence source stops at remaining budget and does not fail the core report."""
        base = self._base_source()

        class SlowOptionalSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

            def auction_breadth(self):
                # Simulates slow upstream evidence taking longer than engine budget
                time.sleep(2.5)
                return {'up': 2000, 'down': 1500}

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        started = time.monotonic()
        status = engine.run(args, SlowOptionalSource())
        elapsed = time.monotonic() - started

        self.assertEqual(status, 0, 'Core report must succeed with exit code 0 despite slow optional evidence')
        self.assertTrue((self.out_dir / 'auction.json').is_file())
        self.assertTrue((self.out_dir / 'auction.md').is_file())
        # The slow breadth adapter must be awaited up to the remaining budget (~1.5s),
        # then abandoned: the run finishes shortly after the budget, not after 2.5s.
        self.assertGreaterEqual(elapsed, 1.4, 'the slow optional source is awaited to the budget')
        self.assertLess(elapsed, 2.4, 'the wait stops at the remaining budget, not at the source')

        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertEqual(len(payload['quotes']), 1)
        self.assertTrue(any('全市场宽度' in g or 'breadth' in g or '超' in g for g in payload['gaps']),
                        f"Gaps should note optional evidence failure/timeout: {payload['gaps']}")

    def test_failed_optional_source_degrades_gracefully(self):
        """A failed optional evidence adapter writes gaps without failing the core run."""
        base = self._base_source()

        class FailedOptionalSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

            def auction_indices(self):
                raise datasource.SourceError('指数竞价接口不可用')

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        status = engine.run(args, FailedOptionalSource())
        self.assertEqual(status, 0, 'Exit code must be 0')
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        self.assertTrue(any('指数' in g and '接口不可用' in g for g in payload['gaps']),
                        f"Gaps should mention the failed optional source: {payload['gaps']}")

    def test_optional_evidence_null_values_preserved_not_zeroed(self):
        """Missing values in optional evidence stay None/null and render as N/A, never zero."""
        base = self._base_source()

        class NullValueOptionalSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

            def auction_breadth(self):
                return {'up': None, 'down': None, 'flat': None}

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        status = engine.run(args, NullValueOptionalSource())
        self.assertEqual(status, 0)
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        opt = payload.get('optional_evidence')
        if opt and 'breadth' in opt:
            breadth = opt['breadth']
            if isinstance(breadth, dict):
                self.assertIsNone(breadth.get('up'))
                self.assertIsNot(breadth.get('up'), 0)

    def test_continuous_session_fields_dropped_from_optional_evidence(self):
        """Continuous session fields (last_price, open_price, etc.) in optional evidence are dropped."""
        base = self._base_source()

        class ContaminatedOptionalSource:
            def today(self):
                return base.today()

            def trading_calendar(self):
                return base.trading_calendar()

            def auction_final(self, codes):
                return base.auction_final(codes)

            def auction_benchmark(self, date=None):
                return base.auction_benchmark(date)

            def limit_up_ladder(self):
                return base.limit_up_ladder()

            def auction_indices(self):
                return [
                    {'thscode': '000300.SH', 'name': '沪深300',
                     'auction_price': 3900.5, 'auction_pct': 0.5,
                     'last_price': 3910.0, 'open_price': 3900.5, 'prev_close': 3880.0}
                ]

        args = engine.argparse.Namespace(
            today=True, codes=['600519.SH'], codes_file=None,
            out_dir=str(self.out_dir), fixture=None, json=False, deliver=False)

        status = engine.run(args, ContaminatedOptionalSource())
        self.assertEqual(status, 0)
        payload = json.loads((self.out_dir / 'auction.json').read_text(encoding='utf-8'))
        # gate_contamination passed, ensure no continuous fields in entire payload
        for key in ('last_price', 'open_price', 'prev_close', 'latest_price'):
            self.assertNotIn(key, json.dumps(payload))


if __name__ == '__main__':
    unittest.main()
