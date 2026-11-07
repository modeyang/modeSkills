import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

COLLECTOR = Path(__file__).resolve().parents[2] / 'portfolio-sync/scripts/portfolio_collector.py'


class ConsumerContractTest(unittest.TestCase):
    def test_empty_trade_result_does_not_claim_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(COLLECTOR), '--db', str(Path(directory) / 'ledger.sqlite'),
                 'trades', '--account', 'synthetic', '--start', '2026-01-05', '--end', '2026-01-05'],
                check=True, text=True, capture_output=True,
            )
            payload = json.loads(result.stdout)
            self.assertEqual(payload['trades'], [])
            self.assertEqual(payload['coverage'], 'unproven')
            self.assertEqual(payload['conflicts'], 0)

    def test_successful_collection_does_not_prove_daily_zero_trades(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / 'opencli'
            fake.write_text("""#!/usr/bin/env python3
import json, sys
kind = sys.argv[sys.argv.index('--kind') + 1]
rows = {
    'accounts': {'manual': [{'manual_id': 'synthetic', 'upload_time': '1767628800'}], 'common': [], 'rzrq': [], 'fund': []},
    'positions': {'upload_time': '1767628800', 'position': [{'code': '000001', 'count': '1'}]},
    'trades': {'total': '0', 'page': '1', 'max_page': '1', 'count': '200', 'list': []},
}
print(json.dumps({'ok': True, 'data': {'status': 200, 'body': json.dumps({'error_code': 0, 'ex_data': rows[kind]})}}))
""")
            fake.chmod(0o700)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'])
            base = [sys.executable, str(COLLECTOR), '--db', str(root / 'ledger.sqlite')]
            subprocess.run(base + ['collect', '--account', 'synthetic'], env=env,
                           check=True, text=True, capture_output=True)
            result = subprocess.run(base + ['trades', '--account', 'synthetic', '--start',
                                           '2026-01-05', '--end', '2026-01-05'],
                                    env=env, check=True, text=True, capture_output=True)
            payload = json.loads(result.stdout)
            self.assertEqual(payload['trades'], [])
            self.assertEqual(payload['coverage'], 'unproven')

    def test_conflicting_trade_is_reported_without_claiming_coverage(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / 'opencli'
            fake.write_text('''#!/usr/bin/env python3
import json, os, sys
kind = sys.argv[sys.argv.index('--kind') + 1]
rows = {
    'accounts': {'manual': [{'manual_id': 'synthetic', 'upload_time': '1767628800'}], 'common': [], 'rzrq': [], 'fund': []},
    'positions': {'upload_time': '1767628800', 'position': [{'code': '000001', 'count': '1'}]},
    'trades': {'total': '1', 'page': '1', 'max_page': '1', 'count': '200', 'list': [{'history_id': 'trade-1', 'entry_date': '2026-01-05', 'code': '000001', 'entry_price': os.environ['SYNTHETIC_PRICE']}]},
}
print(json.dumps({'ok': True, 'data': {'status': 200, 'body': json.dumps({'error_code': 0, 'ex_data': rows[kind]})}}))
''')
            fake.chmod(0o700)
            env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'])
            base = [sys.executable, str(COLLECTOR), '--db', str(root / 'ledger.sqlite')]
            for price in ('10', '11'):
                env['SYNTHETIC_PRICE'] = price
                subprocess.run(base + ['collect', '--account', 'synthetic'], env=env,
                               check=True, text=True, capture_output=True)
            result = subprocess.run(base + ['trades', '--account', 'synthetic', '--start',
                                           '2026-01-05', '--end', '2026-01-05'],
                                    env=env, check=True, text=True, capture_output=True)
            payload = json.loads(result.stdout)
            self.assertEqual(payload['conflicts'], 1)
            self.assertEqual(payload['coverage'], 'unproven')
            self.assertEqual(payload['trades'][0]['trade']['price'], '10')
