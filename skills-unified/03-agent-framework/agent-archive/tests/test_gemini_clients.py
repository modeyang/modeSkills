import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 2026-10-26 00:00 Asia/Shanghai is the archive window start; the end is +86400s.
START = 1792944000
END = 1793030400


def _varint(value):
    out = b''
    while True:
        byte = value & 0x7f
        value >>= 7
        out += bytes([byte | (0x80 if value else 0)])
        if not value:
            return out


def _field(number, payload):
    key = _varint((number << 3) | (2 if isinstance(payload, bytes) else 0))
    return key + (_varint(len(payload)) + payload if isinstance(payload, bytes)
                  else _varint(payload))


def step_payload(step_type, seconds, **parts):
    body = _field(1, _field(1, seconds) + _field(2, 500000000))
    if 'tool' in parts:
        body += _field(4, _field(2, parts['tool'].encode())
                       + _field(3, parts['arguments'].encode()))
    content = b''
    if 'user' in parts:
        content += _field(19, _field(2, parts['user'].encode()))
    if 'response' in parts:
        content += _field(20, _field(1, parts['response'].encode())
                          + _field(3, parts.get('thinking', '').encode()))
    return _field(1, step_type) + _field(4, 3) + _field(5, body) + content


def antigravity_root(tmp_path, rows, conversation='conv-1', workspace=None):
    root = tmp_path / 'agy'
    conversations = root / 'conversations'
    conversations.mkdir(parents=True)
    with sqlite3.connect(conversations / (conversation + '.db')) as db:
        db.execute('CREATE TABLE steps (idx integer, step_payload blob)')
        for index, payload in enumerate(rows):
            db.execute('INSERT INTO steps VALUES (?, ?)', (index, payload))
    if workspace:
        with sqlite3.connect(root / 'conversation_summaries.db') as db:
            db.execute('CREATE TABLE conversation_summaries (conversation_id, workspace_uris)')
            db.execute('INSERT INTO conversation_summaries VALUES (?, ?)',
                       (conversation, json.dumps([workspace])))
    return root


def run(tmp_path, sources, *extra):
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'scripts'), 'PYTHONDONTWRITEBYTECODE': '1'}
    flags = [part for source, path in sources for part in ('--native-root', f'{source}={path}')]
    return subprocess.run([sys.executable, '-m', 'agent_archive.cli', '--date', '2026-10-26',
                           '--output-dir', str(tmp_path / 'out'), '--json', *flags, *extra],
                          capture_output=True, text=True, env=env)


def test_antigravity_decodes_user_assistant_and_tool_steps(tmp_path):
    root = antigravity_root(tmp_path, [
        step_payload(14, START - 1, user='before'),
        step_payload(14, START, user='prompt Bearer abcdefghijk'),
        step_payload(15, START + 30, response='answer', thinking='deliberating'),
        step_payload(21, START + 60, tool='run_command', arguments='{"CommandLine":"ls"}'),
        step_payload(14, END, user='after'),
    ], workspace='file:///Users/x/opensrc/games')
    result = run(tmp_path, [('agy', root)])
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 3
    entry = next(item for item in manifest['files'] if item['source'] == 'native_agy')
    assert entry['project'] == 'games'
    text = (tmp_path / 'out' / '2026-10-26' / entry['path']).read_text()
    assert 'prompt Bearer [REDACTED]' in text
    assert 'abcdefghijk' not in text
    assert '[thinking]\ndeliberating' in text and '\nanswer' in text
    assert 'run_command' in text and '"CommandLine":"ls"' in text
    assert '\nbefore\n' not in text and '\nafter\n' not in text
    info = manifest['coverage']['layers']['native']['sources']['native_agy']
    assert info['status'] == 'active_mirror'
    assert info['unrecognized_steps'] == 0


def test_antigravity_undecodable_steps_are_reported_as_a_gap(tmp_path):
    root = antigravity_root(tmp_path, [
        b'\xff\xff\xff',                       # truncated protobuf
        _field(1, 99) + _field(5, _field(1, _field(1, START))),  # unknown step, no text
        step_payload(15, START, response='kept'),                # valid
    ])
    result = run(tmp_path, [('agy', root)], '--dry-run')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 1
    info = manifest['coverage']['layers']['native']['sources']['native_agy']
    assert info['unrecognized_steps'] == 2
    assert any('Antigravity steps without decodable text' in gap
               for gap in manifest['coverage']['gaps'])


def test_antigravity_assistant_tool_call_without_text_is_kept(tmp_path):
    payload = (_field(1, 15) + _field(4, 3) + _field(5, _field(1, _field(1, START)))
               + _field(20, _field(7, _field(2, b'generate_image')
                                   + _field(3, b'{"Prompt":"cup"}'))))
    root = antigravity_root(tmp_path, [payload])
    result = run(tmp_path, [('agy', root)])
    assert result.returncode == 0, result.stderr
    entry = next(item for item in json.loads(result.stdout)['manifest']['files']
                 if item['source'] == 'native_agy')
    text = (tmp_path / 'out' / '2026-10-26' / entry['path']).read_text()
    assert 'generate_image' in text and '{"Prompt":"cup"}' in text


def test_antigravity_missing_directory_is_a_gap(tmp_path):
    result = run(tmp_path, [('agy', tmp_path / 'absent')], '--dry-run')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 0
    assert any('Native root unavailable: native_agy' in gap
               for gap in manifest['coverage']['gaps'])


def gemini_store(tmp_path, rows):
    """Minimal Core Data shaped store: Apple epoch seconds and encrypted bodies."""
    store = tmp_path / 'gemini-cache' / 'Gemini' / 'user1' / 'ChatInfo2.store'
    store.parent.mkdir(parents=True)
    apple_epoch = 978307200  # 2001-01-01 UTC
    with sqlite3.connect(store) as db:
        db.execute('CREATE TABLE ZCHATMESSAGESTOREDMODEL (ZCHATUUID text, ZCREATEDTIME real, '
                   'ZENCRYPTEDPROTOBYTES blob)')
        for chat_uuid, seconds in rows:
            db.execute('INSERT INTO ZCHATMESSAGESTOREDMODEL VALUES (?, ?, ?)',
                       (chat_uuid, seconds - apple_epoch, b'\x2e\xba\xfe\xca ciphertext'))
    return store.parents[2]


def test_gemini_app_counts_metadata_and_reports_encryption(tmp_path):
    root = gemini_store(tmp_path, [
        ('chat-a', START - 1), ('chat-a', START), ('chat-b', START + 3600), ('chat-b', END)])
    result = run(tmp_path, [('gemini-app', root)], '--dry-run')
    assert result.returncode == 0, result.stderr
    manifest = json.loads(result.stdout)['manifest']
    assert manifest['summary']['records'] == 0
    info = manifest['coverage']['layers']['native']['sources']['native_gemini_app']
    assert info['messages_in_window'] == 2
    assert info['chats_in_window'] == 2
    assert info['encrypted_message_bodies'] == 4
    assert any('ZENCRYPTEDPROTOBYTES' in gap for gap in manifest['coverage']['gaps'])


def test_gemini_roots_are_defaults_but_not_jsonl_roots():
    sys.path.insert(0, str(ROOT / 'scripts'))
    from agent_archive.gemini_clients import DEFAULT_GEMINI_ROOTS
    from agent_archive.native_adapter import (
        APPROVED_NATIVE_SOURCES,
        DEFAULT_NATIVE_ROOTS,
    )

    assert DEFAULT_GEMINI_ROOTS['agy'] == '~/.gemini/antigravity-cli'
    assert 'gemini-app' in DEFAULT_GEMINI_ROOTS
    assert not set(DEFAULT_GEMINI_ROOTS) & set(DEFAULT_NATIVE_ROOTS)
    assert set(DEFAULT_GEMINI_ROOTS) <= APPROVED_NATIVE_SOURCES
