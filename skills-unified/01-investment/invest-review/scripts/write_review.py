#!/usr/bin/env python3
"""Validate an agent-prepared review and write it to a private knowledge base."""
import argparse
import datetime as dt
import io
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
NAMES = ('holdings.md', 'holdings.json', 'trades.md', 'trade_review.md')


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


def same_json(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(right, sort_keys=True, allow_nan=False)


def holdings_valid(holdings, snapshot, day, evidence):
    if not isinstance(holdings, dict) or not same_json(holdings.get('snapshot'), snapshot):
        raise ValueError('holdings JSON must contain the supplied snapshot unchanged')
    conflicts_valid(holdings)
    for key in ('source_time', 'fetched_at', 'provenance', 'date_confirmed',
                'completeness', 'verification_status'):
        if key in holdings and (key not in snapshot or not same_json(holdings[key], snapshot[key])):
            raise ValueError('holdings JSON has inconsistent ' + key)
    account = dict(snapshot['account'])
    account_id = snapshot.get('account_id')
    if not isinstance(account_id, str) or not account_id.strip():
        raise ValueError('snapshot account_id required')
    if 'account_id' in account and account['account_id'] != account_id:
        raise ValueError('snapshot account ID mismatch')
    account['account_id'] = account_id
    if 'account_id' in holdings and holdings['account_id'] != account_id:
        raise ValueError('holdings account ID mismatch')
    for key, value in (('date', day.isoformat()), ('account', account),
                       ('positions', snapshot['positions']), ('snapshot_date_confirmed', True)):
        if key not in holdings or not same_json(holdings[key], value):
            raise ValueError('holdings JSON has inconsistent ' + key)
    if not isinstance(holdings.get('source'), str) or not holdings['source'].strip():
        raise ValueError('holdings JSON requires source')
    try:
        query = dt.datetime.fromisoformat(holdings['query_time'])
        fetched = dt.datetime.fromisoformat(snapshot['fetched_at'])
        if query.utcoffset() is None or query == fetched:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ValueError('a separate timezone-aware query_time is required') from None
    if evidence is not None and not same_json(holdings.get('historical_eod_evidence'), evidence):
        raise ValueError('holdings JSON must retain historical end-of-day evidence')
    if ('account_updated_at' not in holdings
            or (holdings['account_updated_at'] is not None
                and (not isinstance(holdings['account_updated_at'], str)
                     or not holdings['account_updated_at'].strip()))
            or not isinstance(holdings.get('gaps'), list)
            or not all(isinstance(gap, str) and gap.strip() for gap in holdings['gaps'])):
        raise ValueError('holdings JSON requires account_updated_at and gaps')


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
        raise ValueError('four output files are required')
    if not all(isinstance(outputs[n], str) and outputs[n].strip() for n in NAMES):
        raise ValueError('outputs must be non-empty text')
    try:
        holdings = json_load(io.StringIO(outputs['holdings.json']))
    except json.JSONDecodeError as exc:
        raise ValueError('holdings JSON is invalid') from exc
    holdings_valid(holdings, snapshot, day, payload.get('historical_eod_evidence'))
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


def existing_date(daily, incoming_day):
    links = [daily / 'latest_holdings.md', daily / 'latest_holdings.json']
    if not any(os.path.lexists(p) for p in links):
        return None
    if not all(p.is_symlink() for p in links):
        raise ValueError('latest entries must both be symlinks or both absent')
    targets = [os.readlink(p) for p in links]
    matches = [re.fullmatch(r'(\d{4}-\d{2}-\d{2})/' + re.escape(name), target)
               for name, target in zip(NAMES[:2], targets, strict=True)]
    if matches[0] is None or matches[1] is None or matches[0].group(1) != matches[1].group(1):
        raise ValueError('latest links are inconsistent or unsafe')
    day = date_value(matches[0].group(1))
    directory = daily / day.isoformat()
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('latest directory is invalid')
    for name in NAMES[:2]:
        if (directory / name).is_symlink() or not (directory / name).is_file():
            raise ValueError('latest target is invalid')
    try:
        with (directory / 'holdings.json').open(encoding='utf-8') as stream:
            holdings = json_load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('latest holdings JSON is invalid') from exc
    if not isinstance(holdings, dict):
        raise ValueError('latest holdings JSON is invalid')
    if day > dt.datetime.now(SHANGHAI).date():
        raise ValueError('latest holdings date is in the future')
    if holdings.get('date') != day.isoformat():
        raise ValueError('latest holdings date is inconsistent')
    if day < incoming_day:
        records = [holdings]
        if 'snapshot' in holdings:
            if not isinstance(holdings['snapshot'], dict) or holdings['snapshot'].get('date') != day.isoformat():
                raise ValueError('latest snapshot date is inconsistent')
            records.append(holdings['snapshot'])
        for record in records:
            if ('account' in record and not isinstance(record['account'], dict)) or (
                    'positions' in record and (not isinstance(record['positions'], list)
                    or not all(isinstance(row, dict) for row in record['positions']))):
                raise ValueError('latest holdings structure is invalid')
            if 'source_time' in record:
                try:
                    timestamp = dt.datetime.fromisoformat(record['source_time'])
                    if timestamp.utcoffset() is None or timestamp.astimezone(SHANGHAI).date() != day:
                        raise ValueError
                except (TypeError, ValueError):
                    raise ValueError('latest source time is inconsistent') from None
            conflicts_valid(record)
        if 'historical_eod_evidence' in holdings:
            evidence_valid(holdings['historical_eod_evidence'], day)
        if 'snapshot' in holdings:
            snapshot = holdings['snapshot']
            for key in ('positions', 'account_id', 'source_time', 'fetched_at', 'provenance',
                        'date_confirmed', 'completeness', 'verification_status'):
                if key in holdings and key in snapshot and not same_json(holdings[key], snapshot[key]):
                    raise ValueError('latest holdings has inconsistent ' + key)
            if 'account' in holdings and 'account' in snapshot:
                account = holdings['account']
                source_account = snapshot['account']
                if (not isinstance(account, dict) or not isinstance(source_account, dict)
                        or any(key not in account or not same_json(account[key], value)
                               for key, value in source_account.items())
                        or ('account_id' in account and 'account_id' in snapshot
                            and account['account_id'] != snapshot['account_id'])):
                    raise ValueError('latest holdings has inconsistent account')
        return day
    if day < dt.datetime.now(SHANGHAI).date() or 'historical_eod_evidence' in holdings:
        evidence_valid(holdings.get('historical_eod_evidence'), day)
    conflicts_valid(holdings)
    if 'snapshot' not in holdings:
        snapshot = dict(holdings)
        snapshot['date_confirmed'] = holdings.get('snapshot_date_confirmed')
        snapshot_valid(snapshot, day)
    else:
        snapshot = holdings['snapshot']
        snapshot_valid(snapshot, day)
        holdings_valid(holdings, snapshot, day, holdings.get('historical_eod_evidence'))
    return day


class LinksRestoredError(ValueError):
    pass


def update_links(daily, day):
    # Each rename is atomic; rollback is best effort if the second rename fails.
    previous = {name: os.readlink(daily / name) if (daily / name).is_symlink() else None
                for name in ('latest_holdings.md', 'latest_holdings.json')}
    changed = []
    try:
        for name, target in zip(previous, NAMES[:2], strict=True):
            with tempfile.TemporaryDirectory(prefix='.latest-', dir=daily) as tmp:
                staged = Path(tmp) / 'link'
                staged.symlink_to(f'{day.isoformat()}/{target}')
                os.replace(staged, daily / name)
                changed.append(name)
    except OSError as exc:
        try:
            for name in reversed(changed):
                old = previous[name]
                if old is None:
                    (daily / name).unlink()
                else:
                    with tempfile.TemporaryDirectory(prefix='.latest-', dir=daily) as tmp:
                        staged = Path(tmp) / 'link'
                        staged.symlink_to(old)
                        os.replace(staged, daily / name)
        except OSError as rollback:
            raise ValueError('link update and rollback failed; inspect both links') from rollback
        raise LinksRestoredError('link update failed; previous links restored') from exc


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
        previous = existing_date(daily, day)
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
        if previous is None or previous <= day:
            try:
                update_links(daily, day)
            except LinksRestoredError as exc:
                try:
                    for path in reversed(created):
                        path.unlink()
                except OSError as rollback:
                    raise ValueError('links restored but output rollback failed; inspect date directory') from rollback
                raise ValueError('link update failed; previous links restored and created files removed') from exc
            status = 'updated'
        else:
            status = 'preserved newer links'
        print(json.dumps({'date': day.isoformat(), 'files': list(NAMES), 'latest': status}))
    except (ValueError, TypeError, OSError, json.JSONDecodeError) as exc:
        print(f'❌ {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
