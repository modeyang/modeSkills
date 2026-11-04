import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'examples/demo-ontology'


def chrome_path():
    chrome = shutil.which('chromium') or shutil.which('google-chrome')
    mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    return chrome or (str(mac_chrome) if mac_chrome.exists() else None)


class ViewerSemanticsTest(unittest.TestCase):
    """The graph must show neutral relation direction, confidence and verification separately."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)
        edges = self.demo / 'edges.json'
        data = json.loads(edges.read_text())
        data['edges'].append({'from': 'demo.compute.controller', 'to': 'demo.act.motion',
                              'relation': 'uses', 'confidence': 'low', 'facets': []})
        edges.write_text(json.dumps(data))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                              cwd=self.base, env=dict(os.environ, PYTHONPATH=str(ROOT)),
                              text=True, capture_output=True)

    def build(self):
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def test_low_confidence_and_verification_are_not_merged(self):
        text = self.build().read_text()
        match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        payload = json.loads(match[1])
        self.assertEqual(payload['relations']['uses'], '前者在实现中消费后者')
        self.assertEqual(payload['confidenceLabels']['low'], '低置信度')
        self.assertIn('class="edge confidence-low"', text)
        self.assertIn('data-confidence="low"', text)
        self.assertIn('前者在实现中消费后者（低置信度）', text)
        self.assertIn('stroke-dasharray', text)
        self.assertIn('虚线为低置信度', text)
        self.assertIn('都不代表已核验', text)
        script = (ROOT / 'assets/explorer.js').read_text()
        self.assertNotIn('上游', script)
        self.assertNotIn('下游', script)
        self.assertIn("unverified: '未核验'", script)
        self.assertIn('指向此节点的关系', script)
        self.assertIn('从此节点出发的关系', script)
        # Relation filter buttons must read the Chinese semantics, not the raw vocabulary id.
        self.assertIn('label: relationText(id)', script)

    def test_companies_render_beside_their_node(self):
        text = self.build().read_text()
        match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
        self.assertIsNotNone(match)
        assert match is not None
        payload = json.loads(match[1])
        # Every node gets a company column in the graph, not only in the details panel.
        self.assertEqual(text.count('data-companies-for='), len(payload['nodes']))
        self.assertIn('data-companies-for="demo.sense.vision"', text)
        self.assertIn('示例感知科技', text)
        self.assertIn('● ', text)
        self.assertIn('无公司映射', text)
        self.assertIn('节点右侧为公司业务映射', text)
        script = (ROOT / 'assets/explorer.js').read_text()
        # Company labels must follow node visibility, and search must match company names.
        self.assertIn('column.style.display = visible.has(column.dataset.companiesFor)', script)
        self.assertIn('nodeCompanyNames', script)
        # A folded "+N 家" must lead to the full list, not stand in for it.
        self.assertIn("select(column.dataset.companiesFor)", script)
        self.assertIn('点击公司列可展开全部公司与证据', text)
        self.assertIn('不代表该公司不做这块业务', text)

    def test_company_columns_are_drawn_above_lane_backgrounds(self):
        text = self.build().read_text()
        first_lane = text.index('class="lane"')
        last_lane = text.rindex('class="lane"')
        first_company = text.index('data-companies-for=')
        # A later lane rect must not paint over an earlier lane's company labels.
        self.assertGreater(first_company, last_lane)
        self.assertGreater(first_company, first_lane)

    def test_browser_shows_semantics_and_badges(self):
        chrome = chrome_path()
        if not chrome:
            self.skipTest('Chromium unavailable; run browser assertions in a browser')
        out = self.build()
        assertions = (ROOT / 'tests/browser-semantics.js').read_text()
        text = out.read_text().replace(
            '<head>',
            "<head><script>window.testErrors=[];window.addEventListener('error',e=>testErrors.push(e.message));"
            "window.addEventListener('unhandledrejection',e=>testErrors.push(String(e.reason)))</script>")
        out.write_text(text.replace('</body>', f'<script>{assertions}</script></body>'))
        wrapper = self.demo / 'dist/wrapper.html'
        wrapper.write_text('<!doctype html><iframe width=390 height=900 src="graph.html#node=demo.compute.controller"></iframe>'
                           '<script>setTimeout(() => document.body.dataset.testResult = '
                           "document.querySelector('iframe').contentDocument.body.dataset.testResult || 'TIMEOUT', 2000)</script>")
        result = subprocess.run(
            [chrome, '--headless', '--disable-gpu', '--no-sandbox', '--disable-dev-shm-usage',
             '--hide-scrollbars', '--allow-file-access-from-files', '--window-size=390,900',
             '--virtual-time-budget=3000', '--dump-dom', wrapper.as_uri()],
            text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('data-test-result="PASS"', result.stdout)


if __name__ == '__main__':
    unittest.main()
