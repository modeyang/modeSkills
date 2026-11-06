#!/usr/bin/env python3
"""Validate an agent-prepared review and write it to a private knowledge base."""
import argparse
import datetime as dt
import json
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


def prepare(payload):
    day = date_value(payload.get('date'))
    today = dt.datetime.now(SHANGHAI).date()
    if day > today or payload.get('trading_day') is not True:
        raise ValueError('future or non-trading day')
    snapshot = payload.get('snapshot')
    snapshot_valid(snapshot, day)
    if day < today:
        evidence = payload.get('historical_eod_evidence')
        if (not isinstance(evidence, dict) or evidence.get('date') != day.isoformat()
                or not all(isinstance(evidence.get(k), str) and evidence[k].strip()
                           for k in ('source', 'description'))):
            raise ValueError('historical end-of-day evidence required')
    outputs = payload.get('outputs')
    if not isinstance(outputs, dict) or set(outputs) != set(NAMES):
        raise ValueError('four output files are required')
    if not all(isinstance(outputs[n], str) and outputs[n].strip() for n in NAMES):
        raise ValueError('outputs must be non-empty text')
    try:
        holdings = json.loads(outputs['holdings.json'])
    except json.JSONDecodeError as exc:
        raise ValueError('holdings JSON is invalid') from exc
    if not isinstance(holdings, dict) or holdings.get('snapshot') != snapshot:
        raise ValueError('holdings JSON must contain the supplied snapshot unchanged')
    if ('account_updated_at' not in holdings
            or (holdings['account_updated_at'] is not None
                and (not isinstance(holdings['account_updated_at'], str)
                     or not holdings['account_updated_at'].strip()))
            or not isinstance(holdings.get('gaps'), list)
            or not all(isinstance(gap, str) and gap.strip() for gap in holdings['gaps'])):
        raise ValueError('holdings JSON requires account_updated_at and gaps')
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


def existing_date(daily):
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
            holdings = json.load(stream)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('latest holdings JSON is invalid') from exc
    if not isinstance(holdings, dict):
        raise ValueError('latest holdings JSON is invalid')
    snapshot_valid(holdings.get('snapshot'), day)
    return day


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
        raise ValueError('link update failed; previous links restored') from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError('input must be a JSON object')
        day, outputs = prepare(payload)
        daily = daily_path(args.root)
        previous = existing_date(daily)
        destination = daily / day.isoformat()
        destination.mkdir(mode=0o700)  # Never overwrite existing user files or a pre-existing directory.
        try:
            for name in NAMES:
                fd = os.open(destination / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                    stream.write(outputs[name])
            for name in NAMES:
                if (destination / name).read_text(encoding='utf-8') != outputs[name]:
                    raise ValueError('output verification failed; inspect date directory')
        except OSError as exc:
            raise ValueError('output write failed; inspect incomplete date directory') from exc
        if previous is None or previous <= day:
            update_links(daily, day)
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
