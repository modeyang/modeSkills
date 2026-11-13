import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILL = Path(__file__).resolve().parents[1]
SCRIPT = SKILL / 'scripts' / 'snapshot_store.py'
REPO = Path(__file__).resolve().parents[4]
ENV = 'A_SHARE_INTRADAY_SNAPSHOT_DIR'


def observation(**overrides: Any) -> dict[str, Any]:
    data = {
        'as_of': '2026-11-13T10:30:00+08:00',
        'trading_day': '2026-11-13',
        'phase': 'continuous_morning',
        'source': 'HSJY',
        'caliber': 'intraday_snapshot_v1',
        'sample_scope': {'universe_id': 'v1', 'coverage': 'complete', 'members': ['600000', '000001']},
        'quote_time': '2026-11-13T10:29:00+08:00',
        'market': {'indices': [{'name': '沪指', 'change_pct': 0.5}],
                   'breadth': {'up': 3000, 'down': 1800, 'median_pct': 0.4},
                   'limit_up': 30, 'limit_down': 5, 'turnover': 8000},
        'themes': [{'name': '机器人', 'change_pct': 1.2, 'coverage': 'partial',
                    'participation': {'assessment': 'broad_participation', 'up': 6, 'down': 2}}],
        'holdings': [{'code': '600000', 'quantity': 1000, 'cost': 9.9}],
        'account': {'account_id': 'ACCOUNT_SECRET_SENTINEL', 'quantity': 'QUANTITY_SECRET_SENTINEL',
                    'cost_basis': 'COST_SECRET_SENTINEL', 'cash': 123456, 'asset': 999999},
    }
    data.update(overrides)
    return data


def execute(data: dict[str, Any], directory: str | Path | None, *,
            env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env.pop(ENV, None)
    if directory is not None:
        env[ENV] = str(directory)
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, str(SCRIPT)], input=json.dumps(data),
                          text=True, capture_output=True, env=env, check=False)


def run(data: dict[str, Any], directory: str | Path | None, *,
        env_extra: dict[str, str] | None = None) -> dict[str, Any]:
    proc = execute(data, directory, env_extra=env_extra)
    if proc.returncode != 0:
        raise AssertionError(f'exit={proc.returncode} stderr={proc.stderr}')
    return json.loads(proc.stdout)


class SnapshotStoreTest(unittest.TestCase):
    def test_first_call_has_missing_baseline_and_stores_only_public_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = observation()
            result = run(data, tmp)
            self.assertIs(result['available'], False)
            self.assertIn('missing baseline', result['gaps'])
            self.assertIsNone(result['baseline'])
            self.assertEqual(result['changes'], [])
            self.assertEqual(result['counterexamples'], [])
            self.assertEqual(result['next_check']['after'], data['as_of'])
            self.assertNotIn('market', result)
            self.assertNotIn('themes', result)

            path = Path(tmp) / '2026-11-13.json'
            self.assertTrue(path.is_file())
            self.assertEqual(Path(result['store']['path']), path.resolve())
            payload = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(len(payload['observations']), 1)
            stored = payload['observations'][0]
            for key in ('as_of', 'trading_day', 'quote_time', 'source', 'caliber',
                        'sample_scope', 'phase', 'market', 'themes'):
                self.assertIn(key, stored)
            text = json.dumps(payload, ensure_ascii=False)
            for forbidden in ('holdings', 'account', 'ACCOUNT_SECRET_SENTINEL', 'QUANTITY_SECRET_SENTINEL',
                              'COST_SECRET_SENTINEL', 'quantity', 'cost', 'cash', 'asset', '123456', '999999'):
                self.assertNotIn(forbidden, text)

    def test_same_day_followup_reads_previous_valid_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = run(observation(), tmp)
            later = observation(as_of='2026-11-13T10:45:00+08:00',
                                quote_time='2026-11-13T10:44:00+08:00')
            later['market'] = dict(later['market'], indices=[{'name': '沪指', 'change_pct': 0.9}],
                                   breadth={'up': 3200, 'down': 1600, 'median_pct': 0.7})
            later['themes'] = [{'name': '机器人', 'change_pct': -0.3, 'coverage': 'partial',
                                'participation': {'assessment': 'mixed', 'up': 2, 'down': 6}}]
            result = run(later, tmp)
            self.assertIs(result['available'], True)
            self.assertEqual(result['gaps'], [])
            self.assertEqual(result['baseline']['as_of'], observation()['as_of'])
            self.assertNotIn('market', result)
            self.assertNotIn('themes', result)
            deltas = {c['field']: c for c in result['changes']}
            self.assertAlmostEqual(deltas['market.indices.沪指.change_pct']['delta'], 0.4)
            self.assertAlmostEqual(deltas['market.breadth.up']['delta'], 200)
            self.assertIn('themes.机器人.change_pct', {c['field'] for c in result['counterexamples']})
            self.assertTrue(result['invalidation'])
            self.assertEqual(result['next_check']['require']['source'], later['source'])

            third = observation(as_of='2026-11-13T11:00:00+08:00',
                                quote_time='2026-11-13T10:59:00+08:00',
                                market=later['market'], themes=later['themes'])
            result = run(third, tmp)
            self.assertIs(result['available'], True)
            self.assertEqual(result['baseline']['as_of'], later['as_of'])
            self.assertEqual(first['available'], False)

    def test_cross_day_isolation_and_stale_quote_are_not_current(self):
        with tempfile.TemporaryDirectory() as tmp:
            yesterday = observation(as_of='2026-11-12T10:30:00+08:00',
                                    trading_day='2026-11-12',
                                    quote_time='2026-11-12T10:29:00+08:00')
            run(yesterday, tmp)
            result = run(observation(), tmp)
            self.assertIs(result['available'], False)
            self.assertIn('missing baseline', result['gaps'])
            self.assertIsNone(result['baseline'])
            self.assertEqual(result['changes'], [])
            self.assertIn('2026-11-12', result['cross_day']['ignored_days'])
            self.assertTrue((Path(tmp) / '2026-11-13.json').is_file())

            stale = observation(quote_time='2026-11-12T15:00:00+08:00')
            proc = execute(stale, tmp)
            self.assertEqual(proc.returncode, 1)
            self.assertIn('quote_time', proc.stderr)
            self.assertNotIn('ACCOUNT_SECRET_SENTINEL', proc.stderr)

    def test_incomparable_baselines_report_specific_gaps_without_changes(self):
        def later(**overrides):
            values = {'as_of': '2026-11-13T10:45:00+08:00',
                      'quote_time': '2026-11-13T10:44:00+08:00'}
            values.update(overrides)
            return observation(**values)

        cases = [
            ('source_changed', later(source='OTHER')),
            ('caliber_changed', later(caliber='close_v1')),
            ('sample_scope_changed', later(sample_scope={'universe_id': 'v2', 'coverage': 'complete', 'members': ['600000', '000001']})),
            ('phase_changed', observation(as_of='2026-11-13T13:30:00+08:00',
                                          quote_time='2026-11-13T13:29:00+08:00',
                                          phase='continuous_afternoon')),
            ('quote_time_not_advanced', later(quote_time='2026-11-13T10:29:00+08:00')),
            ('time_not_ordered', observation(as_of='2026-11-13T10:20:00+08:00',
                                             quote_time='2026-11-13T10:19:00+08:00')),
        ]
        for expected, data in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                run(observation(), tmp)
                result = run(data, tmp)
                self.assertIs(result['available'], False)
                self.assertEqual(result['changes'], [])
                self.assertEqual(result['counterexamples'], [])
                self.assertTrue(any(expected in gap for gap in result['gaps']), result['gaps'])

    def test_invalid_baseline_is_preserved_and_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / '2026-11-13.json'
            original = json.dumps({'version': 1, 'trading_day': '2026-11-13',
                                   'observations': [{'as_of': 'bad', 'source': 'X'}]}).encode()
            path.write_bytes(original)
            proc = execute(observation(), tmp)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertNotIn('bad', proc.stderr)

    def test_corrupt_or_invalid_store_is_never_overwritten(self):
        for contents in (b'{broken', b'{"version":2}', b'{"version":1,"trading_day":"2026-11-13","observations":[{}]}'):
            with self.subTest(contents=contents), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / '2026-11-13.json'
                path.write_bytes(contents)
                proc = execute(observation(), tmp)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(path.read_bytes(), contents)

    def test_known_scalar_type_mismatch_refuses_write_and_preserves_existing_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            run(observation(), tmp)
            path = Path(tmp) / '2026-11-13.json'
            original = path.read_bytes()
            proc = execute(observation(market={'turnover': 'SENTINEL_cost_basis'}), tmp)
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertIn('Invalid observation', proc.stderr)
            self.assertNotIn('SENTINEL_cost_basis', proc.stderr)

    def test_invalid_optional_scalars_refuse_write_and_preserve_existing_bytes(self):
        cases = []
        for value in (float('nan'), float('inf'), 10 ** 1000):
            cases.append(observation(market={'turnover': value}))
        for data in cases:
            with self.subTest(market=data['market']), tempfile.TemporaryDirectory() as tmp:
                run(observation(), tmp)
                path = Path(tmp) / '2026-11-13.json'
                original = path.read_bytes()
                proc = execute(data, tmp)
                self.assertEqual(proc.returncode, 1)
                self.assertEqual(path.read_bytes(), original)
                self.assertIn('Invalid observation', proc.stderr)
                self.assertNotIn('Traceback', proc.stderr)

    def test_utc_dates_and_constituent_fingerprint_are_beijing_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            utc = observation(as_of='2026-11-13T02:30:00Z',
                              quote_time='2026-11-13T02:29:00Z',
                              trading_day='2026-11-13')
            run(utc, tmp)
            later = observation(as_of='2026-11-13T10:45:00+08:00',
                                quote_time='2026-11-13T10:44:00+08:00',
                                sample_scope={'universe_id': 'v1', 'coverage': 'complete',
                                              'members': [' 000001 ', '600000']})
            result = run(later, tmp)
            self.assertTrue(result['available'])
            self.assertEqual(result['baseline']['as_of'], utc['as_of'])
            changed_members = observation(as_of='2026-11-13T11:00:00+08:00',
                                          quote_time='2026-11-13T10:59:00+08:00',
                                          sample_scope={'universe_id': 'v1', 'coverage': 'complete',
                                                        'members': ['600000', '000003']})
            result = run(changed_members, tmp)
            self.assertFalse(result['available'])
            self.assertTrue(any('sample_scope_changed' in gap for gap in result['gaps']))

    def test_default_dir_is_user_runtime_and_env_cannot_target_repo(self):
        with tempfile.TemporaryDirectory() as home:
            result = run(observation(), None, env_extra={'HOME': home})
            stored = Path(result['store']['path'])
            self.assertTrue(stored.is_file())
            self.assertTrue(str(stored).startswith(os.path.realpath(home)))
            self.assertIn('.a-share-intraday-analysis', str(stored))
            self.assertNotIn(REPO, stored.parents)

        proc = execute(observation(), REPO / 'tmp-snapshots')
        self.assertEqual(proc.returncode, 1)
        self.assertIn('outside the repository', proc.stderr)


if __name__ == '__main__':
    unittest.main()
