"""Read and verify Magpie's local memory index and Markdown entries."""
import hashlib
import json
from pathlib import Path

from .adapter import get_day_utc_bounds, parse_iso_utc


def snapshot_memory(root, day, tz):
    root = Path(root).expanduser().resolve()
    source = 'native_magpie_memory'
    info = {'status': 'active_mirror' if root.is_dir() else 'missing_directory',
            'root_path': str(root), 'files_scanned': 0, 'raw_records_found': 0,
            'exported_records': 0, 'conversations': 0, 'unassignable_timestamp_count': 0,
            'partial_tails_reported': 0, 'changed_file_cutoffs': []}
    records = []
    if not root.is_dir():
        return {'records': records, 'coverage_by_root': {source: info}}
    index_path = root / 'index.json'
    if not index_path.resolve().is_relative_to(root):
        raise ValueError('Magpie memory index escapes approved root')
    try:
        index = json.loads(index_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ValueError('Invalid or unreadable Magpie memory index') from error
    if not isinstance(index, dict) or not isinstance(index.get('files'), dict):
        raise ValueError('Invalid Magpie memory index')
    start, end = get_day_utc_bounds(day, tz)
    for relative, entry in sorted(index['files'].items()):
        if not isinstance(relative, str) or not isinstance(entry, dict):
            raise ValueError('Invalid Magpie memory index entry')
        path = root / relative
        if not path.resolve().is_relative_to(root) or Path(relative).is_absolute():
            raise ValueError('Magpie memory entry escapes approved root')
        memory = entry.get('memory')
        digest = entry.get('hash')
        if not isinstance(memory, dict) or not isinstance(digest, str) or len(digest) != 64:
            raise ValueError('Invalid Magpie memory index entry')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Magpie memory integrity hash mismatch')
        text = raw.decode('utf-8')
        info['files_scanned'] += 1
        sources = memory.get('sources', [])
        if not isinstance(sources, list) or any(not isinstance(item, dict) for item in sources):
            raise ValueError('Invalid Magpie memory sources')
        timestamps = [parse_iso_utc(value) for value in [memory.get('created'), memory.get('updated'),
                      *(item.get('at') for item in sources)] if isinstance(value, str)]
        timestamps = [value for value in timestamps if value is not None]
        if not timestamps:
            info['unassignable_timestamp_count'] += 1
            continue
        matching = [value for value in timestamps if start <= value < end]
        if not matching:
            continue
        timestamp = max(matching)
        path_hash = hashlib.sha256(relative.encode()).hexdigest()
        records.append({'evidence_id': f'native:magpie-memory:{path_hash}:{digest}',
                        'source_id': source, 'conversation_id': relative, 'project': 'magpie-memory',
                        'role': 'memory', 'created_at': timestamp.isoformat(), 'imported_at': None,
                        'timestamp': timestamp, 'fallback_used': False, 'bounded_local_date': None,
                        'verbatim': json.dumps({'memory': memory, 'markdown': text}, ensure_ascii=False),
                        'revision': digest, 'source_ordinal': '1', 'origin_file': str(path),
                        'line_number': 1, 'content_sha256': digest, 'layer': 'native',
                        'metadata': {key: memory[key] for key in ('kind', 'scope', 'status', 'sources') if key in memory}})
    info['raw_records_found'] = info['exported_records'] = len(records)
    info['conversations'] = len(records)
    return {'records': records, 'coverage_by_root': {source: info}}
