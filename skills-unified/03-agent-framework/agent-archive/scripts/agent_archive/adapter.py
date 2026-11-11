"""Read-only, schema-bound fallback for OneMemory MemHub evidence.

The public MemHub API returns excerpts without stable time pagination, so this
module reads ``evidence``/``source_grants`` directly. It is bound to that schema
and must be revisited if OneMemory renames those columns/tables.
"""
import json
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# One fixed statement per authorized grant: the source filter is a bound parameter,
# so no identifier is ever interpolated into SQL.
SELECT_SOURCE = '''
    SELECT evidence_id, source_id, user_id, workspace, project, conversation_id,
           role, created_at, imported_at, verbatim, revision, source_ordinal,
           content_kind, content_hash
    FROM evidence
    WHERE user_id = :user_id
      AND source_id = :source_id
      AND (created_at IS NULL OR (created_at >= :min AND created_at <= :max)
           OR (imported_at >= :min AND imported_at <= :max))
'''


def parse_iso_utc(value):
    """Parse ISO-8601 with an explicit offset; naive values are unassignable."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace('Z', '+00:00'))
        return parsed.astimezone(ZoneInfo('UTC')) if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def get_day_utc_bounds(day, tz):
    """Half-open [start, end) local-day bounds converted to UTC."""
    return tuple(
        datetime.combine(d, time.min, tzinfo=tz).astimezone(ZoneInfo('UTC'))
        for d in (day, day + timedelta(days=1))
    )


def _new_info(status='authorized'):
    return {
        'status': status, 'raw_records_found': 0, 'exported_records': 0,
        'conversations': 0, 'fallback_timestamp_count': 0,
        'unassignable_timestamp_count': 0, 'excluded_by_grant': 0,
    }


class ArchiveAdapter(ABC):
    @abstractmethod
    def discover_sessions(self, window):
        """Discover session handles within a day window."""
        raise NotImplementedError

    @abstractmethod
    def stream_records(self, session, window):
        """Yield records for a discovered session and window."""
        raise NotImplementedError


class MemHubAdapter(ArchiveAdapter):
    def discover_sessions(self, window):
        # Capture all records in one transaction before returning any sessions.
        day, timezone = window
        snapshot = self.snapshot_day_evidence(day, timezone)
        sessions = {}
        for record in snapshot['records']:
            sessions.setdefault((record['source_id'], record['conversation_id']), []).append(record)
        return snapshot, list(sessions.values())

    def stream_records(self, session, window):
        return iter(session)

    def __init__(self, db_path):
        self.db_path = Path(db_path).expanduser().resolve()

    def _connect(self):
        conn = sqlite3.connect(self.db_path.as_uri() + '?mode=ro', uri=True)
        conn.row_factory = sqlite3.Row
        return conn

    def _grants(self, conn):
        rows = conn.execute('SELECT user_id, source_id, revoked_at FROM source_grants').fetchall()
        # Fail closed: a source with any revoked grant is excluded, even if another row is active.
        revoked = {r['source_id'] for r in rows if r['revoked_at'] is not None}
        authorized = {(r['user_id'], r['source_id']) for r in rows
                      if r['revoked_at'] is None and r['source_id'] not in revoked}
        return authorized, revoked

    def snapshot_day_evidence(self, target_date, tz):
        start, end = get_day_utc_bounds(target_date, tz)
        # SQL prefilter is deliberately wider than the day; Python applies the exact
        # half-open UTC boundaries so offset formats can never shift a record's day.
        window = {'min': (start - timedelta(days=2)).isoformat(),
                  'max': (end + timedelta(days=2)).isoformat()}
        conn = self._connect()
        try:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('BEGIN')
            authorized, revoked = self._grants(conn)
            coverage = {source: _new_info() for _, source in authorized}
            for source in revoked:
                coverage[source] = _new_info('revoked_grant_excluded')

            records = []
            # Only authorized user/source pairs are read; revoked rows are counted, never selected.
            for user_id, source in sorted(authorized):
                info = coverage[source]
                for row in conn.execute(SELECT_SOURCE, {'user_id': user_id, 'source_id': source,
                                                        **window}):
                    created = parse_iso_utc(row['created_at'])
                    fallback = created is None
                    ts = created or parse_iso_utc(row['imported_at'])
                    if ts is None:
                        info['unassignable_timestamp_count'] += 1
                        continue
                    if not start <= ts < end:
                        continue
                    info['raw_records_found'] += 1
                    info['fallback_timestamp_count'] += int(fallback)
                    records.append({
                        'evidence_id': row['evidence_id'], 'source_id': source,
                        'conversation_id': row['conversation_id'], 'project': row['project'],
                        'workspace': row['workspace'], 'role': row['role'],
                        'created_at': row['created_at'], 'imported_at': row['imported_at'],
                        'timestamp': ts, 'fallback_used': fallback,
                        'verbatim': row['verbatim'] or '', 'revision': row['revision'],
                        'source_ordinal': row['source_ordinal'], 'content_kind': row['content_kind'],
                        'content_hash': row['content_hash'],
                    })

            # Report what grants withheld without reading revoked content.
            for source in sorted(revoked):
                coverage[source]['excluded_by_grant'] = conn.execute(
                    'SELECT count(*) FROM evidence WHERE source_id = :source_id '
                    'AND (created_at IS NULL OR (created_at >= :min AND created_at <= :max) '
                    '     OR (imported_at >= :min AND imported_at <= :max))',
                    {'source_id': source, **window},
                ).fetchone()[0]

            records.sort(key=lambda r: (r['timestamp'], r['source_id'],
                                        str(r['conversation_id']), str(r['source_ordinal']),
                                        r['evidence_id']))
            for source, info in coverage.items():
                subset = [r for r in records if r['source_id'] == source]
                info['exported_records'] = len(subset)
                info['conversations'] = len({r['conversation_id'] for r in subset})
            conn.rollback()
            return {
                'records': records, 'start_utc': start, 'end_utc': end,
                'coverage': {'sources': coverage}, 'revoked_sources': revoked,
            }
        finally:
            conn.close()


class GrokBotAdapter(ArchiveAdapter):
    """Read the documented JSON fixture shape; unknown persistence formats are gaps."""

    def __init__(self, root):
        root = Path(root).expanduser()
        self.root = root if root.name == 'sand-client-persistence' else root / 'sand-client-persistence'

    def discover_sessions(self, window):
        start, end = get_day_utc_bounds(*window)
        info = {**_new_info(), 'unparseable_blobs': 0, 'unknown_entries': 0}
        sessions = []
        if not self.root.is_dir():
            info['status'] = 'root_unavailable'
            return info, sessions
        for blob in sorted(self.root.glob('*.blob')):
            try:
                if not blob.resolve().is_relative_to(self.root.resolve()):
                    raise ValueError('blob symlink escapes approved root')
                data = json.loads(blob.read_text(encoding='utf-8'))
                entries = data['value']['entries']
                if not isinstance(entries, list):
                    raise ValueError('entries is not an array')
            except (OSError, UnicodeError, ValueError, KeyError, TypeError):
                info['unparseable_blobs'] += 1
                continue
            records = []
            for ordinal, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    info['unknown_entries'] += 1
                    continue
                kind = entry.get('kind') or entry.get('type')
                message = entry.get('message')
                if not isinstance(message, dict):
                    message = {}
                role = entry.get('role') or message.get('type')
                if kind in ('scheduled_routine', 'routine'):
                    role = 'scheduled_routine'
                elif kind == 'event':
                    role = 'event'
                elif kind == 'user-attachment':
                    role = 'attachment'
                elif kind == 'send-message':
                    role = 'send-message'
                if role not in ('user', 'assistant', 'scheduled_routine', 'event', 'attachment', 'send-message'):
                    info['unknown_entries'] += 1
                    continue
                milliseconds = message.get('timestampMs', entry.get('timestampMs'))
                if isinstance(milliseconds, bool) or not isinstance(milliseconds, (int, float)):
                    info['unassignable_timestamp_count'] += 1
                    continue
                try:
                    timestamp = datetime.fromtimestamp(milliseconds / 1000, ZoneInfo('UTC'))
                except (ValueError, OverflowError, OSError):
                    info['unassignable_timestamp_count'] += 1
                    continue
                if not start <= timestamp < end:
                    continue

                content = message.get('content', entry.get('text', entry.get('content', '')))
                def text_parts(value):
                    if isinstance(value, str):
                        return [value]
                    if isinstance(value, list):
                        return [part for item in value for part in text_parts(item)]
                    if isinstance(value, dict):
                        text = value.get('text')
                        if isinstance(text, str):
                            return [text]
                        return [part for key in ('content', 'children')
                                for part in text_parts(value.get(key))]
                    return []
                text = '\n'.join(part for part in text_parts(content) if part)
                attachment_data = entry.get('attachments', [])
                if kind == 'user-attachment':
                    attachment_data = [entry]
                elif not attachment_data and isinstance(content, list):
                    attachment_data = [part for part in content if isinstance(part, dict)]
                if not isinstance(attachment_data, list):
                    info['unknown_entries'] += 1
                    attachment_data = []
                metadata = []
                for attachment in attachment_data:
                    if isinstance(attachment, dict):
                        reference = {k: v for k, v in attachment.items()
                                     if k in ('name', 'filename', 'file_name', 'alt',
                                              'mimeType', 'contentType', 'url', 'id', 'size', 'type')
                                     and isinstance(v, (str, int, float))
                                     and not (isinstance(v, str) and v.lower().startswith('data:'))}
                        if reference:
                            metadata.append(reference)
                    else:
                        info['unknown_entries'] += 1
                if role == 'event':
                    text = text or json.dumps({k: v for k, v in entry.items() if k != 'message'}, ensure_ascii=False)
                elif role == 'send-message' and not text and entry.get('widgetSkipped'):
                    text = 'widget skipped: ' + json.dumps({'message_type': message.get('type')}, ensure_ascii=False)
                if metadata:
                    text += ('\n' if text else '') + 'Attachments: ' + json.dumps(metadata, ensure_ascii=False)
                if not text:
                    info['unknown_entries'] += 1
                    continue
                records.append({
                    'evidence_id': f'{blob.name}:{ordinal}', 'source_id': 'grokbot',
                    'conversation_id': blob.name, 'project': '', 'role': role,
                    'created_at': timestamp.isoformat(), 'timestamp': timestamp,
                    'verbatim': text, 'source_ordinal': ordinal, 'layer': 'native',
                })
            if records:
                sessions.append(records)
        info['raw_records_found'] = info['exported_records'] = sum(map(len, sessions))
        info['conversations'] = len(sessions)
        return info, sessions

    def stream_records(self, session, window):
        return iter(session)
