"""Archive granted MemHub evidence for one local day."""
import argparse
import json
import sqlite3
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .adapter import GrokBotAdapter, MemHubAdapter, get_day_utc_bounds
from .gemini_clients import (
    DEFAULT_GEMINI_ROOTS,
    AntigravityAdapter,
    GeminiAppAdapter,
)
from .magpie_memory import snapshot_memory
from .native_adapter import (
    DEFAULT_MAGPIE_MEMORY_ROOT,
    DEFAULT_NATIVE_ROOTS,
    NativeJsonlAdapter,
    parse_native_root,
)
from .orca_adapter import DEFAULT_ORCA_ROOT, OrcaAgyAdapter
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
    parser.add_argument('--output-dir', default='~/.agent-dailogues')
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
        roots = dict(native_roots) or {**DEFAULT_NATIVE_ROOTS, **DEFAULT_GEMINI_ROOTS,
                                       'magpie-memory': DEFAULT_MAGPIE_MEMORY_ROOT,
                                       'orca': DEFAULT_ORCA_ROOT}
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

        for name, adapter_class in (('agy', AntigravityAdapter), ('gemini-app', GeminiAppAdapter)):
            if name in roots:
                part = adapter_class(roots[name]).snapshot_day_evidence(day, tz)
                native_sources.update(part['coverage_by_root'])
                records.extend(part['records'])
            elif not native_roots:
                gaps.append(f'{name} not configured; no native {name} data was captured.')

        if 'magpie-memory' in roots:
            part = snapshot_memory(roots['magpie-memory'], day, tz)
            native_sources.update(part['coverage_by_root'])
            records.extend(part['records'])

        if 'orca' in roots:
            part = OrcaAgyAdapter(roots['orca']).snapshot_day_evidence(day, tz)
            native_sources.update(part['coverage_by_root'])
            records.extend(part['records'])
        elif not native_roots:
            gaps.append('orca not configured; no native orca data was captured.')

        # JSONL roots only; the other sources use their own adapters.
        jsonl_roots = {name: path for name, path in roots.items()
                       if name not in DEFAULT_GEMINI_ROOTS and name not in ('grokbot', 'magpie-memory', 'orca')}
        native_snapshot = NativeJsonlAdapter(jsonl_roots).snapshot_day_evidence(day, tz)
        records.extend(native_snapshot['records'])
        records.sort(key=lambda record: (record['timestamp'], record['source_id'],
                                         str(record['conversation_id']),
                                         str(record['source_ordinal']), record['evidence_id']))
        native_sources.update(native_snapshot['coverage_by_root'])
        gaps.extend(f'Native root unavailable: {source}.'
                    for source, info in sorted(native_sources.items())
                    if info['status'] == 'missing_directory')
        for source in ('native_magpie_conversations', 'native_magpie_memory'):
            info = native_sources.get(source, {})
            if info.get('unassignable_timestamp_count'):
                gaps.append(f'{source} records have unassignable timestamps.')
            if info.get('changed_file_cutoffs'):
                gaps.append(f'{source} files changed or have partial tails; see changed_file_cutoffs.')
        if native_snapshot['coverage_by_root'].get('native_qoder', {}).get('unassignable_timestamp_count'):
            gaps.append('Qoder events have unassignable timestamps; see native source counts.')
        antigravity = native_sources.get('native_agy', {})
        if antigravity.get('unrecognized_steps') or antigravity.get('unassignable_timestamp_count'):
            gaps.append('Antigravity steps without decodable text or time; see native source counts.')
        if antigravity.get('unreadable_conversations'):
            gaps.append('Antigravity conversations could not be opened; see native source counts.')
        orca = native_sources.get('native_orca', {})
        if orca.get('unassignable_timestamp_count'):
            gaps.append('Orca transcript records have unassignable timestamps; see native source counts.')
        if orca.get('changed_file_cutoffs'):
            gaps.append('Orca transcript files changed or have partial tails; see changed_file_cutoffs.')
        if orca.get('truncated_fields_unrecovered'):
            gaps.append('Orca transcript truncated_fields could not be restored from transcript_full.jsonl; see native source counts.')
        if 'native_gemini_app' in native_sources:
            gaps.append('Gemini app message bodies are stored encrypted (ZENCRYPTEDPROTOBYTES); '
                        'only chat and message metadata was counted, no content was archived.')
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
