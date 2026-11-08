"""Archive granted MemHub evidence for one local day."""
import argparse
import json
import sqlite3
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adapter import MemHubAdapter, get_day_utc_bounds
from .native_adapter import NativeJsonlAdapter, parse_native_root
from .writer import ArchiveWriter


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
                        metavar='SOURCE=PATH', help='Override one approved native JSONL root')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    native_roots = {}
    for source, path in args.native_root or []:
        if source in native_roots:
            parser.error(f'Duplicate --native-root source: {source}')
        native_roots[source] = path
    try:
        tz = ZoneInfo(args.timezone)
        day = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
        start, end = get_day_utc_bounds(day, tz)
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

        native_snapshot = NativeJsonlAdapter(native_roots or None).snapshot_day_evidence(day, tz)
        records.extend(native_snapshot['records'])
        records.sort(key=lambda record: (record['timestamp'], record['source_id'],
                                         str(record['conversation_id']),
                                         str(record['source_ordinal']), record['evidence_id']))
        native_sources = native_snapshot['coverage_by_root']
        gaps.extend(f'Native JSONL root unavailable: {source}.'
                    for source, info in sorted(native_sources.items())
                    if info['status'] == 'missing_directory')
        gaps.append('Only MemHub and approved native JSONL sources are covered; other sources are not archived.')
        coverage = {
            'layers': {
                'memhub': {'sources': memhub_sources},
                'native_jsonl': {'sources': native_sources},
            },
            'gaps': gaps,
        }
        result = ArchiveWriter(args.output_dir).write(day.isoformat(), args.timezone, {
            'records': records, 'start_utc': start, 'end_utc': end, 'coverage': coverage,
        }, dry_run=args.dry_run)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"{'DRY-RUN ' if args.dry_run else ''}{day} → {result['archive_dir']}")
            print(f"Records: {result['records']}  Sessions: {result['sessions']}")
            print('Source | Status | Records | Sessions')
            for layer in coverage['layers'].values():
                for source, info in sorted(layer['sources'].items()):
                    print(f"{source} | {info['status']} | {info['exported_records']} | {info['conversations']}")
        return 0
    except (OSError, ValueError, ZoneInfoNotFoundError, sqlite3.Error) as error:
        print(f'❌ archive failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
