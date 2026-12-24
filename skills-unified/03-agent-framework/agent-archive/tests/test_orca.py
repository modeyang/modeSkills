import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def _write_jsonl(path, rows, trailing_newline=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = '\n'.join(json.dumps(row, ensure_ascii=False) for row in rows)
    if trailing_newline and rows:
        text += '\n'
    path.write_text(text, encoding='utf-8')


def _make_transcript(root, hash_name, conv_id, compact_rows, full_rows=None, trailing_newline=True):
    log_dir = root / hash_name / 'brain' / conv_id / '.system_generated' / 'logs'
    tpath = log_dir / 'transcript.jsonl'
    _write_jsonl(tpath, compact_rows, trailing_newline=trailing_newline)
    if full_rows is not None:
        _write_jsonl(log_dir / 'transcript_full.jsonl', full_rows)
    return tpath


def _make_summaries(root, hash_name, rows):
    db_path = root / hash_name / 'conversation_summaries.db'
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            'CREATE TABLE conversation_summaries ('
            'conversation_id text, title text, workspace_uris text, '
            'agent_name text, parent_conversation_id text)'
        )
        conn.executemany(
            'INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)',
            rows,
        )
    return db_path


def _make_domain_db(orca_parent, records):
    db_path = orca_parent / 'agent-session-domain.db'
    with sqlite3.connect(db_path) as conn:
        conn.execute('CREATE TABLE agent_session_records (session_id text, record_json text)')
        conn.executemany(
            'INSERT INTO agent_session_records VALUES (?, ?)',
            [(sid, json.dumps(rec, ensure_ascii=False)) for sid, rec in records],
        )
    return db_path


def _make_bot_items_db(orca_parent, items):
    db_path = orca_parent / 'bot-items.sqlite'
    with sqlite3.connect(db_path) as conn:
        conn.execute('CREATE TABLE items (owner_bot_id text, chat_id text)')
        conn.executemany('INSERT INTO items VALUES (?, ?)', items)
    return db_path


def _run_cli(out_dir, orca_root, *extra, target_date='2026-12-23'):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'scripts'), 'PYTHONDONTWRITEBYTECODE': '1'}
    return subprocess.run(
        [
            sys.executable, '-m', 'agent_archive.cli',
            '--date', target_date,
            '--timezone', 'Asia/Shanghai',
            '--output-dir', str(out_dir),
            '--native-root', f'orca={orca_root}',
            '--json',
            *extra,
        ],
        capture_output=True, text=True, env=env,
    )


def test_orca_window_boundaries_full_restore_and_redaction(tmp_path):
    orca_root = tmp_path / 'orca' / 'agy-sessions'
    # 2026-12-23 00:00:00+08:00 == 2026-12-22T16:00:00Z
    # 2026-12-24 00:00:00+08:00 == 2026-12-23T16:00:00Z
    compact = [
        {'step_index': 0, 'type': 'USER_INPUT', 'source': 'USER_EXPLICIT', 'status': 'DONE',
         'created_at': '2026-12-22T15:59:59Z', 'content': 'before-window'},
        {'step_index': 1, 'type': 'USER_INPUT', 'source': 'USER_EXPLICIT', 'status': 'DONE',
         'created_at': '2026-12-22T16:00:00Z', 'content': 'start Bearer secretToken123456'},
        {'step_index': 2, 'type': 'PLANNER_RESPONSE', 'source': 'MODEL', 'status': 'DONE',
         'created_at': '2026-12-23T01:00:00Z', 'model': 'synthetic-model',
         'input_tokens': 10, 'output_tokens': 20, 'cache_read_tokens': 5,
         'thinking': 'short...', 'tool_calls': [{'name': 'read_file', 'args': {'token': 'sk-truncated0000'}}],
         'truncated_fields': ['thinking', 'tool_calls']},
        {'step_index': 3, 'type': 'GENERIC', 'source': 'MODEL', 'status': 'DONE',
         'created_at': '2026-12-23T02:00:00Z', 'content': 'compact-out', 'exit_code': 0,
         'media': [
             {'mime_type': 'image/png', 'uri': 'file:///tmp/demo.png'},
             {'mime_type': 'image/png', 'uri': 'data:image/png;base64,AAAA'},
         ],
         'truncated_fields': ['content']},
        {'step_index': 4, 'type': 'USER_INPUT', 'source': 'USER_EXPLICIT', 'status': 'DONE',
         'created_at': '2026-12-23T16:00:00Z', 'content': 'after-window'},
    ]
    full = [
        compact[0],
        compact[1],
        {**{k: v for k, v in compact[2].items() if k != 'truncated_fields'},
         'thinking': 'full synthetic thinking text',
         'tool_calls': [{'name': 'read_file', 'args': {'path': '/x', 'api_key': 'sk-realSecretValue999'}}]},
        {**{k: v for k, v in compact[3].items() if k != 'truncated_fields'},
         'content': 'full synthetic tool output payload'},
        compact[4],
    ]
    _make_transcript(orca_root, 'hash1', 'conv-main', compact, full)
    _make_summaries(orca_root, 'hash1', [
        ('conv-main', 'Fallback Summary Title', json.dumps(['file:///Users/dev/demo-repo']), '', ''),
    ])
    dom_db = _make_domain_db(orca_root.parent, [
        ('sess-1', {
            'sessionId': 'sess-1',
            'conversationName': 'Custom Title sk-titleSecret999',
            'providerHandleChain': [{'handle': {'agent': 'antigravity', 'nativeId': 'conv-main'}}],
        }),
    ])
    bi_db = _make_bot_items_db(orca_root.parent, [('bot-uuid-1', 'sess-1')])

    # Snapshot DB hashes to prove read-only access leaves them byte-identical.
    dom_sha = hashlib.sha256(dom_db.read_bytes()).hexdigest()
    bi_sha = hashlib.sha256(bi_db.read_bytes()).hexdigest()

    out_dir = tmp_path / 'out'
    res = _run_cli(out_dir, orca_root)
    assert res.returncode == 0, res.stderr
    payload = json.loads(res.stdout)
    manifest = payload['manifest']
    assert manifest['summary']['records'] == 3
    assert manifest['summary']['sessions'] == 1

    info = manifest['coverage']['layers']['native']['sources']['native_orca']
    assert info['status'] == 'active_mirror'
    assert info['exported_records'] == 3
    assert info['conversations'] == 1
    assert info['truncated_fields_restored'] == 3
    assert info['truncated_fields_unrecovered'] == 0
    assert info['conversations_with_title'] == 1
    assert info['conversations_with_bot'] == 1

    entry = next(f for f in manifest['files'] if f['source'] == 'native_orca')
    assert entry['project'] == 'demo-repo'
    assert entry['bot_id'] == 'bot-uuid-1'
    assert entry['bot'] is None  # non-default root does not read production ~/.orca/bots
    assert 'sk-titleSecret999' not in entry['session_title']
    assert 'sk-[REDACTED]' in entry['session_title']

    text = (out_dir / '2026-12-23' / entry['path']).read_text(encoding='utf-8')
    assert 'session_title: "Custom Title sk-[REDACTED]"' in text
    assert 'bot: null' in text
    assert 'bot_id: "bot-uuid-1"' in text
    assert 'before-window' not in text and 'after-window' not in text
    assert 'secretToken123456' not in text and 'Bearer [REDACTED]' in text
    assert 'full synthetic thinking text' in text
    assert 'sk-realSecretValue999' not in text
    assert 'full synthetic tool output payload' in text
    assert 'file:///tmp/demo.png' in text
    assert 'data:image/png;base64' not in text

    # Checksum verification passes offline.
    ver = _run_cli(out_dir, orca_root, '--verify-checksums')
    assert ver.returncode == 0, ver.stderr
    assert json.loads(ver.stdout)['verified'] is True

    # Idempotent rerun produces identical session file checksum.
    res2 = _run_cli(out_dir, orca_root)
    assert res2.returncode == 0, res2.stderr
    entry2 = next(f for f in json.loads(res2.stdout)['manifest']['files'] if f['source'] == 'native_orca')
    assert entry2['checksum'] == entry['checksum']

    assert hashlib.sha256(dom_db.read_bytes()).hexdigest() == dom_sha
    assert hashlib.sha256(bi_db.read_bytes()).hexdigest() == bi_sha


def test_orca_metadata_inheritance_ambiguous_bot_and_null_defaults(tmp_path):
    from agent_archive.orca_adapter import OrcaAgyAdapter
    from datetime import date
    from zoneinfo import ZoneInfo

    orca_root = tmp_path / 'orca' / 'agy-sessions'
    bots_dir = tmp_path / 'bots'
    (bots_dir / 'master').mkdir(parents=True)
    (bots_dir / 'master' / 'bot.json').write_text(
        json.dumps({'id': 'bot-1', 'name': 'master'}), encoding='utf-8'
    )

    row = {'step_index': 0, 'type': 'USER_INPUT', 'source': 'USER_EXPLICIT', 'status': 'DONE',
           'created_at': '2026-12-23T03:00:00Z', 'content': 'synthetic ping'}
    _make_transcript(orca_root, 'h1', 'parent-conv', [row])
    _make_transcript(orca_root, 'h1', 'child-conv', [row])
    _make_transcript(orca_root, 'h2', 'ambig-conv', [row])
    _make_transcript(orca_root, 'h3', 'orphan-conv', [row])

    _make_summaries(orca_root, 'h1', [
        ('parent-conv', 'Parent Title', json.dumps(['file:///Users/dev/proj-a']), '', ''),
        ('child-conv', '', json.dumps(['file:///Users/dev/proj-a']), 'research', 'parent-conv'),
    ])
    _make_domain_db(orca_root.parent, [
        ('s-parent', {'providerHandleChain': [{'handle': {'nativeId': 'parent-conv'}}]}),
        ('s-ambig', {'providerHandleChain': [{'handle': {'nativeId': 'ambig-conv'}}]}),
    ])
    _make_bot_items_db(orca_root.parent, [
        ('bot-1', 's-parent'),
        ('bot-1', 's-ambig'),
        ('bot-2', 's-ambig'),
    ])

    result = OrcaAgyAdapter(orca_root, bots_dir=bots_dir).snapshot_day_evidence(
        date(2026, 12, 23), ZoneInfo('Asia/Shanghai')
    )
    by_conv = {r['conversation_id']: r['session_header'] for r in result['records']}

    assert by_conv['parent-conv']['bot'] == 'master'
    assert by_conv['parent-conv']['bot_id'] == 'bot-1'
    assert by_conv['parent-conv']['session_title'] == 'Parent Title'

    assert by_conv['child-conv']['bot'] == 'master'
    assert by_conv['child-conv']['bot_id'] == 'bot-1'
    assert by_conv['child-conv']['session_title'] is None
    assert by_conv['child-conv']['agent_name'] == 'research'
    assert by_conv['child-conv']['parent_conversation_id'] == 'parent-conv'

    # Ambiguous chat_id mapped to two bots must not guess.
    assert by_conv['ambig-conv']['bot'] is None
    assert by_conv['ambig-conv']['bot_id'] is None

    # No summary/domain/bot metadata -> all nulls.
    assert by_conv['orphan-conv']['bot'] is None
    assert by_conv['orphan-conv']['bot_id'] is None
    assert by_conv['orphan-conv']['session_title'] is None


def test_orca_missing_timestamps_unrecovered_truncation_and_partial_tail(tmp_path):
    orca_root = tmp_path / 'agy-sessions'
    rows = [
        {'step_index': 0, 'type': 'USER_INPUT', 'content': 'no-timestamp'},
        {'step_index': 1, 'type': 'USER_INPUT', 'created_at': '2026-12-23T10:00:00', 'content': 'naive-ts'},
        {'step_index': 2, 'type': 'GENERIC', 'created_at': '2026-12-23T04:00:00Z',
         'content': 'compact-only', 'truncated_fields': ['content']},
        {'step_index': 3, 'type': 'GENERIC', 'created_at': '2026-12-23T05:00:00Z',
         'content': 'mismatched-full', 'truncated_fields': ['content']},
    ]
    full_rows = [
        rows[0],
        rows[1],
        # line 3 missing content match because step_index mismatch
        {'step_index': 99, 'type': 'GENERIC', 'created_at': '2026-12-23T04:00:00Z', 'content': 'wrong'},
        {'step_index': 3, 'type': 'GENERIC', 'created_at': '2026-12-23T05:00:00Z',
         'content': 'still-trunc', 'truncated_fields': ['content']},
    ]
    tpath = _make_transcript(orca_root, 'h1', 'c1', rows, full_rows)
    with tpath.open('a', encoding='utf-8') as fh:
        fh.write('{"step_index": 4, "created_at": "2026-12-23T06:00:00Z"')  # partial tail

    res = _run_cli(tmp_path / 'out', orca_root, '--dry-run')
    assert res.returncode == 0, res.stderr
    manifest = json.loads(res.stdout)['manifest']
    info = manifest['coverage']['layers']['native']['sources']['native_orca']
    assert info['exported_records'] == 2
    assert info['unassignable_timestamp_count'] == 2
    assert info['truncated_fields_unrecovered'] == 2
    assert info['partial_tails_reported'] == 1
    assert any('unassignable timestamps' in g for g in manifest['coverage']['gaps'])
    assert any('truncated_fields could not be restored' in g for g in manifest['coverage']['gaps'])
    assert any('partial tails' in g for g in manifest['coverage']['gaps'])


def test_orca_missing_root_malformed_jsonl_and_symlink_escape(tmp_path):
    # Missing directory -> gap
    res = _run_cli(tmp_path / 'out', tmp_path / 'absent', '--dry-run')
    assert res.returncode == 0, res.stderr
    manifest = json.loads(res.stdout)['manifest']
    assert any('Native root unavailable: native_orca' in g for g in manifest['coverage']['gaps'])

    # Malformed JSONL -> nonzero
    bad_root = tmp_path / 'bad'
    bad_log = bad_root / 'h1' / 'brain' / 'c1' / '.system_generated' / 'logs' / 'transcript.jsonl'
    bad_log.parent.mkdir(parents=True)
    bad_log.write_text('{not valid json\n', encoding='utf-8')
    res_bad = _run_cli(tmp_path / 'out2', bad_root, '--dry-run')
    assert res_bad.returncode != 0

    # Escaping symlink -> nonzero
    outside = tmp_path / 'outside.jsonl'
    outside.write_text('{"created_at":"2026-12-23T01:00:00Z","content":"secret"}\n', encoding='utf-8')
    sym_root = tmp_path / 'sym'
    sym_log = sym_root / 'h1' / 'brain' / 'c1' / '.system_generated' / 'logs' / 'transcript.jsonl'
    sym_log.parent.mkdir(parents=True)
    sym_log.symlink_to(outside)
    res_sym = _run_cli(tmp_path / 'out3', sym_root, '--dry-run')
    assert res_sym.returncode != 0

    # Sibling runtime symlinks outside brain/ and under scratch/ are ignored safely.
    sib_root = tmp_path / 'sib'
    external_dir = tmp_path / 'external_skills'
    external_dir.mkdir()
    _make_transcript(sib_root, 'h1', 'c1', [
        {'step_index': 0, 'type': 'USER_INPUT', 'created_at': '2026-12-23T01:00:00Z', 'content': 'ok'},
    ])
    (sib_root / 'h1' / 'skills').symlink_to(external_dir)
    scratch_dir = sib_root / 'h1' / 'brain' / 'c1' / 'scratch'
    scratch_dir.mkdir(parents=True)
    (scratch_dir / 'external_socket').symlink_to(outside)
    res_sib = _run_cli(tmp_path / 'out4', sib_root, '--dry-run')
    assert res_sib.returncode == 0, res_sib.stderr
    assert json.loads(res_sib.stdout)['manifest']['summary']['records'] == 1


def test_orca_source_registration():
    from agent_archive.native_adapter import APPROVED_NATIVE_SOURCES, DEFAULT_NATIVE_ROOTS
    from agent_archive.orca_adapter import DEFAULT_ORCA_ROOT

    assert 'orca' in APPROVED_NATIVE_SOURCES
    assert 'orca' not in DEFAULT_NATIVE_ROOTS
    assert DEFAULT_ORCA_ROOT == '~/Library/Application Support/orca/agy-sessions'
