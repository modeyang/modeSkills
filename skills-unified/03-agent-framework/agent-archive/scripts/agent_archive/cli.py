"""Archive granted MemHub evidence for one local day."""
import argparse
from datetime import date, datetime
import json
import sqlite3
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adapter import GrokBotAdapter, MemHubAdapter, get_day_utc_bounds
from .writer import ArchiveWriter, verify_checksums


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', help='Local date YYYY-MM-DD; defaults to today')
    parser.add_argument('--timezone', default='Asia/Shanghai')
    parser.add_argument('--output-dir', default='user-data/agent-archive')
    parser.add_argument('--memhub-db', help='MemHub SQLite database (optional)')
    parser.add_argument('--native-root', action='append', default=[], metavar='SOURCE=PATH')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--verify-checksums', action='store_true')
    args = parser.parse_args(argv)
    try:
        roots = {}
        for root in args.native_root:
            source, separator, path = root.partition('=')
            if not separator or source != 'grokbot' or not path or source in roots:
                raise ValueError('native root must be a unique grokbot=PATH')
            roots[source] = path
        tz = ZoneInfo(args.timezone)
        day = date.fromisoformat(args.date) if args.date else datetime.now(tz).date()
        if args.verify_checksums:
            target = ArchiveWriter(args.output_dir).archive_dir(day.isoformat())
            verify_checksums(target)
            print(json.dumps({'archive_dir': str(target), 'verified': True}) if args.json
                  else f'✅ Checksums verified: {target}')
            return 0
        if args.memhub_db:
            adapter = MemHubAdapter(args.memhub_db)
            snapshot, sessions = adapter.discover_sessions((day, tz))
            snapshot['records'] = [record for session in sessions
                                   for record in adapter.stream_records(session, (day, tz))]
            sources = snapshot['coverage']['sources']
            gaps = [f'Revoked grant excluded from MemHub: {source}.'
                    for source in sorted(snapshot['revoked_sources'])]
        else:
            start, end = get_day_utc_bounds(day, tz)
            snapshot = {'records': [], 'start_utc': start, 'end_utc': end}
            sources = {}
            gaps = ['MemHub not configured; no evidence was captured.']
        native_sources = {}
        if 'grokbot' in roots:
            adapter = GrokBotAdapter(roots['grokbot'])
            info, sessions = adapter.discover_sessions((day, tz))
            native_sources['grokbot'] = info
            snapshot['records'].extend(record for session in sessions
                                       for record in adapter.stream_records(session, (day, tz)))
            if info['status'] != 'authorized' or any(info[k] for k in
                    ('unparseable_blobs', 'unknown_entries', 'unassignable_timestamp_count')):
                gaps.append('Grok Bot persistence has unavailable or unrecognized data; see native source counts.')
        else:
            gaps.append('Grok Bot not configured; no native Grok Bot data was captured.')
        gaps.append('Other native sources are not archived.')
        snapshot['coverage'] = {'layers': {'memhub': {'sources': sources},
                                            'native': {'sources': native_sources}}, 'gaps': gaps}
        result = ArchiveWriter(args.output_dir).write(day.isoformat(), args.timezone, snapshot,
                                                     dry_run=args.dry_run)
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(f"{'DRY-RUN ' if args.dry_run else ''}{day} → {result['archive_dir']}")
            print(f"Records: {result['records']}  Sessions: {result['sessions']}")
            print('Source | Status | Records | Sessions')
            for source, info in sorted(sources.items()):
                print(f"{source} | {info['status']} | {info['exported_records']} | {info['conversations']}")
        return 0
    except (OSError, ValueError, ZoneInfoNotFoundError, sqlite3.Error) as error:
        print(f'❌ archive failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
