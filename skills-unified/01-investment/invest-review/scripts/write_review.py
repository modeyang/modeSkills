#!/usr/bin/env python3
"""Validate an agent-prepared review and write it to a private knowledge base.

Decoupled holdings architecture: Holdings are queried dynamically from portfolio-sync
(SQLite/Supabase); invest-review only writes research artifacts:
  - trades.md
  - trade_review.md
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
NAMES = ('trades.md', 'trade_review.md')


def date_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('invalid date')
    return dt.date.fromisoformat(value)


def json_load(stream):
    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError('non-finite JSON number')
        return number

    def reject_constant(value):
        raise ValueError('non-finite JSON number')

    return json.load(stream, parse_float=finite_float, parse_constant=reject_constant)


def evidence_valid(evidence, day):
    if (not isinstance(evidence, dict) or evidence.get('date') != day.isoformat()
            or not all(isinstance(evidence.get(k), str) and evidence[k].strip()
                       for k in ('source', 'description'))):
        raise ValueError('historical end-of-day evidence required')


def same_json(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def conflicts_valid(record):
    for key, expected in (('provenance', 'observed'), ('verification_status', 'observed'),
                          ('date_confirmed', True), ('snapshot_date_confirmed', True),
                          ('completeness', 'complete'), ('complete', True),
                          ('positions_are_calculated', False)):
        if key in record and not same_json(record[key], expected):
            raise ValueError('conflicting evidence: ' + key)
    if ('snapshot_date_status' in record
            and record['snapshot_date_status'] not in ('observed', 'confirmed')):
        raise ValueError('conflicting snapshot date status')
    for row in record.get('positions', []):
        marker = row.get('quantity_source') if isinstance(row, dict) else None
        if marker is not None and (not isinstance(marker, str) or any(
                word in marker.lower() for word in ('reconstruct', 'calculat', '重建', '推算'))):
            raise ValueError('conflicting quantity source')


def snapshot_valid(snapshot, day):
    if not isinstance(snapshot, dict):
        raise ValueError('snapshot missing')
    try:
        timestamp = dt.datetime.fromisoformat(snapshot['source_time'])
        fetched = dt.datetime.fromisoformat(snapshot['fetched_at'])
        valid = (timestamp.tzinfo is not None and fetched.tzinfo is not None
                 and timestamp.astimezone(SHANGHAI).date() == day
                 and snapshot['date'] == day.isoformat()
                 and snapshot['provenance'] == 'observed'
                 and snapshot['date_confirmed'] is True
                 and snapshot['completeness'] == 'complete'
                 and isinstance(snapshot['account'], dict)
                 and isinstance(snapshot['positions'], list)
                 and all(isinstance(row, dict) for row in snapshot['positions']))
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError('snapshot is not confirmed, complete and observed for target date')
    conflicts_valid(snapshot)
    account_id = snapshot.get('account_id')
    if not isinstance(account_id, str) or not account_id.strip():
        raise ValueError('snapshot account_id required')
    if 'account_id' in snapshot['account'] and snapshot['account']['account_id'] != account_id:
        raise ValueError('snapshot account ID mismatch')
    if any(not isinstance(row.get('code'), str) or not row['code'].strip() for row in snapshot['positions']):
        raise ValueError('snapshot positions require codes')


def prepare(payload):
    day = date_value(payload.get('date'))
    today = dt.datetime.now(SHANGHAI).date()
    if day > today or payload.get('trading_day') is not True:
        raise ValueError('future or non-trading day')
    snapshot = payload.get('snapshot')
    snapshot_valid(snapshot, day)
    if day < today or 'historical_eod_evidence' in payload:
        evidence_valid(payload.get('historical_eod_evidence'), day)
    outputs = payload.get('outputs')
    if not isinstance(outputs, dict) or set(outputs) != set(NAMES):
        raise ValueError('two output files (trades.md, trade_review.md) are required')
    if not all(isinstance(outputs[n], str) and outputs[n].strip() for n in NAMES):
        raise ValueError('outputs must be non-empty text')
    review = outputs['trade_review.md']
    for section in ('数据质量门', '结果评价', '过程评分', '事实', '计算', '推断', '流程改进'):
        if section not in review:
            raise ValueError('review missing required section: ' + section)
    if payload.get('result_reconciled') is not True and '结果：N/A（数据不可对账）' not in review:
        raise ValueError('unreconciled result must be N/A')
    if not isinstance(payload.get('result_reconciled'), bool):
        raise ValueError('result_reconciled must be boolean')
    return day, outputs


def daily_path(root):
    if not root.is_dir() or root.is_symlink() or root.resolve() != root.absolute():
        raise ValueError('knowledge base root must be an existing directory without symlink components')
    path = root
    for part in ('01_sources', 'research', 'daily'):
        path = path / part
        if path.is_symlink():
            raise ValueError('symlink in output directory')
        path.mkdir(exist_ok=True)
        if not path.is_dir():
            raise ValueError('invalid output directory')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = json_load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError('input must be a JSON object')
        day, outputs = prepare(payload)
        daily = daily_path(args.root)
        destination = daily / day.isoformat()
        if destination.is_symlink():
            raise ValueError('symlink in date directory')
        destination.mkdir(mode=0o700, exist_ok=True)
        if not destination.is_dir():
            raise ValueError('invalid date directory')
        created = []
        try:
            for name in NAMES:
                path = destination / name
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                created.append(path)
                with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                    stream.write(outputs[name])
            for name in NAMES:
                if (destination / name).read_text(encoding='utf-8') != outputs[name]:
                    raise ValueError('output verification failed')
        except (OSError, ValueError) as exc:
            try:
                for path in reversed(created):
                    path.unlink()
            except OSError as rollback:
                raise ValueError('output write and rollback failed; inspect date directory') from rollback
            raise ValueError('output write failed; created files removed') from exc
        print(json.dumps({'date': day.isoformat(), 'files': list(NAMES)}))
    except (ValueError, TypeError, OSError, json.JSONDecodeError) as exc:
        print(f'❌ {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
