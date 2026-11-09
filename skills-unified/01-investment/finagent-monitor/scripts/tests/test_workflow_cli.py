from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]
LIBRARY = Path.home() / '.hermes/skills/investment/investrag-workflow'


@unittest.skipUnless((LIBRARY / 'scripts/harness/orchestrator.py').is_file(), 'installed INVESTRAG harness required for CLI integration')
class ResearchWorkflowCLI(unittest.TestCase):
    def test_full_source_intake_is_idempotent_and_does_not_promote_single_source(self):
        body = '甲公司产业研究：订单支持产能扩张。公司营收同比增长百分之二十。新增订单覆盖新增产能，因此单位成本可能下降。需求继续增长是关键假设，若客户砍单则论点失效。'
        assessment = {'policy_version': 4, 'purpose': 'research', 'gate': 'accepted', 'body_sha256': hashlib.sha256(body.encode()).hexdigest(),
                      'summary': '作者认为甲公司扩产可能降低成本，前提是需求持续增长。', 'entities': ['甲公司'],
                      'claims': [{'claim': '订单支持扩产', 'quote': '新增订单覆盖新增产能，因此单位成本可能下降'}],
                      'criteria': {'question': '甲公司产业研究：订单支持产能扩张', 'evidence': '公司营收同比增长百分之二十',
                                   'reasoning': '新增订单覆盖新增产能，因此单位成本可能下降',
                                   'conditions': '需求继续增长是关键假设，若客户砍单则论点失效。'}, 'report_date': None}
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            kb = folder / 'kb'
            kb.mkdir()
            (kb / 'AGENTS.md').write_text('Fixture: source → knowledge → memory; one source is not promoted.\n')
            (kb / 'SCHEMA.md').write_text('Fixture schema\n')
            cards = kb / '02_knowledge/companies'
            cards.mkdir(parents=True)
            company = cards / '000001_甲公司.md'
            company.write_text('---\ntitle: 甲公司\ntype: company\nname: 甲公司\ncode: "000001"\nsummary: 工业生产\nchain_position: 上游\n---\n\n原有主档正文\n')
            original = company.read_bytes()
            source = folder / 'source.json'
            source.write_text(json.dumps({'signal': {'raw_event_id': 1, 'signal_id': 1, 'full_text': body,
                'canonical_text': body, 'source_url': 'https://x.com/author/status/123', 'complete_source': True,
                'post_created_at': '2026-10-25T08:00:00+00:00', 'author_username': 'author'},
                'analysis': {'assessment': assessment}}, ensure_ascii=False))
            prefix = [sys.executable, str(SCRIPT / 'finagent-workflow-runner.py'), '--library', str(LIBRARY),
                      '--db-path', str(folder / 'runtime/harness.db'), '--kb-root', str(kb)]
            for _ in range(2):
                process = subprocess.run(prefix + ['run', '--source-uri', str(source)], capture_output=True, text=True, timeout=30)
                self.assertEqual(process.returncode, 0, process.stderr)
                result = json.loads(process.stdout)
                self.assertEqual(result['status'], 'succeeded', result)
                status = subprocess.run(prefix + ['status', '--run-id', result['run_id']], capture_output=True, text=True, timeout=10)
                steps = {s['step_name']: s for s in json.loads(status.stdout)['steps']}
                for name in ('ingest', 'verify', 'extract', 'knowledge', 'signal', 'memory', 'log'):
                    self.assertEqual(steps[name]['status'], 'success', name)
                    record = json.loads(Path(steps[name]['output_ref']).read_text())
                    self.assertEqual(record['mode'], 'direct_business')
                    for path in record['artifacts']:
                        self.assertTrue(Path(path).is_file())
                verified = json.loads((Path(steps['verify']['output_ref']).parent / 'finagent_verify.json').read_text())
                self.assertEqual(verified['derived_tickers']['T1'][0]['code'], '000001')
                self.assertEqual(verified['claim_verification'], 'unverified')
                decision = json.loads((Path(steps['signal']['output_ref']).parent / 'finagent_signal.json').read_text())
                self.assertEqual(decision['decision'], 'NO')
                # An interrupted caller can resume a completed run without changing content.
                retry = subprocess.run(prefix + ['retry', '--run-id', result['run_id']], capture_output=True, text=True, timeout=10)
                self.assertEqual(json.loads(retry.stdout)['status'], 'succeeded')
                missing = next((kb / '01_sources/extracted/finagent').glob('*.md'))
                missing.unlink()
                retry = subprocess.run(prefix + ['retry', '--run-id', result['run_id']], capture_output=True, text=True, timeout=10)
                self.assertEqual(json.loads(retry.stdout)['status'], 'succeeded', retry.stderr)
                self.assertTrue(missing.is_file())
                knowledge = Path(steps['knowledge']['output_ref']).parent / 'finagent_knowledge.json'
                knowledge.write_text(json.dumps({'status': 'success'}))
                retry = subprocess.run(prefix + ['retry', '--run-id', result['run_id']], capture_output=True, text=True, timeout=10)
                self.assertEqual(json.loads(retry.stdout)['status'], 'succeeded', retry.stderr)
                self.assertTrue(json.loads(knowledge.read_text()).get('decisions'))
            self.assertEqual(company.read_bytes(), original)
            self.assertEqual(len(list((kb / '01_sources/raw/finagent').glob('*.md'))), 1)
            self.assertEqual(len(list((kb / '01_sources/extracted/finagent').glob('*.md'))), 1)
            self.assertEqual(len(list((kb / '01_sources/research/companies/甲公司_000001').glob('*.md'))), 1)
            self.assertEqual((kb / 'log.md').read_text().count('<!-- finagent:'), 1)
            self.assertFalse((kb / '03_memory').exists())
            self.assertEqual(list((kb / '02_knowledge').rglob('*.md')), [company])

    def test_runner_rejects_missing_root_contract_before_writing(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            result = subprocess.run([sys.executable, str(SCRIPT / 'finagent-workflow-runner.py'), '--library', str(LIBRARY),
                '--db-path', str(root / 'harness.db'), '--kb-root', str(root), 'status', '--run-id', 'missing'],
                text=True, capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'harness.db').exists())


if __name__ == '__main__':
    unittest.main()
