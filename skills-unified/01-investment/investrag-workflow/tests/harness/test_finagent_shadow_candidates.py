"""Offline integration of the complete queue, source files and shadow gate."""

import json
import os
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime
from importlib import import_module
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

WORKFLOW = Path(__file__).resolve().parents[2]
FINAGENT = WORKFLOW.parent / 'finagent-monitor/scripts'
sys.path.insert(0, str(WORKFLOW / 'scripts/harness/adapters'))
pusher = import_module('feishu_signal_pusher')
market = import_module('market_data')
gate = import_module('push_gate')

SHADOW = runpy.run_path(str(FINAGENT / 'finagent-shadow-candidates.py'))
NOW = datetime(2026, 12, 3, 14, 0)


class FinAgentShadowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.args = SimpleNamespace(library=WORKFLOW, kb_root=self.root / 'kb', queue_db=self.root / 'queue.db',
                                    workflow_db=self.root / 'workflow.db', log=self.root / 'gate_decisions.jsonl',
                                    since=date(2026, 12, 1), until=date.max)
        with sqlite3.connect(self.args.queue_db) as db:
            db.execute('CREATE TABLE finagent_research_queue (raw_event_id, workflow_run_id, status, updated_at)')
        with sqlite3.connect(self.args.workflow_db) as db:
            db.executescript('''CREATE TABLE runs (run_id, source_uri, status);
                CREATE TABLE run_steps (id INTEGER PRIMARY KEY, run_id, step_name, attempt, status, output_ref);''')

    def add_source(self, raw_id, *, published='2026-12-02T10:00:00+08:00', url=None,
                   extracted=None, status='complete', has_artifacts=True):
        root = self.args.kb_root
        run_id = f'run_{raw_id}'
        run = self.root / 'exports' / run_id
        run.mkdir(parents=True)
        source = f'https://x.com/example/status/{url or raw_id}'
        index = root / '01_sources/source_index/finagent' / f'{run_id}.md'
        doc = root / '01_sources/extracted/finagent' / index.name
        step = run / 'finagent_step_extract.json'
        fields = {'publish_time': published, 'origin_url': source, 'source_id': run_id,
                  'extracted_path': str(doc.relative_to(root)), 'workflow_status': 'source_processing_complete'}
        if has_artifacts:
            for path, meta in ((index, fields), (doc, extracted if extracted is not None else {
                    'rating': 'B+', 'derived_tickers': {'T1': [{'name': '测试', 'code': 600519}]}})):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('---\n' + yaml.safe_dump(meta) + '---\n', encoding='utf-8')
            step.write_text(json.dumps({'artifacts': [str(index), str(doc)]}))
        (run / 'finagent_signal.json').write_text('{"decision":"NO"}')
        (run / 'finagent_step_signal_push.json').write_text('{"status":"skipped","artifacts":[]}')
        with sqlite3.connect(self.args.queue_db) as db:
            db.execute('INSERT INTO finagent_research_queue VALUES (?,?,?,?)',
                       (raw_id, run_id, status, '2026-12-03 01:00:00'))
        with sqlite3.connect(self.args.workflow_db) as db:
            db.execute('INSERT INTO runs VALUES (?,?,?)', (run_id, str(run / 'source.json'), 'succeeded'))
            db.execute('INSERT INTO run_steps (run_id,step_name,attempt,status,output_ref) VALUES (?,?,?,?,?)',
                       (run_id, 'extract', 1, 'success', str(step)))

    def test_observes_only_complete_rows_and_preserves_all_original_bytes(self):
        for raw_id in range(1, 6):
            self.add_source(raw_id)
        self.add_source(6, url=1)  # Any second version of the same source and source day.
        self.add_source(7, status='pending')
        self.add_source(8, url=1, published='2026-12-01T20:00:00Z', extracted={'grade': 'A+', 'companies': ['600519.SH']})

        def files():
            return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*')
                    if p.is_file() and p != self.args.log}

        before = files()
        closed = [['2026-12-01', 100, 100, 100, 100, 10], ['2026-12-02', 102, 102, 102, 102, 10]]
        with (patch.object(market.MarketDataProvider, 'get_kline', return_value=closed) as kline,
              patch.object(gate, 'evaluate_push_gates', wraps=gate.evaluate_push_gates) as evaluate,
              patch.object(gate, 'update_frontmatter') as update,
              patch.object(gate, 'persist_status') as persist,
              patch.object(pusher, 'send_signal') as send,
              patch.object(pusher, 'feishu_push_markdown') as feishu,
              patch.object(pusher, 'push_via_available_channel') as webhook):
            first = SHADOW['run'](self.args, NOW)
            initial = self.args.log.read_bytes()
            rerun = SHADOW['run'](self.args, NOW)
            self.assertEqual(self.args.log.read_bytes(), initial)
            self.assertEqual((first['written'], first['duplicates'], rerun['written'], rerun['duplicates']), (5, 2, 0, 7))
            self.assertEqual(evaluate.call_count, 5)
            self.assertTrue(all(call.args[1]['global']['dry_run'] for call in evaluate.call_args_list))
            self.assertEqual(kline.call_count, 5)
            for side_effect in (update, persist, send, feishu, webhook):
                side_effect.assert_not_called()
        self.assertEqual(files(), before)
        self.assertFalse((self.args.kb_root / '03_memory/signals').exists())
        result = SHADOW['report'](self.args.log)
        self.assertEqual(result['determinate_states'], {'unreacted': 5, 'gray': 0, 'reacting': 0})
        self.assertEqual(result['feishu_calls'], 0)
        self.assertEqual(len(result['samples']), 5)
        self.assertEqual(result['samples'][0]['targets_metrics'][0]['v20'], 1.0)

    def test_reason_categories_and_intraday_gray(self):
        self.add_source(1, extracted={'signal_tier': 'B', 'rating': 'A+', 'companies': ['600519.SH']})
        self.add_source(2, published='unknown', extracted={'grade': 'A+', 'companies': ['仅名称']})
        self.add_source(3, extracted={'grade': 'A+', 'signal_targets': ['600519.SH', '300433.SZ']})
        self.add_source(4, published='2026-12-03T11:00:00+08:00')
        self.add_source(5, extracted={'rating': 'A+', 'companies': ['000001.SZ']})
        self.add_source(6, extracted={'rating': 'A+', 'companies': ['000002.SZ']})
        self.add_source(7, extracted={'rating': 'A+', 'companies': ['000003.SZ']})
        self.add_source(8, has_artifacts=False)
        self.add_source(9, extracted={'rating': 'A+', 'companies': ['000004.SZ']})
        self.add_source(10, extracted={'rating': 'A+', 'companies': ['000005.SZ']})
        previous = ['2026-12-01', 100, 100, 100, 100, 10]

        def klines(code, suffix, day, now):
            self.assertEqual(day, '2026-12-02')  # Intraday never reads a partial bar or quote.
            if code == '000001' and suffix == 'SZ':
                return None
            price = 106 if code == '000005' else 108
            return [previous, ['2026-12-02', price, price, price, price,
                               {'000001': 10, '000002': 0, '000003': 9, '000004': 22, '000005': 10}[code]]]

        with (patch.object(market.MarketDataProvider, 'get_kline', side_effect=klines),
              patch.object(market.MarketDataProvider, '_tencent_quote') as quote,
              patch.object(pusher, 'send_signal') as send):
            SHADOW['run'](self.args, NOW)
            quote.assert_not_called()
            send.assert_not_called()
        result = SHADOW['report'](self.args.log)
        self.assertEqual((result['candidates'], result['determinate'], result['rejected']), (10, 3, 3))
        self.assertEqual(result['three_states'], {'unreacted': 0, 'gray': 5, 'reacting': 2})
        self.assertEqual(result['determinate_states'], {'unreacted': 0, 'gray': 1, 'reacting': 2})
        self.assertEqual(result['reason_categories'], dict.fromkeys((
            'rating_below_threshold', 'target_parse_failed', 'missing_source_time', 'cross_board',
            'market_not_closed', 'missing_kline', 'halted', 'source_artifacts_unavailable'), 1))
        with self.args.log.open() as stream:
            entries = {item['raw_event_id']: item for item in SHADOW['shadow_entries'](stream)}
        self.assertEqual(entries[4]['market_state'], 'gray')
        self.assertIsNone(entries[4]['targets_metrics'][0]['vol_ratio'])
        self.assertEqual(entries[6]['targets_metrics'][0]['rule'], 'halted')

    def test_fast_tail_opt_in_preserves_formal_exit(self):
        fast = self.root / 'finagent-invest-analyze-fast.sh'
        fast.write_bytes((FINAGENT / fast.name).read_bytes())
        formal = self.root / 'finagent-invest-analyze.sh'
        formal.write_text('#!/bin/bash\necho formal\nexit 7\n')
        formal.chmod(0o700)
        (self.root / 'finagent-shadow-candidates.py').write_text('import sys\nprint(sys.argv[1])\n')
        env = {**os.environ, 'FINAGENT_PYTHON_BIN': sys.executable, 'FINAGENT_SHADOW_LOG': ''}
        without = subprocess.run(['bash', str(fast)], env=env, capture_output=True, text=True)
        with_shadow = subprocess.run(['bash', str(fast)], env={**env, 'FINAGENT_SHADOW_LOG': str(self.args.log)},
                                     capture_output=True, text=True)
        self.assertEqual((without.returncode, without.stdout, without.stderr), (7, 'formal\n', ''))
        self.assertEqual((with_shadow.returncode, with_shadow.stdout, with_shadow.stderr), (7, 'formal\n', 'collect\n'))
