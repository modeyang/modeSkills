"""Read Orca-managed Antigravity (agy) transcript logs without modifying source files.

Layout under ``~/Library/Application Support/orca/agy-sessions``:
``<hash>/brain/<conversation-id>/.system_generated/logs/transcript.jsonl``
with a matching ``transcript_full.jsonl`` in the same directory for lines that
carry ``truncated_fields``. Optional read-only metadata is enriched from:
- ``<hash>/conversation_summaries.db`` (title, workspace_uris, agent_name, parent_conversation_id)
- ``<root.parent>/agent-session-domain.db`` (``agent_session_records`` only; never ``journal_items``)
- ``<root.parent>/bot-items.sqlite`` (``items`` table ``chat_id -> owner_bot_id``)
- ``~/.orca/bots/*/bot.json`` (only when scanning the default Orca root, mapping ``id -> name``)
"""
import contextlib
import hashlib
import json
import os
import sqlite3
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from .adapter import get_day_utc_bounds, parse_iso_utc

DEFAULT_ORCA_ROOT = '~/Library/Application Support/orca/agy-sessions'
DEFAULT_ORCA_BOTS_DIR = '~/.orca/bots'

ORCA_ROLE_MAP = {
    'USER_INPUT': 'user',
    'PLANNER_RESPONSE': 'assistant',
    'SYSTEM_MESSAGE': 'system',
    'CHECKPOINT': 'checkpoint',
    'ERROR_MESSAGE': 'error',
    'GENERIC': 'tool',
}


def _new_info(root):
    return {
        'status': 'active_mirror' if root.is_dir() else 'missing_directory',
        'root_path': str(root),
        'files_scanned': 0,
        'raw_records_found': 0,
        'exported_records': 0,
        'conversations': 0,
        'partial_tails_reported': 0,
        'files_grew_during_read': 0,
        'unassignable_timestamp_count': 0,
        'non_object_records': 0,
        'changed_file_cutoffs': [],
        'fallback_timestamp_count': 0,
        'truncated_fields_restored': 0,
        'truncated_fields_unrecovered': 0,
        'conversations_with_title': 0,
        'conversations_with_bot': 0,
    }


def _connect_ro(path):
    conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=10)
    conn.execute('PRAGMA query_only=ON')
    return conn


def _check_safe(path, root):
    if path.is_symlink() and not path.resolve().is_relative_to(root):
        raise ValueError('Native source symlink escapes approved root')


def _transcript_files(root):
    """Locate ``<hash>/brain/<cid>/.system_generated/logs/transcript.jsonl`` safely.

    Checks only the transcript path hierarchy so unrelated runtime or scratch
    symlinks (e.g. ``skills/``, ``scratch/chrome-profile/SingletonSocket``) are
    ignored while any escaping symlink along the transcript path still fails.
    """
    brain_dirs = []
    if root.name == 'brain':
        brain_dirs.append(root)
    else:
        direct_brain = root / 'brain'
        _check_safe(direct_brain, root)
        if direct_brain.is_dir() and not direct_brain.is_symlink():
            brain_dirs.append(direct_brain)
        for entry in sorted(root.iterdir()):
            if entry.is_symlink() or not entry.is_dir() or entry.name == 'brain':
                continue
            candidate = entry / 'brain'
            _check_safe(candidate, root)
            if candidate.is_dir() and not candidate.is_symlink():
                brain_dirs.append(candidate)

    paths = []
    for brain_dir in brain_dirs:
        for conv_dir in sorted(brain_dir.iterdir()):
            _check_safe(conv_dir, root)
            if not conv_dir.is_dir() or conv_dir.is_symlink():
                continue
            sys_gen = conv_dir / '.system_generated'
            _check_safe(sys_gen, root)
            if not sys_gen.is_dir() or sys_gen.is_symlink():
                continue
            logs_dir = sys_gen / 'logs'
            _check_safe(logs_dir, root)
            if not logs_dir.is_dir() or logs_dir.is_symlink():
                continue
            transcript = logs_dir / 'transcript.jsonl'
            _check_safe(transcript, root)
            if transcript.is_file():
                paths.append(transcript)
    return sorted(paths)


def _conversation_id_for(path, root):
    """Extract ``<conversation-id>`` from ``brain/<cid>/.system_generated/logs/transcript.jsonl``."""
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError:
        rel_parts = path.parts
    if (
        len(rel_parts) >= 5
        and rel_parts[-2] == 'logs'
        and rel_parts[-3] == '.system_generated'
        and rel_parts[-5] == 'brain'
    ):
        return rel_parts[-4]
    return path.parent.name


def _hash_dir_for(path, root):
    """Return the ``<hash>`` directory owning ``conversation_summaries.db`` if present."""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return None
    parts = rel.parts
    if len(parts) >= 6 and parts[1] == 'brain':
        return root / parts[0]
    if len(parts) >= 5 and parts[0] == 'brain':
        return root
    return None


def _load_summaries(hash_dir):
    """Read optional ``conversation_summaries.db`` from one hash directory."""
    summaries_db = hash_dir / 'conversation_summaries.db'
    if not summaries_db.is_file() or summaries_db.is_symlink():
        return {}
    result = {}
    try:
        with contextlib.closing(_connect_ro(summaries_db)) as conn:
            cols = {row[1] for row in conn.execute('PRAGMA table_info(conversation_summaries)').fetchall()}
            wanted = [
                c for c in ('conversation_id', 'title', 'workspace_uris', 'agent_name', 'parent_conversation_id')
                if c in cols
            ]
            if 'conversation_id' not in wanted:
                return {}
            sql = f"SELECT {', '.join(wanted)} FROM conversation_summaries"
            for row in conn.execute(sql).fetchall():
                item = dict(zip(wanted, row))
                cid = item.get('conversation_id')
                if not cid:
                    continue
                project = ''
                uris = item.get('workspace_uris')
                if uris:
                    try:
                        first = json.loads(uris)[0]
                    except (ValueError, IndexError, TypeError):
                        first = None
                    if isinstance(first, str) and first.startswith('file://'):
                        project = Path(first[7:]).name
                result[str(cid)] = {
                    'title': item.get('title') or None,
                    'project': project,
                    'agent_name': item.get('agent_name') or None,
                    'parent_conversation_id': item.get('parent_conversation_id') or None,
                }
    except sqlite3.Error:
        return {}
    return result


def _load_domain_records(domain_db, target_cids):
    """Map agy ``conversation_id`` to Orca session metadata via ``agent_session_records`` only."""
    if not target_cids or not domain_db.is_file() or domain_db.is_symlink():
        return {}
    mapping = {}
    try:
        with contextlib.closing(_connect_ro(domain_db)) as conn:
            rows = conn.execute('SELECT session_id, record_json FROM agent_session_records').fetchall()
    except sqlite3.Error:
        return {}
    for session_id, record_json in rows:
        if not isinstance(record_json, str):
            continue
        # Fast prefilter before JSON parsing for the 1.5 GB session DB.
        if not any(cid in record_json for cid in target_cids):
            continue
        try:
            rec = json.loads(record_json)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        matched = set()
        chain = rec.get('providerHandleChain')
        if isinstance(chain, list):
            for entry in chain:
                if not isinstance(entry, dict):
                    continue
                handle = entry.get('handle')
                if isinstance(handle, dict):
                    native_id = handle.get('nativeId')
                    if isinstance(native_id, str) and native_id in target_cids:
                        matched.add(native_id)
                elif isinstance(handle, str) and handle in target_cids:
                    matched.add(handle)
        if not matched:
            continue
        pct = rec.get('providerConversationTitle')
        pct_title = pct.get('title') if isinstance(pct, dict) else None
        title = rec.get('conversationName') or pct_title or None
        meta = {
            'orca_session_id': str(session_id) if session_id else None,
            'title': title if isinstance(title, str) and title.strip() else None,
        }
        for cid in matched:
            mapping[cid] = meta
    return mapping


def _load_bot_ids_by_chat(bot_items_db, target_sessions):
    """Return unique ``chat_id -> owner_bot_id`` from ``bot-items.sqlite``; ambiguous maps to None."""
    if not target_sessions or not bot_items_db.is_file() or bot_items_db.is_symlink():
        return {}
    by_chat = {}
    try:
        with contextlib.closing(_connect_ro(bot_items_db)) as conn:
            placeholders = ', '.join('?' for _ in target_sessions)
            sql = (
                f'SELECT DISTINCT chat_id, owner_bot_id FROM items '
                f'WHERE chat_id IN ({placeholders}) AND owner_bot_id IS NOT NULL'
            )
            for chat_id, owner_bot_id in conn.execute(sql, tuple(target_sessions)).fetchall():
                if not chat_id or not owner_bot_id:
                    continue
                by_chat.setdefault(str(chat_id), set()).add(str(owner_bot_id))
    except sqlite3.Error:
        return {}
    return {
        chat_id: (next(iter(owners)) if len(owners) == 1 else None)
        for chat_id, owners in by_chat.items()
    }


def _load_bot_names(bots_dir):
    """Read only ``id`` and ``name`` from ``<bots_dir>/*/bot.json``."""
    if bots_dir is None or not bots_dir.is_dir() or bots_dir.is_symlink():
        return {}
    names = {}
    for bot_json in sorted(bots_dir.glob('*/bot.json')):
        if bot_json.is_symlink() or not bot_json.resolve().is_relative_to(bots_dir.resolve()):
            continue
        try:
            data = json.loads(bot_json.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and isinstance(data.get('id'), str) and isinstance(data.get('name'), str):
            names[data['id']] = data['name']
    return names


def _resolve_root_cid(cid, summaries):
    """Follow ``parent_conversation_id`` to the top-most conversation id."""
    current = cid
    seen = {current}
    while current in summaries:
        parent = summaries[current].get('parent_conversation_id')
        if not parent or parent in seen:
            break
        seen.add(parent)
        current = parent
    return current


def _read_full_lines(full_path, root, wanted_lines):
    """Read only requested 1-based non-empty line indices from ``transcript_full.jsonl``."""
    if not wanted_lines or not full_path.is_file():
        return {}
    if full_path.is_symlink() and not full_path.resolve().is_relative_to(root):
        raise ValueError('Native source symlink escapes approved root')
    max_line = max(wanted_lines)
    found = {}
    with full_path.open('rb') as stream:
        initial_size = os.fstat(stream.fileno()).st_size
        remaining, line_number = initial_size, 0
        while remaining and line_number < max_line:
            raw = stream.readline(remaining)
            if not raw:
                break
            remaining -= len(raw)
            line_number += 1
            if not raw.strip() or line_number not in wanted_lines:
                continue
            if not raw.endswith(b'\n'):
                break
            try:
                data = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeError):
                continue
            if isinstance(data, dict):
                found[line_number] = data
    return found


def _format_tool_calls(tool_calls):
    parts = []
    if not isinstance(tool_calls, list):
        return parts
    for call in tool_calls:
        if not isinstance(call, dict):
            continue
        name = str(call.get('name') or 'unknown_tool')
        if 'args' in call and call['args'] is not None:
            args_text = json.dumps(call['args'], ensure_ascii=False, sort_keys=True)
            parts.append(f'[tool_call] {name}\n{args_text}')
        else:
            parts.append(f'[tool_call] {name}')
    return parts


def _format_media(media):
    if not isinstance(media, list):
        return None
    cleaned = []
    for item in media:
        if not isinstance(item, dict):
            continue
        ref = {}
        for key in ('mime_type', 'uri'):
            val = item.get(key)
            if not isinstance(val, str):
                continue
            if key == 'uri' and val.lower().startswith('data:'):
                continue
            ref[key] = val
        if ref:
            cleaned.append(ref)
    if not cleaned:
        return None
    return '[media] ' + json.dumps(cleaned, ensure_ascii=False, sort_keys=True)


def _format_verbatim(data):
    parts = []
    thinking = data.get('thinking')
    if isinstance(thinking, str) and thinking:
        parts.append(f'[thinking]\n{thinking}')
    content = data.get('content')
    if isinstance(content, str) and content:
        parts.append(content)
    parts.extend(_format_tool_calls(data.get('tool_calls')))
    error = data.get('error')
    if isinstance(error, str) and error:
        parts.append(f'[error] {error}')
    exit_code = data.get('exit_code')
    if exit_code is not None:
        parts.append(f'[exit_code] {exit_code}')
    media_text = _format_media(data.get('media'))
    if media_text:
        parts.append(media_text)
    return '\n'.join(parts)


class OrcaAgyAdapter:
    """Read Orca-managed Antigravity transcript logs and optional read-only metadata."""

    def __init__(self, root=DEFAULT_ORCA_ROOT, bots_dir=None):
        self.root = Path(root).expanduser().resolve()
        default_resolved = Path(DEFAULT_ORCA_ROOT).expanduser().resolve()
        if bots_dir is not None:
            self.bots_dir = Path(bots_dir).expanduser().resolve()
        elif self.root == default_resolved:
            self.bots_dir = Path(DEFAULT_ORCA_BOTS_DIR).expanduser().resolve()
        else:
            self.bots_dir = None

    def snapshot_day_evidence(self, target_date: date, tz: ZoneInfo):
        start, end = get_day_utc_bounds(target_date, tz)
        info = _new_info(self.root)
        if not self.root.is_dir():
            return {'records': [], 'coverage_by_root': {'native_orca': info}}

        pending_by_file = []
        matched_cids = set()
        summaries = {}
        loaded_hash_dirs = set()

        for path in _transcript_files(self.root):
            relative_path = path.relative_to(self.root).as_posix()
            conversation_id = _conversation_id_for(path, self.root)
            hash_dir = _hash_dir_for(path, self.root)
            matched_rows = []
            with path.open('rb') as stream:
                initial_stat = os.fstat(stream.fileno())
                cutoff = {
                    'path': relative_path,
                    'bytes': initial_stat.st_size,
                    'mtime_ns': initial_stat.st_mtime_ns,
                    'partial_tail': False,
                    'grew_during_read': False,
                }
                remaining, line_number = initial_stat.st_size, 0
                while remaining:
                    raw = stream.readline(remaining)
                    if not raw:
                        raise OSError(f'Native file truncated during snapshot: native_orca/{relative_path}')
                    remaining -= len(raw)
                    line_number += 1
                    if not raw.strip():
                        continue
                    if not raw.endswith(b'\n'):
                        cutoff['partial_tail'] = True
                        info['partial_tails_reported'] += 1
                        break
                    try:
                        data = json.loads(raw.decode('utf-8'))
                    except (ValueError, UnicodeError):
                        raise ValueError(f'Malformed native JSONL: orca/{relative_path}:{line_number}') from None
                    if not isinstance(data, dict):
                        info['non_object_records'] += 1
                        continue
                    timestamp = parse_iso_utc(data.get('created_at'))
                    if timestamp is None:
                        info['unassignable_timestamp_count'] += 1
                        continue
                    if not start <= timestamp < end:
                        continue
                    matched_rows.append((line_number, raw, data, timestamp))
                    cutoff['matched_records'] = cutoff.get('matched_records', 0) + 1
                cutoff['grew_during_read'] = os.fstat(stream.fileno()).st_size > initial_stat.st_size
            info['files_scanned'] += 1
            if cutoff['partial_tail'] or cutoff['grew_during_read']:
                info['files_grew_during_read'] += int(cutoff['grew_during_read'])
                info['changed_file_cutoffs'].append(cutoff)
            if not matched_rows:
                continue

            if hash_dir is not None and hash_dir not in loaded_hash_dirs:
                loaded_hash_dirs.add(hash_dir)
                summaries.update(_load_summaries(hash_dir))
            matched_cids.add(conversation_id)
            pending_by_file.append((path, relative_path, conversation_id, matched_rows))

        # Enrich session metadata strictly read-only from sibling DBs when present.
        lookup_cids = set(matched_cids)
        root_by_cid = {}
        for cid in matched_cids:
            root_cid = _resolve_root_cid(cid, summaries)
            root_by_cid[cid] = root_cid
            lookup_cids.add(root_cid)

        domain_db = self.root.parent / 'agent-session-domain.db'
        bot_items_db = self.root.parent / 'bot-items.sqlite'
        domain_meta = _load_domain_records(domain_db, lookup_cids)
        target_sessions = {meta['orca_session_id'] for meta in domain_meta.values() if meta.get('orca_session_id')}
        chat_to_bot_id = _load_bot_ids_by_chat(bot_items_db, target_sessions)
        bot_names = _load_bot_names(self.bots_dir) if any(chat_to_bot_id.values()) else {}

        session_headers = {}
        for cid in matched_cids:
            cs = summaries.get(cid, {})
            dom = domain_meta.get(cid, {})
            root_cid = root_by_cid[cid]
            root_dom = domain_meta.get(root_cid, {})
            orca_session_id = dom.get('orca_session_id')
            bot_source_session = orca_session_id or root_dom.get('orca_session_id')
            bot_id = chat_to_bot_id.get(bot_source_session) if bot_source_session else None
            bot_name = bot_names.get(bot_id) if bot_id else None
            title = dom.get('title') or cs.get('title') or None
            project = cs.get('project') or summaries.get(root_cid, {}).get('project') or ''
            session_headers[cid] = {
                'project': project,
                'session_title': title,
                'bot': bot_name,
                'bot_id': bot_id,
                'agent_name': cs.get('agent_name') or None,
                'parent_conversation_id': cs.get('parent_conversation_id') or None,
                'orca_session_id': orca_session_id,
            }

        records = []
        for path, relative_path, conversation_id, matched_rows in pending_by_file:
            wanted_lines = {
                line_number
                for line_number, _, data, _ in matched_rows
                if isinstance(data.get('truncated_fields'), list) and data['truncated_fields']
            }
            full_rows = _read_full_lines(path.with_name('transcript_full.jsonl'), self.root, wanted_lines)
            path_hash = hashlib.sha256(relative_path.encode()).hexdigest()
            header = session_headers[conversation_id]

            for line_number, raw, data, timestamp in matched_rows:
                merged = dict(data)
                restored_fields = []
                unrecovered_fields = []
                trunc_fields = data.get('truncated_fields')
                if isinstance(trunc_fields, list) and trunc_fields:
                    full_data = full_rows.get(line_number)
                    if (
                        full_data is not None
                        and full_data.get('step_index') == data.get('step_index')
                        and full_data.get('created_at') == data.get('created_at')
                    ):
                        full_trunc = full_data.get('truncated_fields') or []
                        for field in trunc_fields:
                            if field in full_data and field not in full_trunc:
                                merged[field] = full_data[field]
                                restored_fields.append(str(field))
                            else:
                                unrecovered_fields.append(str(field))
                        if not unrecovered_fields:
                            merged.pop('truncated_fields', None)
                    else:
                        unrecovered_fields.extend(str(field) for field in trunc_fields)
                info['truncated_fields_restored'] += len(restored_fields)
                info['truncated_fields_unrecovered'] += len(unrecovered_fields)

                origin_hash = hashlib.sha256(raw).hexdigest()
                if restored_fields:
                    canonical = json.dumps(merged, ensure_ascii=False, sort_keys=True).encode('utf-8')
                    content_hash = hashlib.sha256(canonical).hexdigest()
                else:
                    content_hash = origin_hash

                record_type = str(merged.get('type') or '')
                role = ORCA_ROLE_MAP.get(record_type, 'record')
                step_index = merged.get('step_index')
                ordinal = str(step_index) if step_index is not None else str(line_number)
                metadata = {
                    key: merged[key]
                    for key in ('type', 'source', 'status', 'step_index', 'model',
                                'input_tokens', 'output_tokens', 'cache_read_tokens')
                    if key in merged
                }
                if restored_fields:
                    metadata['restored_from_full'] = restored_fields
                if unrecovered_fields:
                    metadata['unrecovered_truncated_fields'] = unrecovered_fields
                if restored_fields:
                    metadata['origin_sha256'] = origin_hash

                records.append({
                    'evidence_id': f'native:orca:{path_hash}:{line_number}:{content_hash}',
                    'source_id': 'native_orca',
                    'conversation_id': conversation_id,
                    'project': header['project'],
                    'role': role,
                    'created_at': timestamp.isoformat(),
                    'imported_at': None,
                    'timestamp': timestamp,
                    'fallback_used': False,
                    'bounded_local_date': None,
                    'verbatim': _format_verbatim(merged),
                    'revision': content_hash,
                    'source_ordinal': ordinal,
                    'origin_file': str(path),
                    'line_number': line_number,
                    'content_sha256': content_hash,
                    'cwd': None,
                    'layer': 'native',
                    'metadata': metadata or None,
                    'session_header': {
                        'session_title': header['session_title'],
                        'bot': header['bot'],
                        'bot_id': header['bot_id'],
                        'agent_name': header['agent_name'],
                        'parent_conversation_id': header['parent_conversation_id'],
                        'orca_session_id': header['orca_session_id'],
                    },
                })
                info['raw_records_found'] += 1

        info['exported_records'] = len(records)
        info['conversations'] = len(matched_cids)
        info['conversations_with_title'] = sum(
            1 for cid in matched_cids if session_headers[cid]['session_title']
        )
        info['conversations_with_bot'] = sum(
            1 for cid in matched_cids if session_headers[cid]['bot_id'] or session_headers[cid]['bot']
        )
        records.sort(key=lambda r: (
            r['timestamp'], r['source_id'], str(r['conversation_id']),
            str(r['source_ordinal']), r['evidence_id'],
        ))
        return {'records': records, 'coverage_by_root': {'native_orca': info}}
