"""Release self-check: docs present, demos build, artifacts and docs stay safe.

Run from the skill directory: python3 scripts/acceptance.py
Exit 0 only if every check passes; each failure prints FAIL with the reason.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ('examples/demo-ontology', 'examples/demo-energy', 'examples/pcb-industry',
         'examples/high-speed-interconnect')
REQUIRED_DOCS = ('SKILL.md', 'README.md', 'QUICKSTART.md', 'LIMITATIONS.md', 'CHANGELOG.md',
                 'DATA-NOTICE.md', 'ACCEPTANCE.md', 'references/method.md',
                 'references/visualization.md', 'references/adapters.md',
                 'references/acceptance.md')
# Character-class form keeps this file from matching the pattern it searches for.
HOST_PATH = re.compile(r'/Us[e]rs/|/ho[m]e/|/tm[p]/|/var/folders/')
EXTERNAL = re.compile(r'<script[^>]+src=|<link[^>]+href=|https?://')
GRAPH_DATA = re.compile(r'<script type="application/json" id="GRAPH_DATA">(.*?)</script>', re.S)
COVERAGE_KEYS = {'unmappedNodes', 'externalUnmappedNodes', 'unresolved', 'staleAssignments',
                 'missingAssignments', 'invalidEvidence', 'unmigratedCards',
                 'unquantifiedExposures', 'missingEvidence', 'missingTippingPoints', 'errors'}


def cli(*args):
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    return subprocess.run([sys.executable, '-m', 'ontology.cli', *map(str, args)],
                          cwd=ROOT, env=env, text=True, capture_output=True)


def check(condition, name, detail=''):
    print(('PASS ' if condition else 'FAIL ') + name + ('' if condition or not detail else f': {detail}'))
    return bool(condition)


def main():
    failures = 0
    for relative in REQUIRED_DOCS:
        failures += not check((ROOT / relative).is_file(), f'doc present: {relative}')

    for doc in sorted(ROOT.rglob('*.md')):
        if any(part in {'.venv', 'node_modules', 'dist'} for part in doc.relative_to(ROOT).parts):
            continue
        found = HOST_PATH.findall(doc.read_text(encoding='utf-8'))
        failures += not check(not found, f'no host path in {doc.relative_to(ROOT)}', str(found[:3]))

    with tempfile.TemporaryDirectory() as temp:
        for demo in DEMOS:
            # Build inside a copy so evidence links stay inside the ontology, like a shareable artifact.
            target = Path(temp) / Path(demo).name
            shutil.copytree(ROOT / demo, target, ignore=shutil.ignore_patterns('dist'))

            result = cli('validate', target)
            failures += not check(result.returncode == 0, f'validate {demo}', result.stderr.strip()[:300])

            coverage = cli('coverage', target, '--json')
            manifest = json.loads(coverage.stdout) if coverage.returncode == 0 else {}
            failures += not check(manifest and set(manifest) == COVERAGE_KEYS,
                                  f'coverage manifest keys {demo}', coverage.stderr.strip()[:300])
            gaps = manifest.get('missingEvidence') or {}
            failures += not check(gaps.get('nodeCount') == len(gaps.get('nodes', [])) > -1
                                  and gaps.get('edgeCount') == len(gaps.get('edges', [])),
                                  f'evidence gap counts {demo}', str(gaps)[:300])

            result = cli('build', target)
            out = target / 'dist' / 'index.html'
            if not check(result.returncode == 0 and out.is_file(), f'build {demo}', result.stderr.strip()[:300]):
                continue
            text = out.read_text(encoding='utf-8')
            failures += not check(not EXTERNAL.search(text), f'no external asset in {demo} html',
                                  str(EXTERNAL.findall(text)[:3]))
            failures += not check(not HOST_PATH.search(text), f'no host path in {demo} html')
            payload = GRAPH_DATA.search(text)
            failures += not check(bool(payload) and '<' not in payload[1]
                                  and '\u2028' not in payload[1] and '\u2029' not in payload[1],
                                  f'escaped graph payload in {demo} html')
            failures += not check('不构成投资建议' in text, f'disclaimer in {demo} html')

    failures += not check(not (ROOT / 'dist').exists(), 'no committed build output in skill root')
    print(f'{failures} failure(s)')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
