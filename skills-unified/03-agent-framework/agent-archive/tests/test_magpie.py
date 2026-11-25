import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(tmp_path, *args):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'scripts')}
    return subprocess.run([sys.executable, '-m', 'agent_archive.cli', '--date', '2026-10-26',
                           '--output-dir', str(tmp_path / 'out'), '--json', *args],
                          capture_output=True, text=True, env=env)


def memory(root, timestamp='2026-10-26T02:00:00Z'):
    root.mkdir()
    raw = b'memory Bearer abcdefghijkl\n'
    (root / 'entry.md').write_bytes(raw)
    index = {'version': 1, 'files': {'entry.md': {'hash': hashlib.sha256(raw).hexdigest(),
             'memory': {'created': timestamp, 'updated': timestamp, 'kind': 'fact',
                        'scope': 'global', 'status': 'active',
                        'sources': [{'at': timestamp, 'agent': 'test-agent'}]}}}}
    (root / 'index.json').write_text(json.dumps(index))
    return index


def test_magpie_cli_boundaries_redaction_and_checksums(tmp_path):
    gateway = tmp_path / 'gateway'
    gateway.mkdir()
    rows = [{'time': t, 'agent': 'agent-a', 'session': 'session-a', 'model': 'model-a',
             'status': 200, 'input': 'Bearer abcdefghijkl', 'output': 'result'} for t in
            ('2026-10-25T15:59:59Z', '2026-10-25T16:00:00Z', '2026-10-26T16:00:00Z')]
    (gateway / 'turns.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows))
    store = tmp_path / 'memory'
    memory(store)
    args = ('--native-root', f'magpie-conversations={gateway}', '--native-root', f'magpie-memory={store}')
    result = run(tmp_path, *args)
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    sources = manifest['coverage']['layers']['native']['sources']
    assert sources['native_magpie_conversations']['exported_records'] == 1
    assert sources['native_magpie_memory']['exported_records'] == 1
    text = '\n'.join(p.read_text() for p in (tmp_path / 'out').rglob('*.md'))
    assert all(v in text for v in ('model-a', 'agent-a', 'session-a', 'fact', 'global', 'test-agent', '[REDACTED]'))
    assert 'abcdefghijkl' not in text
    assert '"session": "session-a"' in text  # normalized metadata permits reconciliation
    assert '"session": "[REDACTED]"' in text  # raw JSON uses the existing session-secret rule
    assert run(tmp_path, '--verify-checksums').returncode == 0


def test_failure_on_bad_json_hash_and_symlink(tmp_path):
    gateway = tmp_path / 'gateway'
    gateway.mkdir()
    log = gateway / 'turns.jsonl'
    log.write_text('{bad}\n')
    assert run(tmp_path, '--native-root', f'magpie-conversations={gateway}').returncode != 0
    log.unlink()
    outside = tmp_path / 'outside.jsonl'
    outside.write_text('{}\n')
    log.symlink_to(outside)
    assert run(tmp_path, '--native-root', f'magpie-conversations={gateway}').returncode != 0
    store = tmp_path / 'memory'
    index = memory(store)
    index['files']['entry.md']['hash'] = '0' * 64
    (store / 'index.json').write_text(json.dumps(index))
    assert run(tmp_path, '--native-root', f'magpie-memory={store}').returncode != 0
    (store / 'entry.md').unlink()
    (store / 'entry.md').symlink_to(outside)
    assert run(tmp_path, '--native-root', f'magpie-memory={store}').returncode != 0
    assert not (tmp_path / 'out').exists()


def test_memory_window_boundaries(tmp_path):
    store = tmp_path / 'memory'
    index = memory(store, '2026-10-25T15:59:59Z')
    entry = index['files']['entry.md']
    for name, timestamp in [('start.md', '2026-10-25T16:00:00Z'),
                            ('end.md', '2026-10-26T16:00:00Z')]:
        (store / name).write_bytes((store / 'entry.md').read_bytes())
        copied = json.loads(json.dumps(entry))
        copied['memory'].update(created=timestamp, updated=timestamp, sources=[{'at': timestamp}])
        index['files'][name] = copied
    (store / 'index.json').write_text(json.dumps(index))
    result = run(tmp_path, '--native-root', f'magpie-memory={store}')
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)['manifest']['coverage']['layers']['native']['sources']['native_magpie_memory']
    assert info['files_scanned'] == 3 and info['exported_records'] == 1


def test_memory_source_time_does_not_select_entry(tmp_path):
    store = tmp_path / 'memory'
    index = memory(store, '2026-10-25T15:59:59Z')
    index['files']['entry.md']['memory']['sources'][0]['at'] = '2026-10-26T02:00:00Z'
    (store / 'index.json').write_text(json.dumps(index))
    result = run(tmp_path, '--native-root', f'magpie-memory={store}')
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)['manifest']['coverage']['layers']['native']['sources']['native_magpie_memory']
    assert info['exported_records'] == 0


def test_missing_partial_and_unassignable_are_gaps(tmp_path):
    gateway = tmp_path / 'gateway'
    gateway.mkdir()
    (gateway / 'turns.jsonl').write_text('{"input":"no timestamp"}\n{"partial":')
    result = run(tmp_path, '--native-root', f'magpie-conversations={gateway}',
                 '--native-root', f'magpie-memory={tmp_path / "missing"}')
    assert result.returncode == 0, result.stderr
    coverage = json.loads(result.stdout)['manifest']['coverage']
    info = coverage['layers']['native']['sources']['native_magpie_conversations']
    assert info['partial_tails_reported'] == 1 and info['changed_file_cutoffs']
    assert info['unassignable_timestamp_count'] == 1
    assert coverage['layers']['native']['sources']['native_magpie_memory']['status'] == 'missing_directory'
    assert len([gap for gap in coverage['gaps'] if 'magpie' in gap]) == 3
