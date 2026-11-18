"""Magpie hub channel: tool namespacing, envelope parsing, and inherited normalization.

The transport is the single seam `HubSession._post`, scripted here. No hub, no network, no account.
"""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import importlib.util

ROOT = Path(__file__).resolve().parents[1]
HUB = ROOT / 'scripts' / 'portfolio_hub.py'
ACCOUNT = 'synthetic-account'


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def envelope(payload, message, is_error=False):
    result = {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False)}],
              'isError': is_error}
    return {'Content-Type': 'text/event-stream'}, json.dumps({'jsonrpc': '2.0', 'id': message['id'],
                                                             'result': result}) + '\n\n'


class HubTest(unittest.TestCase):
    def setUp(self):
        self.hub = load(HUB, 'portfolio_hub_for_tests')
        self.calls = []

    def scripted(self, replies):
        def post(body):
            self.calls.append(body)
            method = body.get('method')
            if method == 'initialize':
                return {'Mcp-Session-Id': 's1'}, json.dumps(
                    {'jsonrpc': '2.0', 'id': body['id'], 'result': {'serverInfo': {'name': 'magpie'}}})
            if method == 'notifications/initialized':
                return {}, ''
            return envelope(replies[body['params']['name']], body)
        return post

    def channel(self, replies):
        session = self.hub.HubSession()
        session._post = self.scripted(replies)  # the only transport seam
        channel = self.hub.Channel(session=session)
        return channel

    def test_tool_names_keep_the_hub_namespace_and_normalization_is_inherited(self):
        channel = self.channel({'tzzb__promptAccountSelection': {
            'fund_key': [], 'rzrq_fund_key': [{'id': ACCOUNT, 'name': '股票账户',
                                               'lastSyncTime': '2026-01-01 08:00:00'}],
            'manual_id': [], 'fund_id': [], 'cust_id': []},
            'tzzb__queryStockPosition': {
                'totalMarketValue': '81702.00', 'totalAsset': '140219.9700', 'availableFunds': '58517.9700',
                'totalLiability': '59313.1200',
                'holdings': [{'stockCode': '002396', 'stockName': '星网锐捷', 'holdQuantity': '3400',
                              'currentPrice': '24.03', 'costPrice': '24.8670', 'marketValue': '81702.00'},
                             {'stockCode': '301413', 'stockName': '安培龙', 'holdQuantity': '0'}]}})
        accounts = channel.fetch('accounts')
        self.assertEqual([row['account_id'] for row in accounts['rzrq']], [ACCOUNT])
        self.assertEqual(accounts['rzrq'][0]['upload_time'], '1767225600000')
        positions = channel.fetch('positions', 0)
        # Cleared rows stay in the ledger's history, never in the snapshot; numbers keep their text.
        self.assertEqual([(row['code'], row['count'], row['cost']) for row in positions['position']],
                         [('002396', '3400', '24.8670')])
        self.assertEqual([call['params']['name'] for call in self.calls if call.get('method') == 'tools/call'],
                         ['tzzb__promptAccountSelection', 'tzzb__promptAccountSelection',
                          'tzzb__queryStockPosition'])
        # The ledger tool rejects a missing account argument, so the empty strings must survive the hop.
        self.assertEqual(self.calls[-1]['params']['arguments'],
                         {'fundKey': '', 'rzrqFundKey': ACCOUNT, 'manualId': ''})

    def test_upstream_error_and_non_loopback_url_fail_closed(self):
        session = self.hub.HubSession()
        session._post = lambda body: ({}, json.dumps({'jsonrpc': '2.0', 'id': body['id'],
                                                     'result': {'content': [{'type': 'text',
                                                                              'text': '{"error_code":"1"}'}],
                                                                'isError': False}}))
        with self.assertRaises(ValueError):
            session.tool('promptAccountSelection', {'scope': 'all'})
        # Only loopback is allowed: a hub on a remote origin would execute far more than it returns.
        with patch.dict(os.environ, {'PORTFOLIO_HUB_URL': 'http://example.com/mcp'}):
            with self.assertRaises(ValueError):
                self.hub.hub_url()


if __name__ == '__main__':
    unittest.main()
