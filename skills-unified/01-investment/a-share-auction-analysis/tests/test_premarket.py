import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / 'fixtures'
RECORDED_DAY = '2026-11-11'

sys.path.insert(0, str(SKILL / 'scripts'))
datasource = importlib.import_module('datasource')
premarket = importlib.import_module('premarket')


class PremarketTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = self.root / 'cache'
        self.sources = {}
        for kind in ('review', 'briefing', 'watchlist'):
            (self.root / (kind + '.txt')).write_text(kind, encoding='utf-8')
            self.sources[kind] = {'ref': kind + '.txt', 'observed_at': '2026-11-10T20:00:00+08:00',
                                  'published_at': '2026-11-11T08:00:00+08:00',
                                  'target_date': '2026-11-11', 'topics': ['人工智能']}
        self.sources['watchlist']['codes'] = ['600519.SH']
        self.now = '2026-11-11T09:00:00+08:00'

    def prepare(self):
        return premarket.prepare('2026-11-11', self.sources, self.root, self.cache, self.now)

    def test_complete(self):
        result = self.prepare()
        self.assertTrue(any('watchlist 缺失' in gap for gap in result['gaps']))
        self.assertEqual(len(result['sources']['review']['sha256']), 64)
        self.assertEqual(result['sources']['review']['topics'], ['人工智能'])
        self.assertEqual(result['sources']['watchlist']['codes'], ['600519.SH'])
        self.assertEqual(premarket.load('2026-11-11', self.cache)['version'], result['version'])

    def test_missing(self):
        del self.sources['review']
        result = self.prepare()
        self.assertIn('缺失', result['gaps'][0])
        self.assertIn('briefing', result['sources'])
        self.assertIn('缺失', premarket.load('2026-11-12', self.cache)['gaps'][0])

    def test_expired(self):
        self.sources['review']['target_date'] = '2026-11-10'
        result = self.prepare()
        self.assertIn('过期', result['gaps'][0])
        self.assertNotIn('review', result['sources'])
        self.assertIn('watchlist', result['sources'])

    def test_prepare_prefetches_benchmark_and_ladder_from_source(self):
        """--prefetch stores the prior-day benchmark and ladder inside the handoff (#143)."""
        root = self.root
        for name in ('review.md', 'briefing.md', 'watchlist.md'):
            (root / name).write_text(name, encoding='utf-8')
        sources = {}
        for kind in ('review', 'briefing', 'watchlist'):
            sources[kind] = {'ref': kind + '.md',
                             'observed_at': '2026-11-10T20:00:00+08:00',
                             'published_at': '2026-11-11T08:00:00+08:00',
                             'target_date': RECORDED_DAY, 'topics': ['人工智能']}
        result = premarket.prepare(RECORDED_DAY, sources, root,
                                   cache_dir=self.cache, now='2026-11-11T09:00:00+08:00',
                                   source=datasource.FixtureSource(FIXTURES / 'metrics_day'))
        self.assertTrue(any('watchlist 缺失' in gap for gap in result['gaps']))
        benchmark = result['benchmark']
        self.assertEqual(benchmark['requested_date'], '2026-11-10')
        self.assertEqual(benchmark['date'], '2026-11-10')
        self.assertGreater(benchmark['item_count'], 0)
        ladder = result['ladder']
        self.assertEqual(ladder['date'], '2026-11-10')
        self.assertGreater(ladder['entry_count'], 0)
        reused = premarket.load(RECORDED_DAY, self.cache)
        self.assertEqual(reused['benchmark']['requested_date'], '2026-11-10')
        self.assertEqual(reused['ladder']['date'], '2026-11-10')

    def test_prepare_prefetch_failure_is_a_gap_not_a_crash(self):
        """An unavailable source during prepare is a recorded gap, prepare still succeeds."""
        root = self.root
        for name in ('review.md', 'briefing.md', 'watchlist.md'):
            (root / name).write_text(name, encoding='utf-8')
        sources = {}
        for kind in ('review', 'briefing', 'watchlist'):
            sources[kind] = {'ref': kind + '.md',
                             'observed_at': '2026-11-10T20:00:00+08:00',
                             'published_at': '2026-11-11T08:00:00+08:00',
                             'target_date': RECORDED_DAY, 'topics': ['人工智能']}

        class DeadSource:
            def trading_calendar(self):
                raise datasource.SourceError('hithink-finance market: 无法执行')

        result = premarket.prepare(RECORDED_DAY, sources, root,
                                   cache_dir=self.cache, now='2026-11-11T09:00:00+08:00',
                                   source=DeadSource())
        self.assertNotIn('benchmark', result)
        self.assertNotIn('ladder', result)
        self.assertTrue(any('盘前预取缺口' in gap for gap in result['gaps']))
        self.assertEqual(premarket.load(RECORDED_DAY, self.cache)['version'],
                         result['version'])

    def test_version_conflict(self):
        result = self.prepare()
        path = next(self.cache.glob('2026-11-11-*.json'))
        result['version'] = 'sha256:wrong'
        path.write_text(json.dumps(result), encoding='utf-8')
        self.assertIn('交接缺失', premarket.load('2026-11-11', self.cache)['gaps'][0])

    def test_new_process_reuses_without_sources(self):
        result = self.prepare()
        for kind in self.sources:
            (self.root / (kind + '.txt')).unlink()
        script = Path(str(premarket.__file__))
        proc = subprocess.run([sys.executable, str(script), 'read', '--date', '2026-11-11',
                               '--cache-dir', str(self.cache)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(proc.stdout)['version'], result['version'])

    def test_example_and_engine_gap(self):
        fixture = Path(__file__).parent / 'fixtures' / 'premarket.json'
        self.cache.mkdir()
        (self.cache / '2026-11-11.json').write_text(fixture.read_text(encoding='utf-8'))
        self.assertIn('交接缺失', premarket.load('2026-11-11', self.cache)['gaps'][0])
        out = self.root / 'out'
        env = {**os.environ, 'XDG_CACHE_HOME': str(self.root / 'empty')}
        engine = Path(str(premarket.__file__)).parent / 'auction_engine.py'
        proc = subprocess.run([sys.executable, str(engine), '--today', '--codes', '600519.SH',
                               '--fixture', str(fixture.parent / 'trading_day'), '--out-dir', str(out)],
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((out / 'auction.json').read_text())
        self.assertTrue(any('盘前交接缺失' in gap for gap in report['gaps']))

    def test_freeze_selects_latest_eligible_version_and_survives_source_changes(self):
        source = FIXTURES / 'watchlist' / '01_sources/research/daily/2026-11-10/watchlist.json'
        daily = self.root / '01_sources/research/daily/2026-11-10'
        daily.mkdir(parents=True)
        original = json.loads(source.read_text(encoding='utf-8'))
        (daily / 'watchlist-a.json').write_text(json.dumps(original), encoding='utf-8')
        first = self.prepare()
        revised = dict(original, published_at='2026-11-11T09:10:00+08:00')
        revised['core_candidates']['items'][0]['condition'] = '账户成本 12345678'
        (daily / 'watchlist-b.json').write_text(json.dumps(revised), encoding='utf-8')
        second = premarket.prepare('2026-11-11', self.sources, self.root, self.cache,
                                   '2026-11-11T09:20:00+08:00')
        late = premarket.prepare('2026-11-11', self.sources, self.root, self.cache,
                                 '2026-11-11T09:26:00+08:00')
        (daily / 'watchlist-b.json').unlink()
        loaded = premarket.load('2026-11-11', self.cache)
        self.assertEqual(loaded['version'], second['version'])
        self.assertNotEqual(loaded['version'], first['version'])
        self.assertNotEqual(loaded['version'], late['version'])
        self.assertEqual(loaded['watchlist']['source']['version_time'], '2026-11-11T09:10:00+08:00')
        roles = [row['source_roles'] for row in loaded['watchlist']['universe']]
        self.assertTrue(any('holdings' in row for row in roles))
        self.assertTrue(any('core_candidates' in row and 'bellwether' in row for row in roles))
        self.assertTrue(any('risk' in row for row in roles))
        self.assertNotIn('12345678', json.dumps(loaded, ensure_ascii=False))

    def test_privacy_and_no_configuration(self):
        self.sources['review']['topics'] = ['账户数量100']
        result = self.prepare()
        self.assertNotIn('review', result['sources'])
        self.assertIn('隐私', result['gaps'][0])
        proc = subprocess.run([sys.executable, str(Path(str(premarket.__file__))), 'prepare',
                               '--date', '2026-11-11', '--manifest', 'none'],
                              capture_output=True, text=True, env={'PATH': os.environ['PATH']})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('研究根目录', proc.stderr)
