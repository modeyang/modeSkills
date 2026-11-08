"""Archive granted MemHub evidence for one local day."""
import argparse
import json
import sqlite3
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adapter import GrokBotAdapter, MemHubAdapter, get_day_utc_bounds
from .native_adapter import NativeJsonlAdapter, parse_native_root
from .writer import ArchiveWriter, verify_checksums


def _native_root_argument(value):
    try:
        return parse_native_root(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', help='Local date YYYY-MM-DD; defaults to today')
    parser.add_argument('--timezone', default='Asia/Shanghai')
    parser.add_argument('--output-dir', default='user-data/agent-archive')
    parser.add_argument('--memhub-db', help='MemHub SQLite database (optional)')
    parser.add_argument('--native-root', action='append', type=_native_root_argument,
                        metavar='SOURCE=PATH', help='Override one approved native root')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--verify-checksums', action='store_true')
    args = parser.parse_args(argv)
    native_roots = {}
    for source, path in args.native_root or []:
        if source in native_roots:
            parser.error(f'Duplicate --native-root source: {source}')
        native_roots[source] = path
    try:
        roots = dict(native_roots)
        tz = ZoneInfo(args.timezone)
        day = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
        start, end = get_day_utc_bounds(day, tz)
        if args.verify_checksums:
            target = ArchiveWriter(args.output_dir).archive_dir(day.isoformat())
            verify_checksums(target)
            print(json.dumps({'archive_dir': str(target), 'verified': True}) if args.json
                  else f'✅ Checksums verified: {target}')
            return 0
        if args.memhub_db:
            adapter = MemHubAdapter(args.memhub_db)
            memhub_snapshot, sessions = adapter.discover_sessions((day, tz))
            records = [record for session in sessions
                       for record in adapter.stream_records(session, (day, tz))]
            memhub_sources = memhub_snapshot['coverage']['sources']
            gaps = [f'Revoked grant excluded from MemHub: {source}.'
                    for source in sorted(memhub_snapshot['revoked_sources'])]
        else:
            records = []
            memhub_sources = {}
            gaps = ['MemHub not configured; no MemHub evidence was captured.']
        native_sources = {}
        if 'grokbot' in roots:
            adapter = GrokBotAdapter(roots['grokbot'])
            info, sessions = adapter.discover_sessions((day, tz))
            native_sources['grokbot'] = info
            records.extend(record for session in sessions
                           for record in adapter.stream_records(session, (day, tz)))
            if info['status'] != 'authorized' or any(info[k] for k in
                    ('unparseable_blobs', 'unknown_entries', 'unassignable_timestamp_count')):
                gaps.append('Grok Bot persistence has unavailable or unrecognized data; see native source counts.')
        else:
            gaps.append('Grok Bot not configured; no native Grok Bot data was captured.')

        native_snapshot = NativeJsonlAdapter(native_roots or None).snapshot_day_evidence(day, tz)
        records.extend(native_snapshot['records'])
        records.sort(key=lambda record: (record['timestamp'], record['source_id'],
                                         str(record['conversation_id']),
                                         str(record['source_ordinal']), record['evidence_id']))
        native_sources.update(native_snapshot['coverage_by_root'])
        gaps.extend(f'Native JSONL root unavailable: {source}.'
                    for source, info in sorted(native_snapshot['coverage_by_root'].items())
                    if info['status'] == 'missing_directory')
        if native_snapshot['coverage_by_root'].get('native_qoder', {}).get('unassignable_timestamp_count'):
            gaps.append('Qoder events have unassignable timestamps; see native source counts.')
        gaps.append('Only MemHub and configured native sources are covered; other sources are not archived.')
        snapshot = {'records': records, 'start_utc': start, 'end_utc': end,
                    'coverage': {'layers': {'memhub': {'sources': memhub_sources},
                                            'native': {'sources': native_sources}},
                                 'gaps': gaps}}
        result = ArchiveWriter(args.output_dir).write(day.isoformat(), args.timezone, snapshot,
                                                      dry_run=args.dry_run)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"{'DRY-RUN ' if args.dry_run else ''}{day} → {result['archive_dir']}")
            print(f"Records: {result['records']}  Sessions: {result['sessions']}")
            print('Source | Status | Records | Sessions')
            for layer in snapshot['coverage']['layers'].values():
                for source, info in sorted(layer['sources'].items()):
                    print(f"{source} | {info['status']} | {info['exported_records']} | {info['conversations']}")
        return 0
    except (OSError, ValueError, ZoneInfoNotFoundError, sqlite3.Error) as error:
        print(f'❌ archive failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
