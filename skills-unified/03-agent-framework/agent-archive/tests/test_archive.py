import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from scripts.agent_archive import native_adapter

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def database(tmp_path):
    path = tmp_path / 'fixture.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript('''
            CREATE TABLE source_grants (user_id TEXT, source_id TEXT, revoked_at TEXT);
            CREATE TABLE evidence (evidence_id TEXT, source_id TEXT, user_id TEXT,
                workspace TEXT, project TEXT, conversation_id TEXT, role TEXT,
                created_at TEXT, imported_at TEXT, verbatim TEXT, revision INTEGER,
                source_ordinal TEXT, content_kind TEXT, content_hash TEXT);
            INSERT INTO source_grants VALUES ('u', 'pi', NULL),
                ('u', 'revoked', NULL), ('other', 'revoked', '2026-01-01');
        ''')
        rows = [
            ('before', 'pi', '2026-10-25T15:59:59.999Z', 'before'),
            ('start', 'pi', '2026-10-25T16:00:00Z', 'Bearer abcdefghijk ```'),
            ('inside', 'pi', '2026-10-26T15:59:59.999Z', 'inside'),
            ('end', 'pi', '2026-10-26T16:00:00Z', 'end'),
            ('secret', 'revoked', '2026-10-26T01:00:00Z', 'excluded'),
        ]
        for eid, source, timestamp, text in rows:
            db.execute('INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (eid, source, 'u', None, 'quoted "project"', '../../session',
                        'user', timestamp, timestamp, text, 1, eid, 'text', 'hash'))
    return path


def invoke(tmp_path, database, *flags):
    env = os.environ.copy()
    env['PYTHONPATH'] = str(ROOT / 'scripts')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    command = [sys.executable, '-m', 'agent_archive.cli', '--date', '2026-10-26',
               '--output-dir', str(tmp_path / 'out')]
    if database is not None:
        command.extend(('--memhub-db', str(database)))
    if '--native-root' not in flags:
        command.extend(native_flags(native_roots(tmp_path / 'native-fixtures')))
    return subprocess.run([*command, *flags], capture_output=True, text=True, env=env)


def test_end_to_end(database, tmp_path):
    before = database.read_bytes()
    result = invoke(tmp_path, database, '--json')
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary['records'] == 2
    root = tmp_path / 'out' / '2026-10-26'
    manifest = json.loads((root / 'manifest.json').read_text())
    assert any('revoked' in gap for gap in manifest['coverage']['gaps'])
    assert manifest['coverage']['layers']['memhub']['sources']['revoked']['status'] == 'revoked_grant_excluded'
    assert len(manifest['files']) == 2
    for entry in manifest['files']:
        file = root / entry['path']
        assert file.resolve().is_relative_to(root.resolve())
        assert entry['checksum'] == 'sha256:' + hashlib.sha256(file.read_bytes()).hexdigest()
    text = next((root / entry['path']).read_text() for entry in manifest['files'] if entry['path'] != 'index.md')
    assert '\ninside\n' in text and 'evidence_id: `before`' not in text and 'evidence_id: `secret`' not in text
    assert 'abcdefghijk' not in text and '````\nBearer [REDACTED] ```\n````' in text
    assert 'project: "quoted \\"project\\""' in text
    assert database.read_bytes() == before


def test_dry_run_has_no_writes(database, tmp_path):
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    result = invoke(tmp_path, database, '--dry-run', '--json')
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['records'] == 2
    assert not (tmp_path / 'out').exists()
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()} == before


def test_fatal_error(database, tmp_path):
    result = invoke(tmp_path, tmp_path / 'missing.sqlite', '--json')
    assert result.returncode != 0
    assert not (tmp_path / 'out').exists()


def test_human_summary(database, tmp_path):
    result = invoke(tmp_path, database, '--dry-run')
    assert result.returncode == 0
    assert 'pi' in result.stdout and '2' in result.stdout


def test_fallback_timestamp_and_invalid_timezone(database, tmp_path):
    with sqlite3.connect(database) as db:
        db.execute("UPDATE evidence SET created_at = NULL WHERE evidence_id = 'start'")
    result = invoke(tmp_path, database, '--dry-run', '--json')
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)['manifest']['coverage']['layers']['memhub']['sources']['pi']
    assert info['fallback_timestamp_count'] == 1
    assert invoke(tmp_path, database, '--timezone', 'Invalid/Zone').returncode != 0


def test_source_name_collision_does_not_overwrite(database, tmp_path):
    with sqlite3.connect(database) as db:
        db.execute("INSERT INTO source_grants VALUES ('u', 'p/i', NULL)")
        db.execute("INSERT INTO source_grants VALUES ('u', 'p_i', NULL)")
        for source in ('p/i', 'p_i'):
            db.execute('INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (source, source, 'u', None, '', 'same', 'user', '2026-10-26T01:00:00Z',
                        None, source, 1, '1', 'text', 'hash'))
    result = invoke(tmp_path, database, '--json')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    entries = [entry for entry in manifest['files'] if entry['source'] in ('p/i', 'p_i')]
    assert len(entries) == 2 and entries[0]['path'] != entries[1]['path']
    root = tmp_path / 'out' / '2026-10-26'
    assert all((root / entry['path']).is_file() for entry in entries)


def native_roots(tmp_path, sources=('pi', 'codex', 'workbuddy')):
    roots = {source: tmp_path / source for source in sources}
    for root in roots.values():
        root.mkdir(parents=True, exist_ok=True)
    return roots


def native_flags(roots):
    return [flag for source, root in roots.items() for flag in ('--native-root', f'{source}={root}')]


def test_native_sources_merge_with_memhub_and_keep_provenance(database, tmp_path):
    roots = native_roots(tmp_path)
    pi_line = json.dumps({
        'timestamp': '2026-10-25T16:00:00Z', 'session_id': '../../session',
        'cwd': '/fixture/pi-project', 'message': {'role': 'user', 'content': 'native pi'},
    }, ensure_ascii=False).encode() + b'\n'
    (roots['pi'] / 'pi.jsonl').write_bytes(
        json.dumps({'timestamp': '2026-10-25T15:59:59Z', 'message': {'content': 'before'}}).encode()
        + b'\n' + pi_line
    )
    (roots['codex'] / 'codex.jsonl').write_text(json.dumps({
        'payload': {'timestamp': '2026-10-26T00:00:00Z', 'cwd': '/fixture/codex-project'},
        'sessionId': 'codex-session', 'message': {'role': 'assistant', 'content': 'native codex'},
    }) + '\n')
    (roots['workbuddy'] / 'workbuddy.jsonl').write_text(json.dumps({
        'created_at': '2026-10-26T01:00:00Z', 'sessionId': 'wb-session',
        'type': 'assistant', 'message': {'role': 'assistant', 'content': 'native workbuddy'},
    }) + '\n')

    result = invoke(tmp_path, database, '--json', *native_flags(roots))
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    manifest = summary['manifest']
    assert summary['records'] == 5  # two MemHub records plus one from each native source
    assert manifest['summary']['by_source']['pi'] == 2
    assert manifest['summary']['by_source']['native_pi'] == 1
    coverage = manifest['coverage']['layers']['native_jsonl']['sources']
    assert {name: info['exported_records'] for name, info in coverage.items()} == {
        'native_pi': 1, 'native_codex': 1, 'native_workbuddy': 1,
    }
    assert len(manifest['files']) == 5  # four sessions and index; same conversation is not deduplicated
    native_file = next(entry for entry in manifest['files'] if entry['source'] == 'native_pi')
    text = (tmp_path / 'out' / '2026-10-26' / native_file['path']).read_text()
    assert 'native pi' in text and '"content": "before"' not in text
    assert f'origin_file: `{roots["pi"] / "pi.jsonl"}:2`' in text
    assert f'content_sha256: `{hashlib.sha256(pi_line).hexdigest()}`' in text
    assert '"session_id": "../../session"' in text
    index = (tmp_path / 'out' / '2026-10-26' / 'index.md').read_text()
    session_sources = [line.split('|')[1].split(' ·')[0] for line in index.splitlines()
                       if line.startswith('- [[')]
    assert session_sources == ['native_pi', 'pi', 'native_codex', 'native_workbuddy']


def test_partial_native_tail_is_skipped_and_reported(tmp_path):
    roots = native_roots(tmp_path, ('pi',))
    valid = json.dumps({'timestamp': '2026-10-26T01:00:00Z', 'sessionId': 's'}).encode() + b'\n'
    (roots['pi'] / 'active.jsonl').write_bytes(valid + b'{"timestamp":')
    result = invoke(tmp_path, None, '--dry-run', '--json', *native_flags(roots))
    assert result.returncode == 0, result.stderr
    info = json.loads(result.stdout)['manifest']['coverage']['layers']['native_jsonl']['sources']['native_pi']
    assert info['exported_records'] == 1
    assert info['partial_tails_reported'] == 1
    assert info['changed_file_cutoffs'][0]['bytes'] == len(valid) + len(b'{"timestamp":')
    assert info['changed_file_cutoffs'][0]['partial_tail'] is True


def test_native_growth_reports_initial_byte_cutoff(tmp_path, monkeypatch):
    roots = native_roots(tmp_path, ('pi',))
    path = roots['pi'] / 'active.jsonl'
    initial = json.dumps({'timestamp': '2026-10-26T01:00:00Z', 'sessionId': 's'}).encode() + b'\n'
    appended = json.dumps({'timestamp': '2026-10-26T02:00:00Z', 'sessionId': 's'}).encode() + b'\n'
    path.write_bytes(initial)
    real_fstat = native_adapter.os.fstat
    calls = 0

    def fstat(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            with path.open('ab') as output:
                output.write(appended)
        return real_fstat(fd)

    monkeypatch.setattr(native_adapter, 'os', SimpleNamespace(fstat=fstat, walk=os.walk))
    snapshot = native_adapter.NativeJsonlAdapter(roots).snapshot_day_evidence(
        date(2026, 10, 26), ZoneInfo('UTC'))
    info = snapshot['coverage_by_root']['native_pi']
    assert len(snapshot['records']) == 1
    assert info['files_grew_during_read'] == 1
    cutoff = info['changed_file_cutoffs'][0]
    assert cutoff['bytes'] == len(initial)
    assert cutoff['grew_during_read'] is True


@pytest.mark.parametrize('directory_link', [False, True])
def test_native_symlink_escape_is_rejected(tmp_path, directory_link):
    roots = native_roots(tmp_path, ('pi',))
    outside = tmp_path / ('outside' if directory_link else 'outside.jsonl')
    if directory_link:
        outside.mkdir()
        (outside / 'session.jsonl').write_text('{}\n')
    else:
        outside.write_text('{}\n')
    link = roots['pi'] / ('escape' if directory_link else 'escape.jsonl')
    link.symlink_to(outside, target_is_directory=directory_link)
    result = invoke(tmp_path, None, '--dry-run', '--json', *native_flags(roots))
    assert result.returncode != 0
    assert 'symlink escapes approved root' in result.stderr


@pytest.mark.parametrize('value, message', [
    ('qoder=/tmp/qoder', 'Unapproved native source name'),
    ('grokbot=/tmp/grokbot', 'Unapproved native source name'),
    ('pi', 'must be SOURCE=PATH'),
    ('pi=', 'must include a non-empty PATH'),
])
def test_native_root_cli_rejects_invalid_values(tmp_path, value, message):
    result = invoke(tmp_path, None, '--dry-run', '--native-root', value)
    assert result.returncode != 0
    assert message in result.stderr
