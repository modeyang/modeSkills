"""#152 离线验收：飞书卡片信息层级、详情入口与 09:35 复核点收敛。"""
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
WATCHLIST = FIXTURES / 'watchlist'
ENGINE = SKILL / 'scripts' / 'auction_engine.py'

sys.path.insert(0, str(SKILL / 'scripts'))
deliver = importlib.import_module('deliver')
render = importlib.import_module('render')

EXPECTED = ('预判', '宽度与条件', '指数', '持仓', '观察池', '09:35 复核点', '缺口')


class CardLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        out = Path(cls._tmp.name) / 'out'
        env = dict(os.environ, INVESTRAG_ROOT=str(WATCHLIST))
        completed = subprocess.run(
            [sys.executable, str(ENGINE), '--today', '--fixture',
             str(FIXTURES / 'trading_day'), '--out-dir', str(out)],
            text=True, capture_output=True, env=env)
        assert completed.returncode == 0, completed.stderr + completed.stdout
        cls.payload = json.loads((out / 'auction.json').read_text(encoding='utf-8'))
        cls.card = deliver.build_card(cls.payload)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def sections(self):
        return [element['text']['content'].splitlines()[0].strip('*')
                for element in self.card['elements'] if element['tag'] == 'div'][:-1]

    def test_read_order_is_market_then_holdings_then_pool(self):
        self.assertEqual(tuple(render.CARD_SECTIONS), EXPECTED)
        self.assertEqual(tuple(self.sections()), EXPECTED)

    def test_repeated_ledger_blocks_are_not_in_the_card(self):
        text = '\n'.join(deliver.card_texts(self.card))
        for dropped in ('**板块分组**', '**市场情绪**', '**前一日基准**', '**时点索引**'):
            self.assertNotIn(dropped, text)
        self.assertIn('## 板块分组', render.render_markdown(self.payload))
        self.assertIn('## 前一日基准', render.render_markdown(self.payload))

    def test_detail_entry_is_explicit_and_has_no_local_path(self):
        text = '\n'.join(deliver.card_texts(self.card))
        self.assertIn(render.DETAIL_NOTE, text)
        self.assertNotIn('/Users/', text)
        self.assertNotIn(str(SKILL), text)

    def test_recheck_points_are_capped_and_deduplicated(self):
        lines = list(render._message_recheck(self.payload))
        self.assertLessEqual(len(lines), 5)
        texts = [line.split('. ', 1)[1] for line in lines]
        self.assertEqual(len(texts), len(set(texts)))

    def test_material_gaps_are_visible_and_ledger_keeps_all(self):
        material = render._material_gaps(self.payload['gaps'])
        text = '\n'.join(deliver.card_texts(self.card))
        for gap in material:
            self.assertIn(render._no_local_paths(gap), text)
        self.assertIn('## 缺口', render.render_markdown(self.payload))

    def test_watchlist_is_grouped_by_purpose_and_warns_about_single_samples(self):
        text = '\n'.join(deliver.card_texts(self.card))
        for label in ('持仓（', '核心候选（', '风向标（', '风险（'):
            self.assertIn(label, text)
        self.assertIn(render.WATCHLIST_NOTE, render.render_markdown(self.payload))

    def test_card_size_and_privacy_gates_still_pass(self):
        deliver.guard_card(self.card)
        self.assertLessEqual(len(deliver.card_json(self.card).encode('utf-8')),
                             deliver.MAX_TEXT_BYTES)


if __name__ == '__main__':
    unittest.main()
