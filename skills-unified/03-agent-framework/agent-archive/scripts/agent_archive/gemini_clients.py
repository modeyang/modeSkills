"""Read the local Gemini-family clients: Antigravity (agy CLI/IDE) and the Gemini macOS app.

Antigravity keeps one SQLite database per conversation whose ``steps`` rows hold
protobuf messages. This module decodes only the fields it recognizes (user text,
assistant text, thinking, tool call) and reports every undecodable step as a
coverage gap, so a format change shows up as a gap instead of silently vanishing.
The Gemini macOS app encrypts message bodies (``ZENCRYPTEDPROTOBYTES``), so only
chat and message metadata is counted and no record is exported.
"""
import contextlib
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .adapter import get_day_utc_bounds

DEFAULT_GEMINI_ROOTS = {
    'agy': '~/.gemini/antigravity-cli',
    'gemini-app': '~/Library/Caches/com.google.GeminiMacOS',
}

ANTIGRAVITY_ROLES = {14: 'user', 15: 'assistant', 101: 'agent_message'}
APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=ZoneInfo('UTC'))


def _varint(buffer, index):
    result = shift = 0
    while True:
        if index >= len(buffer):
            raise ValueError('truncated protobuf varint')
        byte = buffer[index]
        index += 1
        result |= (byte & 0x7f) << shift
        shift += 7
        if not byte & 0x80:
            return result, index


def _fields(buffer):
    """Yield (field_number, int_or_bytes) for one protobuf message."""
    index = 0
    while index < len(buffer):
        key, index = _varint(buffer, index)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, index = _varint(buffer, index)
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value = buffer[index:index + size]
            index += size
            if len(value) != size:
                raise ValueError('truncated protobuf fixed field')
        elif wire == 2:
            size, index = _varint(buffer, index)
            value = buffer[index:index + size]
            index += size
            if len(value) != size:
                raise ValueError('truncated protobuf length-delimited field')
        else:
            raise ValueError(f'unsupported protobuf wire type {wire}')
        yield field, value


def _at(buffer, path):
    """Every value (int or bytes) reachable at a nested field path such as (5, 1, 1)."""
    found = []
    for field, value in _fields(buffer):
        if field != path[0]:
            continue
        if len(path) == 1:
            found.append(value)
        elif isinstance(value, bytes):
            found.extend(_at(value, path[1:]))
    return found


def _text_at(buffer, *path):
    for value in _at(buffer, path):
        if not isinstance(value, bytes):
            continue
        try:
            text = value.decode('utf-8')
        except UnicodeDecodeError:
            continue
        if text.strip():
            return text
    return None


def _int_at(buffer, *path):
    for value in _at(buffer, path):
        if not isinstance(value, bytes):
            return value
    return None


def _step_timestamp(body):
    seconds, nanos = _int_at(body, 1, 1), _int_at(body, 1, 2)
    if seconds is None:
        return None
    try:
        return datetime.fromtimestamp(seconds + (nanos or 0) / 1e9, ZoneInfo('UTC'))
    except (ValueError, OverflowError, OSError):
        return None


def _join(*parts):
    return '\n'.join(part for part in parts if part)


def _tool_call(container, *path):
    """Name and arguments of a tool call stored at container/path/{2,3}."""
    return _join(_text_at(container, *path, 2), _text_at(container, *path, 3))


def parse_step(payload):
    """Return (role, timestamp, text) decoded from one Antigravity step blob.

    The step type and body sit at payload fields 1 and 5; user, assistant and
    subagent content sit beside them at payload fields 19, 20 and 114.
    """
    step_type = _int_at(payload, 1)
    bodies = [value for value in _at(payload, (5,)) if isinstance(value, bytes)]
    if step_type is None or not bodies:
        return None, None, None
    body = bodies[0]
    if step_type == 14:
        text = _text_at(payload, 19, 2)
    elif step_type == 15:
        thinking, response = _text_at(payload, 20, 3), _text_at(payload, 20, 1)
        text = _join(f'[thinking]\n{thinking}' if thinking else None, response,
                     _tool_call(payload, 20, 7))
    elif step_type == 101:
        text = _text_at(payload, 114, 2, 10, 1)
    else:
        text = _tool_call(body, 4)
    return ANTIGRAVITY_ROLES.get(step_type, 'tool'), _step_timestamp(body), text or None


def _new_info(root):
    return {
        'status': 'active_mirror' if root.is_dir() else 'missing_directory',
        'root_path': str(root), 'files_scanned': 0, 'raw_records_found': 0,
        'exported_records': 0, 'conversations': 0, 'partial_tails_reported': 0,
        'files_grew_during_read': 0, 'unassignable_timestamp_count': 0,
        'non_object_records': 0, 'changed_file_cutoffs': [],
        'fallback_timestamp_count': 0,
    }


def _connect(path):
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=10)
    connection.execute('PRAGMA query_only=ON')
    return connection


class AntigravityAdapter:
    """Read Antigravity conversation databases under one data directory."""

    def __init__(self, root):
        root = Path(root).expanduser().resolve()
        self.root = root
        self.conversations = root if root.name == 'conversations' else root / 'conversations'

    def _projects(self):
        """Map conversation id to a workspace folder name; summaries are optional."""
        summaries = self.root / 'conversation_summaries.db'
        if not summaries.is_file():
            return {}
        try:
            with contextlib.closing(_connect(summaries)) as connection:
                rows = connection.execute(
                    'SELECT conversation_id, workspace_uris FROM conversation_summaries'
                ).fetchall()
        except sqlite3.Error:
            return {}
        projects = {}
        for conversation_id, uris in rows:
            try:
                first = json.loads(uris or '[]')[0]
            except (ValueError, IndexError, TypeError):
                continue
            if isinstance(first, str) and first.startswith('file://'):
                projects[conversation_id] = Path(first[7:]).name
        return projects

    def snapshot_day_evidence(self, target_date, tz):
        start, end = get_day_utc_bounds(target_date, tz)
        info = _new_info(self.root)
        info['unrecognized_steps'] = 0
        info['unreadable_conversations'] = 0
        records = []
        if not self.conversations.is_dir():
            return {'records': records, 'coverage_by_root': {'native_agy': info}}
        projects = self._projects()
        for path in sorted(self.conversations.glob('*.db')):
            info['files_scanned'] += 1
            conversation = path.stem
            try:
                with contextlib.closing(_connect(path)) as connection:
                    rows = connection.execute(
                        'SELECT idx, step_payload FROM steps ORDER BY idx').fetchall()
            except sqlite3.Error:
                info['unreadable_conversations'] += 1
                continue
            for idx, payload in rows:
                if not isinstance(payload, bytes):
                    info['unrecognized_steps'] += 1
                    continue
                try:
                    role, timestamp, text = parse_step(payload)
                except ValueError:
                    info['unrecognized_steps'] += 1
                    continue
                if role is None or not text:
                    info['unrecognized_steps'] += 1
                    continue
                if timestamp is None:
                    info['unassignable_timestamp_count'] += 1
                    continue
                if not start <= timestamp < end:
                    continue
                content_hash = hashlib.sha256(payload).hexdigest()
                path_hash = hashlib.sha256(conversation.encode()).hexdigest()
                records.append({
                    'evidence_id': f'native:agy:{path_hash}:{idx}:{content_hash}',
                    'source_id': 'native_agy', 'conversation_id': conversation,
                    'project': projects.get(conversation, ''), 'role': role,
                    'created_at': timestamp.isoformat(), 'imported_at': None,
                    'timestamp': timestamp, 'fallback_used': False,
                    'bounded_local_date': None, 'verbatim': text, 'revision': content_hash,
                    'source_ordinal': str(idx), 'origin_file': str(path),
                    'line_number': idx, 'content_sha256': content_hash,
                    'cwd': None, 'layer': 'native',
                })
                info['raw_records_found'] += 1
        info['exported_records'] = len(records)
        info['conversations'] = len({record['conversation_id'] for record in records})
        return {'records': records, 'coverage_by_root': {'native_agy': info}}


class GeminiAppAdapter:
    """Count Gemini macOS app chats; message bodies are encrypted at rest."""

    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()

    def _stores(self):
        if self.root.name == 'ChatInfo2.store':
            return [self.root] if self.root.is_file() else []
        return sorted(self.root.glob('Gemini/*/ChatInfo2.store'))

    def snapshot_day_evidence(self, target_date, tz):
        start, end = get_day_utc_bounds(target_date, tz)
        info = _new_info(self.root)
        info.update({'chats_in_window': 0, 'messages_in_window': 0,
                     'encrypted_message_bodies': 0, 'unreadable_stores': 0})
        for store in self._stores():
            info['files_scanned'] += 1
            try:
                with contextlib.closing(_connect(store)) as connection:
                    rows = connection.execute(
                        'SELECT ZCHATUUID, ZCREATEDTIME, ZENCRYPTEDPROTOBYTES '
                        'FROM ZCHATMESSAGESTOREDMODEL').fetchall()
            except sqlite3.Error:
                info['unreadable_stores'] += 1
                continue
            chats = set()
            for chat_uuid, created, body in rows:
                if body:
                    info['encrypted_message_bodies'] += 1
                if created is None:
                    info['unassignable_timestamp_count'] += 1
                    continue
                try:
                    timestamp = APPLE_EPOCH + timedelta(seconds=float(created))
                except (ValueError, OverflowError, OSError):
                    info['unassignable_timestamp_count'] += 1
                    continue
                if start <= timestamp < end:
                    info['messages_in_window'] += 1
                    chats.add(chat_uuid)
            info['chats_in_window'] += len(chats)
        info['status'] = 'active_mirror' if info['files_scanned'] else (
            'active_mirror' if self.root.is_dir() else 'missing_directory')
        return {'records': [], 'coverage_by_root': {'native_gemini_app': info}}
