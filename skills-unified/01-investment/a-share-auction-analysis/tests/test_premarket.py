import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import premarket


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
        self.assertEqual(result['gaps'], [])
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

    def test_version_conflict(self):
        result = self.prepare()
        path = self.cache / '2026-11-11.json'
        result['version'] = 'sha256:wrong'
        path.write_text(json.dumps(result), encoding='utf-8')
        self.assertIn('版本冲突', premarket.load('2026-11-11', self.cache)['gaps'][0])

    def test_new_process_reuses_without_sources(self):
        result = self.prepare()
        for kind in self.sources:
            (self.root / (kind + '.txt')).unlink()
        script = Path(premarket.__file__)
        proc = subprocess.run([sys.executable, str(script), 'read', '--date', '2026-11-11',
                               '--cache-dir', str(self.cache)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(proc.stdout)['version'], result['version'])

    def test_example_and_engine_gap(self):
        fixture = Path(__file__).parent / 'fixtures' / 'premarket.json'
        self.cache.mkdir()
        (self.cache / '2026-11-11.json').write_text(fixture.read_text(encoding='utf-8'))
        self.assertEqual(premarket.load('2026-11-11', self.cache)['gaps'], [])
        out = self.root / 'out'
        env = {**os.environ, 'XDG_CACHE_HOME': str(self.root / 'empty')}
        engine = Path(premarket.__file__).parent / 'auction_engine.py'
        proc = subprocess.run([sys.executable, str(engine), '--today', '--codes', '600519.SH',
                               '--fixture', str(fixture.parent / 'trading_day'), '--out-dir', str(out)],
                              capture_output=True, text=True, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads((out / 'auction.json').read_text())
        self.assertTrue(any('盘前交接缺失' in gap for gap in report['gaps']))

    def test_privacy_and_no_configuration(self):
        self.sources['review']['topics'] = ['账户数量100']
        result = self.prepare()
        self.assertNotIn('review', result['sources'])
        self.assertIn('隐私', result['gaps'][0])
        proc = subprocess.run([sys.executable, str(Path(premarket.__file__)), 'prepare',
                               '--date', '2026-11-11', '--manifest', 'none'],
                              capture_output=True, text=True, env={'PATH': os.environ['PATH']})
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('研究根目录', proc.stderr)
