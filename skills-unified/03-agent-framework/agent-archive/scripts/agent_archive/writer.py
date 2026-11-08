"""Deterministic, redacted, atomic Obsidian writer. Manifest is published last."""
import contextlib
import hashlib
import json
import os
import re
from datetime import datetime
from pathlib import Path

SECRET_PATTERNS = [
    (re.compile(r'(?i)\b(Bearer\s+)[A-Za-z0-9\-._~+/]{8,}=*'), r'\1[REDACTED]'),
    (re.compile(r'\bsk-[A-Za-z0-9_\-]{8,}'), 'sk-[REDACTED]'),
    (re.compile(r'\bomhg_[A-Za-z0-9_\-]{8,}'), 'omhg_[REDACTED]'),
    (re.compile(r'\bcrsr_[A-Za-z0-9_\-]{8,}'), '[REDACTED]'),
    (re.compile(r'(?i)https?://[^\s<>"\']*/webhooks?/[^\s<>"\']*(?:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[A-Za-z0-9_-]{12,})[^\s<>"\']*'), '[REDACTED]'),
    (re.compile(r'(?i)([?&]qrcode=)[A-Za-z0-9_-]+'), r'\1[REDACTED]'),
    (re.compile(r'(?i)(\b(?:session(?:id|_id|_token)?|__session)\s*=\s*)[^\s;,&"\']+'), r'\1[REDACTED]'),
    # Credentials embedded in URLs, e.g. mysql://user:secret@host
    (re.compile(r'(://[^:/\s@]+:)[^@/\s]+(?=@)'), r'\1[REDACTED]'),
    (re.compile(r'''(?ix)
        \b(api[_-]?key|access[_-]?token|secret[_-]?key|auth[_-]?token|client[_-]?secret|passw(?:or)?d|credentials?)\b([^\S\n]*[:=][^\S\n]*)
        (["'])(?:(?!\3).)*\3'''), r'\1\2\3[REDACTED]\3'),
    (re.compile(r'''(?ix)
        \b(api[_-]?key|access[_-]?token|secret[_-]?key|auth[_-]?token|client[_-]?secret|passw(?:or)?d)\b([^\S\n]*[:=][^\S\n]*)([^\s"'<>;,]{6,})'''), r'\1\2[REDACTED]'),
]

REDACTION_NOTE = (
    'Private local derivative: known secret shapes (Bearer, sk-, omhg_, URL credentials, '
    'crsr_, webhook URLs, QR code parameters, session cookies, credential assignments) are replaced before writing, but detection is not guaranteed to be '
    'complete. Records are verbatim and may include private reasoning, tool output and attachments '
    'references; keep this directory out of any published branch.'
)


def redact_secrets(text):
    if not text:
        return ''
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_value(value):
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            clean_key = redact_value(key)
            if clean_key in result:
                raise ValueError('redacted metadata keys collide; archive not written')
            result[clean_key] = redact_value(item)
        return result
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value


def safe_dirname(source_id):
    cleaned = re.sub(r'[^A-Za-z0-9_\-]', '_', redact_secrets(str(source_id))).strip('_-')
    return (cleaned[:40] or 'unknown_source') + '_' + hashlib.sha256(str(source_id).encode()).hexdigest()[:12]


def safe_filename(conversation_id):
    """Slug plus a hash of the full ID: stable, unique, traversal-proof."""
    raw = str(conversation_id)
    digest = hashlib.sha256(raw.encode()).hexdigest()[:12]
    base = os.path.basename(redact_secrets(raw).rstrip('/'))
    if base.endswith('.jsonl'):
        base = base[:-6]
    slug = re.sub(r'_+', '_', re.sub(r'[^A-Za-z0-9_\-]', '_', base)).strip('_-')[:40]
    return f'{slug}_{digest}.md' if slug else f'session_{digest}.md'


def fenced(payload):
    """A fence strictly longer than the longest backtick run in the payload."""
    longest = max((len(m) for m in re.findall(r'`+', payload)), default=0)
    fence = '`' * max(3, longest + 1)
    return f'{fence}\n{payload}\n{fence}'


def atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    try:
        with open(temporary, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            temporary.unlink()
        raise


def session_markdown(source_id, conversation_id, project, records, day, layer):
    truthy = json.dumps  # YAML scalar quoting
    time_range = f"{records[0]['timestamp'].isoformat()} ~ {records[-1]['timestamp'].isoformat()}"
    lines = [
        '---',
        f'title: {truthy(f"Agent dialogue: {source_id}", ensure_ascii=False)}',
        f'date: {truthy(day)}',
        f'source: {truthy(source_id)}',
        f'conversation_id: {truthy(redact_secrets(str(conversation_id)), ensure_ascii=False)}',
        f'project: {truthy(redact_secrets(str(project or "")), ensure_ascii=False)}',
        f'record_count: {len(records)}',
        f'layer: {truthy(layer)}',
        'redacted_derivative: true',
        '---',
        '',
        f'# Agent dialogue: {source_id}',
        '',
        f'> {REDACTION_NOTE}',
        '',
        f'- Source: `{source_id}` ({layer})',
        f'- Conversation: `{redact_secrets(str(conversation_id))}`',
        f'- Project: `{redact_secrets(str(project or "unknown"))}`',
        f'- Records: {len(records)}',
        f'- Range (UTC): `{time_range}`',
        '',
    ]
    for record in records:
        role = redact_secrets(str(record.get('role') or 'unknown'))
        fallback = ' (created_at missing: filtered by imported_at)' if record.get('fallback_used') else ''
        lines += [
            f"## {record['timestamp'].isoformat()} · {role}",
            '',
            f"- evidence_id: `{record['evidence_id']}`",
            f"- revision: `{record.get('revision')}`",
            f"- source: `{source_id}`",
            f"- project: `{redact_secrets(str(record.get('project') or 'unknown'))}`",
            f"- conversation_id: `{redact_secrets(str(record.get('conversation_id') or ''))}`",
            f"- source_ordinal: `{record.get('source_ordinal')}`",
        ]
        if record.get('origin_file'):
            lines.append(f"- origin_file: `{record['origin_file']}:{record.get('line_number')}`")
        lines += [
            f'- created_at: `{record.get("created_at")}`{fallback}',
            f'- imported_at: `{record.get("imported_at")}`',
            '',
            fenced(redact_secrets(str(record.get('verbatim') or ''))),
            '',
        ]
    return '\n'.join(lines) + '\n'


def index_markdown(day, timezone_name, records, files, coverage):
    layers = coverage['layers']
    lines = [
        '---',
        f'title: {json.dumps(f"Agent dialogues archive {day}")}',
        f'date: {json.dumps(day)}',
        f'timezone: {json.dumps(timezone_name)}',
        f'total_records: {len(records)}',
        f'total_conversations: {len(files)}',
        'redacted_derivative: true',
        '---',
        '',
        f'# Agent dialogues: {day}',
        '',
        f'- Window (UTC, half-open): `{coverage["window_utc"]["start"]} ~ {coverage["window_utc"]["end"]}`',
        f'- Exported records: {len(records)}',
        f'- Session files: {len(files)}',
        f'- {REDACTION_NOTE}',
        '',
        '## Capture coverage',
        '',
        'Only granted MemHub evidence is included in this archive:',
        '',
        '### MemHub evidence snapshot (read-only SQLite fallback)',
        '',
        '| source | grant | raw evidence | exported | sessions | created_at fallback | unassignable ts |',
        '| --- | --- | --- | --- | --- | --- | --- |',
    ]
    for source, info in sorted(layers['memhub']['sources'].items()):
        lines.append(
            f'| `{source}` | {info["status"]} | {info["raw_records_found"]} | '
            f'{info["exported_records"]} | {info["conversations"]} | '
            f'{info["fallback_timestamp_count"]} | {info["unassignable_timestamp_count"]} |'
        )
    lines += ['', '## Known gaps', '']
    if coverage['gaps']:
        lines += [f'- {gap}' for gap in coverage['gaps']]
    else:
        lines.append('- none recorded')
    lines += [
        '',
        '- No claim is made that every machine or agent session today was captured.',
        '',
        '## Sessions',
        '',
    ]
    for entry in sorted(files, key=lambda f: (f['source'], f['path'])):
        lines.append(
            f"- [[{entry['link']}|{entry['source']} · {entry['record_count']} records]] "
            f"— `{entry['conversation_id']}`"
        )
    return '\n'.join(lines) + '\n'


class ArchiveWriter:
    def __init__(self, vault_root):
        self.vault_root = Path(vault_root).expanduser().resolve()

    def archive_dir(self, day):
        return self.vault_root / day

    def write(self, day, timezone_name, snapshot, dry_run=False, generated_at=None):
        records, coverage = snapshot['records'], snapshot['coverage']
        coverage = dict(coverage)
        sources = coverage['layers']['memhub']['sources']
        coverage['layers'] = {**coverage['layers'], 'memhub': {**coverage['layers']['memhub'],
            'sources': {(safe_dirname(key) if redact_secrets(key) != key else key): value
                        for key, value in sources.items()}}}
        coverage = redact_value(coverage)
        coverage['window_utc'] = {
            'start': snapshot['start_utc'].isoformat(),
            'end': snapshot['end_utc'].isoformat(),
        }
        target = self.archive_dir(day)

        grouped = {}
        for record in records:
            grouped.setdefault((record['source_id'], record['conversation_id']), []).append(record)

        pending, files = [], []
        for (source_id, conversation_id), rows in sorted(grouped.items()):
            rows.sort(key=lambda r: (r['timestamp'], str(r['source_ordinal']), r['evidence_id']))
            layer = 'memhub_evidence'
            rel = f'{safe_dirname(source_id)}/{safe_filename(conversation_id)}'
            clean_rows = [redact_value(row) for row in rows]
            clean_source = redact_secrets(str(source_id))
            text = session_markdown(clean_source, redact_secrets(str(conversation_id)),
                                    clean_rows[0].get('project'), clean_rows, day, layer)
            pending.append((target / rel, text))
            files.append({
                'path': rel,
                'source': clean_source,
                'layer': layer,
                'conversation_id': redact_secrets(str(conversation_id)),
                'project': redact_secrets(str(rows[0].get('project') or '')),
                'record_count': len(rows),
                'checksum': 'sha256:' + hashlib.sha256(text.encode()).hexdigest(),
            })

        # Obsidian resolves wiki links from the vault root, not from this file.
        for entry in files:
            entry['link'] = f"{target.relative_to(self.vault_root).as_posix()}/{entry['path']}"
        index_text = redact_secrets(index_markdown(day, timezone_name, records, files, coverage))
        manifest = {
            'version': '1.1.0',
            'date': day,
            'timezone': timezone_name,
            'window_utc': coverage['window_utc'],
            'generated_at': (generated_at or datetime.now().astimezone()).isoformat(),
            'redaction': {'enabled': True, 'note': REDACTION_NOTE},
            'coverage': coverage,
            'summary': {
                'records': len(records),
                'sessions': len(files),
                'by_source': {
                    source: sum(f['record_count'] for f in files if f['source'] == source)
                    for source in sorted({f['source'] for f in files})
                },
            },
            'files': files + [{
                'path': 'index.md', 'source': 'index', 'layer': 'index',
                'conversation_id': 'index', 'project': None,
                'record_count': len(records),
                'checksum': 'sha256:' + hashlib.sha256(index_text.encode()).hexdigest(),
            }],
        }
        manifest = redact_value(manifest)
        manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + '\n'

        if not dry_run:
            for path, text in pending:
                atomic_write(path, text)
            atomic_write(target / 'index.md', index_text)
            # Published last: any earlier failure leaves the previous manifest intact.
            atomic_write(target / 'manifest.json', manifest_text)
        return {
            'archive_dir': str(target), 'manifest_path': str(target / 'manifest.json'),
            'records': len(records), 'sessions': len(files), 'manifest': manifest,
            'dry_run': dry_run,
        }
