import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / 'examples/demo-ontology'


def graph_payload(text):
    match = re.search(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', text, re.S)
    assert match is not None
    return match.group(1)


class CliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.demo = self.base / 'demo'
        shutil.copytree(DEMO, self.demo)

    def run_cli(self, *args, shim=False):
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        entry = [str(ROOT / 'scripts/ontology.py')] if shim else ['-m', 'ontology.cli']
        return subprocess.run([sys.executable, *entry, *map(str, args)], cwd=self.base,
                              env=env, text=True, capture_output=True)

    def config(self, edit):
        path = self.demo / 'ontology.yaml'
        data = yaml.safe_load(path.read_text())
        edit(data)
        path.write_text(yaml.safe_dump(data, allow_unicode=True))

    def test_build_and_validate(self):
        self.assertEqual(self.run_cli('validate', self.demo).returncode, 0)
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out, shim=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        graph = json.loads(graph_payload(text))
        self.assertEqual((len(graph['nodes']), len(graph['edges'])), (3, 2))
        self.assertIn('<svg', text)
        self.assertIn('tabindex="0"', text)
        self.assertNotRegex(text, r'<script[^>]+src=|<link[^>]+href=|https?://')
        self.assertNotIn(str(self.base), text)
        self.assertIn('合成', text)

    def test_company_exposures_and_evidence_in_graph(self):
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        graph = json.loads(graph_payload(text))
        companies = graph['companies']
        self.assertEqual({c['name'] for c in companies}, {'示例感知科技', '示例系统公司'})
        exposures = [e for c in companies for e in c['exposures']]
        self.assertEqual({e['role'] for e in exposures}, {'direct', 'adjacent'})
        self.assertGreaterEqual(sum(e['node'] == 'demo.sense.vision' for e in exposures), 2)
        self.assertFalse(any(e['node'] == 'demo.act.motion' for e in exposures))
        for exposure in exposures:
            for link in exposure['evidence']:
                self.assertTrue((out.parent / link).is_file(), link)

    def test_explorer_controls_are_present_in_built_document(self):
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)

        class Elements(HTMLParser):
            def __init__(self):
                super().__init__()
                self.elements = []

            def handle_starttag(self, tag, attrs):
                self.elements.append((tag, dict(attrs)))

        dom = Elements()
        dom.feed(out.read_text())
        ids = {attrs.get('id') for _, attrs in dom.elements}
        self.assertTrue({'search', 'segment-filters', 'relation-filters',
                         'empty-state', 'details', 'reset', 'zoom-in', 'zoom-out'} <= ids)
        nodes = [attrs for tag, attrs in dom.elements if tag == 'g' and 'data-node' in attrs]
        self.assertEqual(len(nodes), 3)
        self.assertTrue(all(n.get('role') == 'button' and n.get('tabindex') == '0' for n in nodes))

    def test_browser_explorer(self):
        chrome = shutil.which('chromium') or shutil.which('google-chrome')
        if not chrome:
            mac_chrome = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
            chrome = str(mac_chrome) if mac_chrome.exists() else None
        if not chrome:
            self.skipTest('Chromium unavailable; run browser assertions in a browser')
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        assertions = (ROOT / 'tests/browser-assertions.js').read_text()
        text = out.read_text().replace('<head>', "<head><script>window.testErrors=[];window.addEventListener('error',e=>testErrors.push(e.message));window.addEventListener('unhandledrejection',e=>testErrors.push(String(e.reason)))</script>")
        out.write_text(text.replace('</body>', f'<script>{assertions}</script></body>'))
        wrapper = self.demo / 'dist/wrapper.html'
        wrapper.write_text('<!doctype html><iframe width=390 height=900 src="graph.html#node=demo.sense.vision"></iframe>'
                           '<script>setTimeout(() => document.body.dataset.testResult = '
                           "document.querySelector('iframe').contentDocument.body.dataset.testResult || 'TIMEOUT', 2000)</script>")
        result = subprocess.run([chrome, '--headless', '--disable-gpu', '--no-sandbox',
                                 '--disable-dev-shm-usage',
                                 '--hide-scrollbars', '--allow-file-access-from-files', '--window-size=390,900',
                                 '--virtual-time-budget=3000', '--dump-dom',
                                 wrapper.as_uri()],
                                text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('data-test-result="PASS"', result.stdout)

    def test_safe_json(self):
        self.config(lambda d: d['nodes'][0].update(name='</script>\u2028\u2029'))
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        payload = graph_payload(text)
        self.assertNotIn('<', payload)
        self.assertNotIn('\u2028', payload)
        self.assertNotIn('\u2029', payload)
        self.assertEqual(json.loads(payload)['nodes'][0]['name'], '</script>\u2028\u2029')

    def test_invalid_config_and_edges_do_not_write(self):
        for edit, expected in [
            (lambda d: d['nodes'].append(d['nodes'][0]), 'duplicate'),
            (lambda d: d['nodes'][0].update(segment='missing'), 'segment'),
            (lambda d: d['paths'].update(companies='../secret'), 'paths.companies'),
            (lambda d: d['paths'].pop('companies'), 'paths.companies'),
            (lambda d: d.update(adapter='other'), 'adapter'),
        ]:
            with self.subTest(expected=expected):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.config(edit)
                out = self.demo / 'dist/invalid.html'
                result = self.run_cli('build', self.demo, '--out', out)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertFalse(out.exists())
        edges = self.demo / 'edges.json'
        shutil.rmtree(self.demo)
        shutil.copytree(DEMO, self.demo)
        edges.write_text(json.dumps({'edges': [{'from': 'demo.sense.vision', 'to': 'demo.missing.node', 'relation': 'unknown', 'confidence': 'medium', 'facets': []}]}))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('unknown', result.stderr)
        self.assertIn('demo.missing.node', result.stderr)

    def test_build_rejects_output_outside_ontology_directory(self):
        out = self.base / 'outside.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('inside the ontology directory', result.stderr)
        self.assertFalse(out.exists())

        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        graph = json.loads(graph_payload(text))
        companies = graph['companies']
        self.assertEqual({c['name'] for c in companies}, {'示例感知科技', '示例系统公司'})
        exposures = [e for c in companies for e in c['exposures']]
        self.assertEqual({e['role'] for e in exposures}, {'direct', 'adjacent'})
        self.assertGreaterEqual(sum(e['node'] == 'demo.sense.vision' for e in exposures), 2)
        self.assertFalse(any(e['node'] == 'demo.act.motion' for e in exposures))
        self.assertTrue(all(e['node'] in {n['id'] for n in graph['nodes']} for e in exposures))
        for exposure in exposures:
            for link in exposure['evidence']:
                self.assertTrue((out.parent / link).is_file(), link)
        self.assertIn('extracted/demo-alpha-vision.md', text)

    def test_invalid_evidence_and_reconciliation(self):
        card = self.demo / 'companies/alpha.md'
        original = card.read_text()
        for replacement in ('../outside.md', str(self.base / 'outside.md'), 'extracted/missing.md'):
            with self.subTest(evidence=replacement):
                card.write_text(original.replace('extracted/demo-alpha-vision.md', replacement))
                out = self.demo / 'dist/invalid.html'
                result = self.run_cli('build', self.demo, '--out', out)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('示例感知科技', result.stderr)
                self.assertIn('evidence', result.stderr)
                self.assertFalse(out.exists())
        outside = self.base / 'outside.md'
        outside.write_text('outside')
        (self.demo / 'extracted/escape.md').symlink_to(outside)
        card.write_text(original.replace('extracted/demo-alpha-vision.md', 'extracted/escape.md'))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('evidence', result.stderr)
        card.write_text(original.replace('chain_nodes: [demo.sense.vision]', 'chain_nodes: [demo.compute.controller]'))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1, result.stderr)
        for value in ('示例感知科技', 'demo.sense.vision', 'chain_nodes'):
            self.assertIn(value, result.stderr)

    def test_node_and_edge_evidence_paths_are_validated_and_counted(self):
        def manifest():
            result = self.run_cli('coverage', self.demo, '--json')
            return result, json.loads(result.stdout)

        result, data = manifest()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((data['missingEvidence']['nodeCount'], data['missingEvidence']['edgeCount']), (3, 2))

        def write_evidence(node_evidence, edge_evidence):
            self.config(lambda d: d['nodes'][0].update(evidence=node_evidence))
            path = self.demo / 'edges.json'
            edges = json.loads(path.read_text())
            edges['edges'][0]['evidence'] = edge_evidence
            path.write_text(json.dumps(edges))

        write_evidence(['sources/README.md'], ['extracted/demo-alpha-vision.md'])
        self.assertEqual(self.run_cli('validate', self.demo).returncode, 0)
        result, data = manifest()
        self.assertEqual((data['missingEvidence']['nodeCount'], data['missingEvidence']['edgeCount']), (2, 1))
        self.assertEqual(data['missingEvidence']['edges'], [{'from': 'demo.compute.controller', 'to': 'demo.act.motion',
                                                             'relation': 'feeds'}])
        out = self.demo / 'dist/graph.html'
        self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 0)

        for bad in (['../outside.md'], [str(self.base / 'outside.md')], ['extracted/missing.md'], [], ''):
            with self.subTest(node_evidence=bad):
                write_evidence(bad, ['extracted/demo-alpha-vision.md'])
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1)
                self.assertIn('demo.sense.vision', result.stderr)
                self.assertIn('evidence', result.stderr)
        write_evidence(['sources/README.md'], [str(self.base / 'outside.md')])
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('edges[0].evidence', result.stderr)
        result, data = manifest()
        self.assertEqual(result.returncode, 1)
        self.assertIn('edges[0].evidence', str(data['invalidEvidence']))
        out = self.demo / 'dist/invalid.html'
        self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
        self.assertFalse(out.exists())

    def test_coverage_warns_when_successful_build_has_missing_mapping(self):
        card = self.demo / 'companies/alpha.md'
        parts = card.read_text().split('---', 2)
        company = yaml.safe_load(parts[1])
        company['chain_adjacent'] = []
        company['exposures'] = [e for e in company['exposures'] if e['node'] != 'demo.compute.controller']
        card.write_text('---\n' + yaml.safe_dump(company, allow_unicode=True) + '---' + parts[2])
        result = self.run_cli('coverage', self.demo, '--json')
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(set(manifest), {'unmappedNodes', 'unresolved', 'staleAssignments',
                                         'missingAssignments', 'invalidEvidence',
                                         'unmigratedCards', 'errors', 'missingEvidence', 'missingTippingPoints'})
        self.assertIn('demo.compute.controller', manifest['unmappedNodes'])
        out = self.demo / 'dist/graph.html'
        result = self.run_cli('build', self.demo, '--out', out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('demo.compute.controller', out.read_text().split('id="coverage-warning"')[1].split('</', 1)[0])

    def test_coverage_distinguishes_invalid_references_and_assignments(self):
        card = self.demo / 'companies/alpha.md'
        text = card.read_text().replace('chain_nodes: [demo.sense.vision]', 'chain_nodes: [demo.act.motion]')
        text = text.replace('extracted/demo-alpha-vision.md', '../missing.md')
        card.write_text(text)
        edges = self.demo / 'edges.json'
        data = json.loads(edges.read_text())
        data['edges'][0]['to'] = 'demo.missing.node'
        edges.write_text(json.dumps(data))
        result = self.run_cli('coverage', self.demo, '--json')
        self.assertEqual(result.returncode, 1, result.stderr)
        manifest = json.loads(result.stdout)
        for key, value in [('unresolved', 'demo.missing.node'),
                           ('staleAssignments', 'demo.act.motion'),
                           ('missingAssignments', 'demo.sense.vision'),
                           ('invalidEvidence', '../missing.md')]:
            self.assertIn(value, str(manifest[key]))
        self.assertTrue(manifest['errors'])
        out = self.demo / 'dist/existing.html'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text('previous output')
        self.assertEqual(self.run_cli('build', self.demo, '--out', out).returncode, 1)
        self.assertEqual(out.read_text(), 'previous output')

    def test_host_paths_legacy_bypass_and_segment_mismatch_are_rejected(self):
        card = self.demo / 'companies/alpha.md'
        original = card.read_text()
        card.write_text(original.replace('ticker: DEMO-A', 'ticker: DEMO-A\nsources: [/Users/alice/private.pdf]'))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('host absolute path', result.stderr)

        card.write_text(original.replace("    as_of: '2026-01-01'\n    verification_status: unverified", "    legacy: true"))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('as_of', result.stderr)
        self.assertIn('示例感知科技', result.stderr)

        card.write_text(original)
        self.config(lambda d: d['nodes'][0].update(segment='compute'))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('disagrees with node id', result.stderr)

    def test_validate_errors_identify_objects(self):
        for edit, expected in [
            (lambda d: d['nodes'].append(d['nodes'][0]), 'demo.sense.vision'),
            (lambda d: d['paths'].pop('companies'), 'paths.companies'),
            (lambda d: d['paths'].update(companies='../escape'), 'paths.companies'),
        ]:
            with self.subTest(expected=expected):
                shutil.rmtree(self.demo)
                shutil.copytree(DEMO, self.demo)
                self.config(edit)
                result = self.run_cli('validate', self.demo)
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stderr)
        shutil.rmtree(self.demo)
        shutil.copytree(DEMO, self.demo)
        edges = self.demo / 'edges.json'
        data = json.loads(edges.read_text())
        data['edges'][0]['relation'] = 'bad-relation'
        edges.write_text(json.dumps(data))
        result = self.run_cli('validate', self.demo)
        self.assertEqual(result.returncode, 1)
        self.assertIn('edges[0]', result.stderr)
        self.assertIn('bad-relation', result.stderr)

    def test_init_empty_then_validate_and_build(self):
        target = self.base / 'new'
        target.mkdir()
        title = '测试: "新行业"'
        result = self.run_cli('init', target, '--name', 'new-industry', '--title', title)
        self.assertEqual(result.returncode, 0, result.stderr)
        config = yaml.safe_load((target / 'ontology.yaml').read_text())
        self.assertEqual((config['id'], config['title'], config['root']), ('new-industry', title, 'new'))
        self.assertTrue(all(node['id'].startswith('new.') for node in config['nodes']))
        for name in ('concept.md', 'edges.json', 'companies/example.md',
                     'sources/source-index.md', 'extracted/demo-alpha-vision.md'):
            self.assertTrue((target / name).is_file(), name)
        notice = (target / 'concept.md').read_text()
        for phrase in ('合成', '开源', '不构成投资建议', '来源', '证据'):
            self.assertIn(phrase, notice)
        result = self.run_cli('validate', target)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_cli('build', target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((target / 'dist/index.html').is_file())

    def test_init_refusal_and_safe_force_repeat(self):
        target = self.base / 'new'
        target.mkdir()
        (target / 'keep.txt').write_text('keep')
        result = self.run_cli('init', target, '--name', 'example', '--title', 'Example')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(target.iterdir()), [target / 'keep.txt'])
        result = self.run_cli('init', target, '--name', 'example', '--title', 'Example', '--force')
        self.assertEqual(result.returncode, 0, result.stderr)
        config = target / 'ontology.yaml'
        original = config.read_bytes()
        self.assertNotEqual(self.run_cli('init', target, '--name', 'example', '--title', 'Example').returncode, 0)
        result = self.run_cli('init', target, '--name', 'changed', '--title', 'Changed', '--force')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_bytes(), original)
        self.assertEqual((target / 'keep.txt').read_text(), 'keep')
        self.assertEqual(self.run_cli('validate', target).returncode, 0)

    def test_init_rejects_invalid_slug_and_symlink_escape(self):
        target = self.base / 'new'
        result = self.run_cli('init', target, '--name', '../bad', '--title', 'Example')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())
        target.mkdir()
        (target / 'companies').symlink_to(self.base, target_is_directory=True)
        result = self.run_cli('init', target, '--name', 'example', '--title', 'Example', '--force')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.base / 'example.md').exists())

    def test_usage_and_missing_input(self):
        self.assertEqual(self.run_cli('--help').returncode, 0)
        self.assertEqual(self.run_cli('build').returncode, 2)
        self.assertEqual(self.run_cli('validate', self.base / 'missing').returncode, 1)


if __name__ == '__main__':
    unittest.main()
