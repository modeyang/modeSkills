"""Read approved native JSONL session mirrors without modifying their source files."""
import hashlib
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .adapter import get_day_utc_bounds, parse_iso_utc
from .gemini_clients import DEFAULT_GEMINI_ROOTS

DEFAULT_NATIVE_ROOTS = {
    'pi': '~/.pi/agent/sessions',
    'codex': '~/.codex/sessions',
    'workbuddy': '~/.workbuddy/projects',
    'qoder': '~/.qoder/projects',
    'magpie-conversations': '~/.config/magpie/gateway-conversations',
}
DEFAULT_MAGPIE_MEMORY_ROOT = '~/.config/magpie/memory'

# Sources read by their own adapter rather than the JSONL walker.
APPROVED_NATIVE_SOURCES = set(DEFAULT_NATIVE_ROOTS) | {'grokbot', 'magpie-memory', 'orca'} | set(DEFAULT_GEMINI_ROOTS)


def parse_native_root(value):
    source, separator, path = value.partition('=')
    if not separator:
        raise ValueError('--native-root must be SOURCE=PATH')
    if source not in APPROVED_NATIVE_SOURCES:
        raise ValueError(f'Unapproved native source name: {source}')
    if not path:
        raise ValueError('--native-root must include a non-empty PATH')
    return source, path


def parse_record_timestamp(data):
    payload = data.get('payload')
    payload = payload if isinstance(payload, dict) else {}
    value = data.get('timestamp') or data.get('created_at') or data.get('time') or payload.get('timestamp')
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / 1000 if abs(value) > 1e11 else value,
                                          ZoneInfo('UTC'))
        except (ValueError, OverflowError, OSError):
            return None
    return parse_iso_utc(value)


def _jsonl_files(root):
    paths = []

    def raise_walk_error(error):
        raise error

    for current, directories, filenames in os.walk(root, followlinks=False, onerror=raise_walk_error):
        current_path = Path(current)
        safe_directories = []
        for name in directories:
            path = current_path / name
            if path.is_symlink():
                if not path.resolve().is_relative_to(root):
                    raise ValueError('Native source symlink escapes approved root')
                continue
            safe_directories.append(name)
        directories[:] = safe_directories
        for name in filenames:
            if name.endswith('.jsonl'):
                path = current_path / name
                if path.is_symlink() and not path.resolve().is_relative_to(root):
                    raise ValueError('Native source symlink escapes approved root')
                paths.append(path)
    return sorted(paths)


def qoder_bounds(lines, tz):
    """Bound untimed structural records within each file and explicit thread."""
    threads = {}
    for line_number, _, data in lines:
        thread = str(data.get('threadId') or data.get('thread_id') or data.get('sessionId')
                     or data.get('session_id') or '')
        threads.setdefault(thread, []).append((line_number, data))
    bounds = {}
    for events in threads.values():
        previous = None
        pending = []
        for line_number, data in events:
            timestamp = parse_record_timestamp(data)
            message = data.get('message')
            content = data.get('content') or (message.get('content') if isinstance(message, dict) else None)
            if data.get('type') == 'message' and content:
                for pending_line in pending:
                    if (previous is not None and timestamp is not None and previous <= timestamp
                            and previous.astimezone(tz).date() == timestamp.astimezone(tz).date()):
                        bounds[pending_line] = (previous, timestamp)
                pending = []
                previous = timestamp
            else:
                pending.append(line_number)
    return bounds


class NativeJsonlAdapter:
    def __init__(self, roots=None):
        roots = DEFAULT_NATIVE_ROOTS if roots is None else roots
        if set(roots) - APPROVED_NATIVE_SOURCES:
            raise ValueError('Unapproved native source name')
        self.roots = {name: Path(root).expanduser().resolve() for name, root in roots.items()}

    def snapshot_day_evidence(self, target_date: date, tz: ZoneInfo):
        start, end = get_day_utc_bounds(target_date, tz)
        records, coverage = [], {}
        for name, root in sorted(self.roots.items()):
            source = 'native_' + name.replace('-', '_')
            info = {
                'status': 'active_mirror' if root.is_dir() else 'missing_directory',
                'root_path': str(root), 'files_scanned': 0, 'raw_records_found': 0,
                'exported_records': 0, 'conversations': 0, 'partial_tails_reported': 0,
                'files_grew_during_read': 0, 'unassignable_timestamp_count': 0,
                'non_object_records': 0, 'changed_file_cutoffs': [],
                'fallback_timestamp_count': 0,
            }
            coverage[source] = info
            if not root.is_dir():
                continue
            for path in _jsonl_files(root):
                relative_path = path.relative_to(root).as_posix()
                path_hash = hashlib.sha256(relative_path.encode()).hexdigest()
                with path.open('rb') as stream:
                    initial_stat = os.fstat(stream.fileno())
                    cutoff = {
                        'path': relative_path, 'bytes': initial_stat.st_size,
                        'mtime_ns': initial_stat.st_mtime_ns, 'partial_tail': False,
                        'grew_during_read': False,
                    }
                    def read_lines():
                        remaining, line_number = initial_stat.st_size, 0
                        while remaining:
                            raw = stream.readline(remaining)
                            if not raw:
                                raise OSError(f'Native file truncated during snapshot: {source}/{relative_path}')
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
                                raise ValueError(
                                    f'Malformed native JSONL: {name}/{relative_path}:{line_number}'
                                ) from None
                            if not isinstance(data, dict):
                                info['non_object_records'] += 1
                                continue
                            yield line_number, raw, data
                    lines = read_lines()
                    if name == 'qoder':
                        lines = list(lines)
                        bounds = qoder_bounds(lines, tz)
                    else:
                        bounds = {}
                    for line_number, raw, data in lines:
                        bounded = bounds.get(line_number)
                        message = data.get('message')
                        content = data.get('content') or (message.get('content') if isinstance(message, dict) else None)
                        is_qoder_message = data.get('type') == 'message' and bool(content)
                        timestamp = (parse_record_timestamp(data) if name != 'qoder' or is_qoder_message
                                     else None)
                        if bounded:
                            timestamp = bounded[0]  # Sort by a bound; the event time remains unknown.
                        if timestamp is None:
                            info['unassignable_timestamp_count'] += 1
                            continue
                        if not start <= timestamp < end:
                            continue
                        info['fallback_timestamp_count'] += int(bool(bounded))

                        message = data.get('message')
                        message = message if isinstance(message, dict) else {}
                        payload = data.get('payload')
                        cwd = data.get('cwd') or (payload.get('cwd') if isinstance(payload, dict) else None)
                        session = data.get('sessionId') or data.get('session_id') or data.get('session') or path.stem
                        if name == 'qoder':
                            session = data.get('threadId') or data.get('thread_id') or session
                        session = str(session)
                        conversation = relative_path + '::' + session
                        content_hash = hashlib.sha256(raw).hexdigest()
                        verbatim = raw[:-1].removesuffix(b'\r').decode('utf-8')
                        records.append({
                            'evidence_id': f'native:{name}:{path_hash}:{line_number}:{content_hash}',
                            'source_id': source, 'conversation_id': conversation,
                            'project': Path(cwd).name if cwd else path.parent.name,
                            'role': message.get('role') or data.get('role') or data.get('type') or 'record',
                            'created_at': None if bounded else timestamp.isoformat(), 'imported_at': None,
                            'timestamp': timestamp, 'fallback_used': False,
                            'bounded_local_date': timestamp.astimezone(tz).date().isoformat() if bounded else None,
                            'verbatim': verbatim, 'revision': content_hash,
                            'source_ordinal': str(line_number), 'origin_file': str(path),
                            'line_number': line_number, 'content_sha256': content_hash,
                            'cwd': cwd, 'layer': 'native',
                            'metadata': {key: data[key] for key in ('agent', 'session', 'model', 'status', 'routing') if key in data} if name == 'magpie-conversations' else None,
                        })
                        info['raw_records_found'] += 1
                        cutoff['matched_records'] = cutoff.get('matched_records', 0) + 1
                    cutoff['grew_during_read'] = os.fstat(stream.fileno()).st_size > initial_stat.st_size
                info['files_scanned'] += 1
                if cutoff['partial_tail'] or cutoff['grew_during_read']:
                    info['files_grew_during_read'] += int(cutoff['grew_during_read'])
                    info['changed_file_cutoffs'].append(cutoff)
            source_records = [record for record in records if record['source_id'] == source]
            info['exported_records'] = len(source_records)
            info['conversations'] = len({record['conversation_id'] for record in source_records})

        records.sort(key=lambda record: (record['timestamp'], record['source_id'],
                                         record['conversation_id'], record['source_ordinal'],
                                         record['evidence_id']))
        return {'records': records, 'coverage_by_root': coverage}
