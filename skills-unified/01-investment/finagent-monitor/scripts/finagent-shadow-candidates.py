#!/usr/bin/env python3
"""Observe completed FinAgent sources through the INVESTRAG push gate in dry-run."""
from __future__ import annotations

import argparse
import fcntl
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from dataclasses import asdict
from datetime import date, datetime
from importlib import import_module
from pathlib import Path

import yaml


def complete_sources(queue_db: Path, workflow_db: Path, since: date, until: date):
    with closing(sqlite3.connect(queue_db.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute('ATTACH DATABASE ? AS workflow', (workflow_db.resolve().as_uri() + '?mode=ro',))
        # Queue updated_at is written by SQLite CURRENT_TIMESTAMP (UTC).
        return db.execute('''
            SELECT q.raw_event_id, q.workflow_run_id, r.source_uri, s.output_ref
            FROM finagent_research_queue q
            LEFT JOIN workflow.runs r ON r.run_id=q.workflow_run_id AND r.status='succeeded'
            LEFT JOIN workflow.run_steps s ON s.id=(
                SELECT id FROM workflow.run_steps WHERE run_id=r.run_id AND step_name='extract'
                ORDER BY attempt DESC LIMIT 1
            ) AND s.status='success'
            WHERE q.status='complete' AND q.updated_at>=? AND q.updated_at<?
              AND substr(coalesce(q.workflow_run_id, ''), 1, 11)!='cluster_of_'
            ORDER BY q.updated_at, q.raw_event_id
        ''', (since.isoformat(), until.isoformat())).fetchall()


def metadata(path: Path) -> dict:
    match = re.match(r'\A---\n(.*?)\n---(?:\n|$)', path.read_text(encoding='utf-8'), re.DOTALL)
    value = yaml.safe_load(match[1]) if match else None
    if not isinstance(value, dict):
        raise ValueError('invalid source metadata')
    return value


def candidate_artifacts(row, kb_root: Path, workflow_root: Path) -> tuple[Path, dict, dict]:
    step = Path(row['output_ref'] or '').resolve()
    if not step.is_relative_to(workflow_root):
        raise ValueError('extract step outside workflow root')
    try:
        output = json.loads(step.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('unreadable extract step') from exc
    index_dir = kb_root / '01_sources/source_index/finagent'
    extracted_dir = kb_root / '01_sources/extracted/finagent'
    artifacts = [Path(name).resolve() for name in output['artifacts']]
    index = next(path for path in artifacts if path.is_relative_to(index_dir))
    meta = metadata(index)
    extracted = (kb_root / meta['extracted_path']).resolve()
    if (meta.get('workflow_status') != 'source_processing_complete' or extracted.stem != index.stem
            or not extracted.is_relative_to(extracted_dir) or extracted not in artifacts):
        raise ValueError('source artifacts do not match the completed extract step')
    return index, meta, metadata(extracted)


def source_context(path, index, extracted, config, now, build_signal_context):
    source_time = index.get('publish_time')
    try:
        published = datetime.fromisoformat(str(source_time))
        published = published.astimezone(now.tzinfo) if published.tzinfo else published.replace(tzinfo=now.tzinfo)
    except ValueError:
        published = None
    fields = {key: extracted.get(key) or index.get(key)
              for key in ('signal_tier', 'rating', 'grade', 'signal_targets', 'companies')}
    fields.update(date=published.date().isoformat() if published else None, source=index.get('origin_url'))

    def build():
        text = '---\n' + yaml.safe_dump(fields, allow_unicode=True, width=4096) + '---\n'
        return build_signal_context(path, text, config, now)

    ctx = build()
    if not ctx.targets:
        derived = extracted.get('derived_tickers') or {}
        fields['companies'] = [item['code'] for key in ('T1', 'T2') for item in derived.get(key, [])
                               if isinstance(item, dict) and item.get('code')]
        ctx = build()
    return ctx, published.isoformat() if published else None


def evaluate(row, source, ctx, published, config, provider, now, gate, market, logger):
    entry = {
        'shadow_candidate': True, 'candidate_source': source,
        'candidate_rating': ctx.tier, 'candidate_targets': [asdict(target) for target in ctx.targets],
        'source_time': published, 'signal_date': ctx.signal_date, 'logged_at': now.isoformat(),
        'raw_event_id': row['raw_event_id'], 'workflow_run_id': row['workflow_run_id'],
        'event_type': 'rejected_candidate', 'reason_categories': [], 'market_state': None,
        'determinate': False, 'dry_run': True, 'pushed': False, 'feishu_calls': 0, 'targets_metrics': [],
    }
    if not ctx.admitted:
        entry['reason_categories'].append('rating_below_threshold')
    if not ctx.targets:
        entry['reason_categories'].append('target_parse_failed')
    if not published:
        entry['reason_categories'].append('missing_source_time')
    if entry['reason_categories']:
        return entry

    mixed_boards = len({target.board_limit for target in ctx.targets}) > 1
    missing_reasons: dict[str, str] = {}

    class ClosedObservation:
        def get_t0_snapshot(self, code, suffix, signal_date, now):
            day = date.fromisoformat(signal_date)
            if mixed_boards:
                reason = 'cross_board'
            elif day > now.date() or (day == now.date() and now.time() < market.ARCHIVE_TIME):
                reason = 'market_not_closed'
            else:
                bars = market.closed_bars(provider.get_kline(code, suffix, signal_date, now) or [], now)
                position = next((i for i, bar in enumerate(bars) if bar[0] == signal_date), None)
                if position is not None:
                    snapshot = market.closed_snapshot(code, suffix, bars, position)
                    if snapshot is not None:
                        return snapshot
                    bar = bars[position]
                    reason = 'halted' if len(bar) > 5 and re.fullmatch(r'0+(?:\.0+)?', str(bar[5])) else 'missing_kline'
                else:
                    benchmark = market.closed_bars(provider.get_kline('000001', 'SH', signal_date, now) or [], now)
                    if not any(bar[0] == signal_date for bar in benchmark):
                        reason = ('no_trading_session' if benchmark and benchmark[0][0] < signal_date < benchmark[-1][0]
                                  else 'missing_kline')
                    else:
                        # A gap inside the stock series on a confirmed market session.
                        reason = 'halted' if bars and bars[0][0] < signal_date < bars[-1][0] else 'missing_kline'
            missing_reasons[code] = reason
            return None

    result = gate.evaluate_push_gates(ctx, config, ClosedObservation(), collect_all=True)
    for metric in result.targets_metrics:
        metric['rule'] = missing_reasons.get(metric['code'], metric['rule'])
    reasons = sorted(set(missing_reasons.values()))
    if not result.targets_metrics:
        reasons.append('market_gate_error')
    states = {'allow': 'unreacted', 'defer': 'gray', 'veto': 'reacting'}
    audit = logger.entry(ctx, result, pushed=False, event_type='shadow_candidate', push_result='not_attempted')
    entry.update(audit, reason_categories=reasons, determinate=not reasons,
                 market_state='gray' if reasons else states[result.shadow_verdict])
    return entry


def run(args, now=None):
    sys.path.insert(0, str(args.library.resolve() / 'scripts/harness/adapters'))
    market = import_module('market_data')
    gate = import_module('push_gate')

    now = market.market_time(now)
    root = args.kb_root.resolve()
    log_path = args.log.resolve()
    if (log_path.name != 'gate_decisions.jsonl' or log_path.is_relative_to(root)
            or log_path in {args.queue_db.resolve(), args.workflow_db.resolve()}):
        raise ValueError('log must be gate_decisions.jsonl outside the knowledge root and databases')
    config = gate.default_config()
    config['global']['dry_run'] = True
    # FinAgent also has non-tweet sources. Observe each admitted candidate.
    config['gates']['market_reaction_gate']['tweet_only'] = False
    provider = market.MarketDataProvider(config['market_data'])
    logger = gate.DecisionLogger(config, root)
    rows = complete_sources(args.queue_db, args.workflow_db, args.since, args.until)
    written = duplicates = 0
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a+', encoding='utf-8') as stream:
        # Lock the log itself so dedup and append are one operation for concurrent shadow runs.
        fcntl.flock(stream, fcntl.LOCK_EX)
        stream.seek(0)
        seen = {(entry['candidate_source'], entry['signal_date']) for entry in shadow_entries(stream, strict=True)}
        for row in rows:
            try:
                path, index, extracted = candidate_artifacts(row, root, args.workflow_db.resolve().parent)
            except (OSError, ValueError, TypeError, KeyError, StopIteration, yaml.YAMLError):
                path = Path(str(row['source_uri'] or row['raw_event_id']))
                index, extracted = {'source_id': str(path)}, {}
                artifact_missing = True
            else:
                artifact_missing = False
            # Compute the source key before any market access to make replays side-effect free.
            source = str(index.get('origin_url') or index.get('source_id') or path.stem)
            ctx, published = source_context(path, index, extracted, config, now, gate.build_signal_context)
            key = (source, ctx.signal_date)
            if key in seen:
                duplicates += 1
                continue
            entry = evaluate(row, source, ctx, published, config, provider, now, gate, market, logger)
            if artifact_missing:
                entry['reason_categories'] = ['source_artifacts_unavailable']
            stream.write(json.dumps(entry, ensure_ascii=False, allow_nan=False) + '\n')
            stream.flush()
            seen.add(key)
            written += 1
    return {'queue_rows': len(rows), 'written': written, 'duplicates': duplicates,
            'dry_run': True, 'feishu_calls': 0, 'log': str(log_path)}


def shadow_entries(stream, *, strict=False):
    for line in stream:
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            # A concurrent writer can leave an incomplete last line during a report.
            if not strict and not line.endswith('\n'):
                continue
            raise
        if entry.get('shadow_candidate') is True:
            yield entry


def report(log_path: Path, since: date | None = None) -> dict:
    with log_path.open(encoding='utf-8') as stream:
        entries = [entry for entry in shadow_entries(stream)
                   if since is None or entry['logged_at'][:10] >= since.isoformat()]
    evaluated = [entry for entry in entries if entry['event_type'] == 'shadow_candidate']
    determinate = [entry for entry in evaluated if entry['determinate']]
    states = ('unreacted', 'gray', 'reacting')
    reasons = Counter(reason for entry in entries for reason in entry['reason_categories'])
    sample_fields = ('raw_event_id', 'candidate_source', 'candidate_rating', 'candidate_targets',
                     'source_time', 'market_state', 'reason_categories', 'targets_metrics')
    samples = sorted(evaluated, key=lambda entry: (entry['determinate'], entry['logged_at']), reverse=True)
    return {'candidates': len(entries), 'evaluated': len(evaluated), 'determinate': len(determinate),
            'rejected': len(entries) - len(evaluated), 'indeterminate': len(evaluated) - len(determinate),
            'three_states': {state: sum(entry['market_state'] == state for entry in evaluated) for state in states},
            'determinate_states': {state: sum(entry['market_state'] == state for entry in determinate) for state in states},
            'reason_categories': reasons, 'feishu_calls': sum(entry['feishu_calls'] for entry in entries),
            'sample_shortfall': max(0, 5 - len(samples)),
            'samples': [{field: entry[field] for field in sample_fields} for entry in samples[:5]]}


def main():
    sys.dont_write_bytecode = True
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    collect = commands.add_parser('collect')
    for flag in ('library', 'kb-root', 'queue-db', 'workflow-db', 'log'):
        collect.add_argument('--' + flag, type=Path, required=True)
    collect.add_argument('--since', type=date.fromisoformat, required=True, help='inclusive queue completion date in UTC')
    collect.add_argument('--until', type=date.fromisoformat, default=date.max, help='exclusive queue completion date in UTC')
    summary = commands.add_parser('report')
    summary.add_argument('--log', type=Path, required=True)
    summary.add_argument('--since', type=date.fromisoformat, help='inclusive observation date in Asia/Shanghai')
    args = parser.parse_args()
    result = run(args) if args.command == 'collect' else report(args.log, args.since)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
