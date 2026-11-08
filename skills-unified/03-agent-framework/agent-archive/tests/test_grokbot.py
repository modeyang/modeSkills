import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(tmp_path, root, *flags):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'scripts'), 'PYTHONDONTWRITEBYTECODE': '1'}
    return subprocess.run([sys.executable, '-m', 'agent_archive.cli', '--date', '2026-10-26',
                           '--output-dir', str(tmp_path / 'out'), '--native-root', f'grokbot={root}',
                           '--json', *flags], capture_output=True, text=True, env=env)


def test_grokbot_extraction_and_boundaries(tmp_path):
    root = tmp_path / 'native' / 'sand-client-persistence'
    root.mkdir(parents=True)
    entries = [
        {'timestampMs': 1792943999999, 'role': 'user', 'text': 'before'},
        {'timestampMs': 1792944000000, 'role': 'user', 'text': 'prompt Bearer abcdefghijk'},
        {'timestampMs': 1792944001000, 'role': 'assistant', 'text': 'answer',
         'attachments': [{'name': 'photo.png', 'mimeType': 'image/png', 'url': 'ref:photo', 'data': 'BINARY_SECRET'}]},
        {'timestampMs': 1793030399999, 'type': 'scheduled_routine', 'text': 'routine ran'},
        {'timestampMs': 1793030400000, 'role': 'user', 'text': 'after'},
    ]
    (root / 'session.blob').write_text(json.dumps({'value': {'entries': entries}}))
    result = run(tmp_path, root.parent)
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 3
    entry = next(item for item in manifest['files'] if item['source'] == 'grokbot')
    assert entry['layer'] == 'native'
    text = (tmp_path / 'out' / '2026-10-26' / entry['path']).read_text()
    assert all(s in text for s in ('prompt Bearer [REDACTED]', 'answer', 'scheduled_routine', 'routine ran', 'photo.png', 'ref:photo'))
    assert all(s not in text for s in ('BINARY_SECRET', '\nbefore\n', '\nafter\n', 'abcdefghijk'))


def test_bad_blobs_and_unknown_entries_are_gaps(tmp_path):
    root = tmp_path / 'sand-client-persistence'
    root.mkdir()
    (root / 'bad.blob').write_bytes(b'\xffbad')
    (root / 'unknown.blob').write_text('{}')
    (root / 'mixed.blob').write_text(json.dumps({'value': {'entries': [
        {'timestampMs': 1792944000000, 'role': 'user', 'text': 'valid'},
        {'timestampMs': 1792944000000, 'type': 'mystery', 'text': 'unknown'},
        {'role': 'user', 'text': 'no time'},
    ]}}))
    result = run(tmp_path, root, '--dry-run')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 1
    info = manifest['coverage']['layers']['native']['sources']['grokbot']
    assert info['unparseable_blobs'] == 2
    assert info['unknown_entries'] == 1
    assert info['unassignable_timestamp_count'] == 1
    assert any('Grok Bot' in gap for gap in manifest['coverage']['gaps'])
    assert not (tmp_path / 'out').exists()


def test_dst_window_and_unsupported_source(tmp_path):
    root = tmp_path / 'sand-client-persistence'
    root.mkdir()
    (root / 'dst.blob').write_text(json.dumps({'value': {'entries': [
        {'timestampMs': 1793505599999, 'role': 'user', 'text': 'outside'},
        {'timestampMs': 1793505600000, 'role': 'user', 'text': 'start'},
        {'timestampMs': 1793595599999, 'role': 'assistant', 'text': 'end minus one'},
        {'timestampMs': 1793595600000, 'role': 'user', 'text': 'end'},
    ]}}))
    result = run(tmp_path, root, '--date', '2026-11-01', '--timezone', 'America/New_York', '--dry-run')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['records'] == 2
    bad = run(tmp_path, root, '--native-root', 'other=/tmp', '--dry-run')
    assert bad.returncode != 0


def test_unknown_payload_is_not_fabricated(tmp_path):
    root = tmp_path / 'sand-client-persistence'
    root.mkdir()
    (root / 'unknown.blob').write_text(json.dumps({'value': {'entries': [
        {'timestampMs': 1792944000000, 'role': 'user', 'unexpected': 'content'},
    ]}}))
    result = run(tmp_path, root, '--dry-run')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 0
    assert manifest['coverage']['layers']['native']['sources']['grokbot']['unknown_entries'] == 1


def test_grokbot_escaping_blob_is_reported_as_gap(tmp_path):
    root = tmp_path / 'sand-client-persistence'
    root.mkdir()
    outside = tmp_path / 'outside.blob'
    outside.write_text(json.dumps({'value': {'entries': [
        {'timestampMs': 1792944000000, 'role': 'user', 'text': 'outside secret'},
    ]}}))
    (root / 'escape.blob').symlink_to(outside)
    result = run(tmp_path, root)
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 0
    assert manifest['coverage']['layers']['native']['sources']['grokbot']['unparseable_blobs'] == 1
    assert any('Grok Bot' in gap for gap in manifest['coverage']['gaps'])
    assert all('outside secret' not in p.read_text() for p in (tmp_path / 'out').rglob('*') if p.is_file())
