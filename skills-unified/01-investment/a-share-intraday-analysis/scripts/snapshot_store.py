#!/usr/bin/env python3
"""Persist public observation snapshots and project comparable changes offline."""
import hashlib
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ENV_DIR = 'A_SHARE_INTRADAY_SNAPSHOT_DIR'
VERSION = 1
BEIJING = timezone(timedelta(hours=8))
SCOPE_KEYS = ('universe_id', 'coverage', 'window', 'sample_count')
MARKET_KEYS = ('limit_up', 'limit_down', 'turnover')
BREADTH_KEYS = ('up', 'down', 'flat', 'median_pct', 'up_ratio')
PARTICIPATION_KEYS = ('assessment', 'up', 'down', 'flat')
NUMERIC_KEYS = frozenset(('sample_count', 'limit_up', 'limit_down', 'turnover', 'up', 'down',
                          'flat', 'median_pct', 'up_ratio', 'change_pct'))
TEXT_KEYS = frozenset(('universe_id', 'coverage', 'window', 'assessment'))


def parse_time(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f'{field} must be an ISO timestamp with timezone')
    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f'{field} must be an ISO timestamp with timezone') from exc
    if result.tzinfo is None:
        raise ValueError(f'{field} must include timezone')
    return result.astimezone(BEIJING)


def number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def clean_scalars(source: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    output = {}
    for key in keys:
        if key not in source:
            continue
        value = source[key]
        if key in NUMERIC_KEYS and not number(value):
            raise ValueError(f'{key} must be a finite number')
        if key in TEXT_KEYS and not isinstance(value, str):
            raise ValueError(f'{key} must be a string')
        if key not in NUMERIC_KEYS | TEXT_KEYS:
            raise ValueError(f'{key} has no scalar type contract')
        output[key] = value
    return output


def clean_named(items: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    output = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get('name'), str) and item['name']:
            cleaned: dict[str, Any] = {'name': item['name']}
            cleaned.update(clean_scalars(item, keys))
            output.append(cleaned)
    return output


def clean_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError('observation must be an object')
    as_of = parse_time(data.get('as_of'), 'as_of')
    quote_time = parse_time(data.get('quote_time'), 'quote_time')
    day = data.get('trading_day')
    if not isinstance(day, str) or as_of.date().isoformat() != day:
        raise ValueError('trading_day must match as_of date')
    if quote_time.date() != as_of.date() or quote_time > as_of:
        raise ValueError('quote_time must be current day and no later than as_of')
    for field in ('source', 'caliber', 'phase'):
        if not isinstance(data.get(field), str) or not data[field]:
            raise ValueError(f'{field} is required')
    scope = clean_scalars(data.get('sample_scope'), SCOPE_KEYS)
    if not scope.get('universe_id') or not scope.get('coverage'):
        raise ValueError('sample_scope requires universe_id and coverage')
    raw_codes = data.get('sample_scope', {}).get('members', data.get('sample_scope', {}).get('constituent_codes'))
    if not isinstance(raw_codes, list) or any(not isinstance(code, str) or not code.strip() for code in raw_codes):
        raise ValueError('sample_scope requires constituent codes')
    codes = sorted({''.join(code.split()).upper() for code in raw_codes})
    scope['constituent_fingerprint'] = hashlib.sha256(
        json.dumps(codes, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
    market: dict[str, Any] = data['market'] if isinstance(data.get('market'), dict) else {}
    themes: list[Any] = data['themes'] if isinstance(data.get('themes'), list) else []
    safe_market = clean_scalars(market, MARKET_KEYS)
    safe_market['indices'] = clean_named(market.get('indices'), ('change_pct',))
    safe_market['breadth'] = clean_scalars(market.get('breadth'), BREADTH_KEYS)
    safe_themes = []
    for item in themes:
        if isinstance(item, dict) and isinstance(item.get('name'), str) and item['name']:
            theme: dict[str, Any] = {'name': item['name']}
            theme.update(clean_scalars(item, ('change_pct', 'coverage')))
            theme['participation'] = clean_scalars(item.get('participation'), PARTICIPATION_KEYS)
            safe_themes.append(theme)
    # Strict allowlists keep account, holdings and arbitrary nested data out of storage.
    return {'as_of': data['as_of'], 'trading_day': day, 'phase': data['phase'],
            'quote_time': data['quote_time'], 'source': data['source'], 'caliber': data['caliber'],
            'sample_scope': scope, 'market': safe_market, 'themes': safe_themes}


def repository_root() -> Path | None:
    for parent in Path(__file__).resolve().parents:
        if (parent / 'skills-unified').is_dir() and (parent / 'CHANGELOG.md').is_file():
            return parent
    return None


def store_dir() -> Path:
    default = Path.home() / '.a-share-intraday-analysis' / 'snapshots'
    raw = os.environ.get(ENV_DIR)
    path = Path(raw).expanduser().resolve() if raw else default.resolve()
    root = repository_root()
    if root is not None and (path == root or root in path.parents):
        raise ValueError(f'snapshot directory must be outside the repository: {root}')
    return path


def valid_stored(item: Any, day: str) -> bool:
    if not isinstance(item, dict):
        return False
    try:
        as_of = parse_time(item.get('as_of'), 'as_of')
        quote = parse_time(item.get('quote_time'), 'quote_time')
    except ValueError:
        return False
    return (item.get('trading_day') == day and as_of.date().isoformat() == day
            and quote.date() == as_of.date() and quote <= as_of
            and all(isinstance(item.get(key), str) and item[key] for key in ('source', 'caliber', 'phase'))
            and isinstance(item.get('sample_scope'), dict) and item['sample_scope']
            and isinstance(item['sample_scope'].get('constituent_fingerprint'), str)
            and len(item['sample_scope']['constituent_fingerprint']) == 64
            and isinstance(item.get('market'), dict) and isinstance(item.get('themes'), list))


def load(path: Path, day: str) -> tuple[list[dict[str, Any]], bool]:
    if not path.is_file():
        return [], False
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return [], True
    if (not isinstance(payload, dict) or payload.get('version') != VERSION
            or payload.get('trading_day') != day or not isinstance(payload.get('observations'), list)):
        return [], True
    valid = [item for item in payload['observations'] if valid_stored(item, day)]
    return valid, len(valid) != len(payload['observations'])


def comparability_gaps(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    gaps = []
    for key, label in (('source', 'source_changed'), ('caliber', 'caliber_changed'),
                       ('phase', 'phase_changed'), ('trading_day', 'trading_day_changed')):
        if before.get(key) != after.get(key):
            gaps.append(f"{label}: {before.get(key)!r} -> {after.get(key)!r}")
    for key in sorted(set(before.get('sample_scope', {})) | set(after.get('sample_scope', {}))):
        old = before.get('sample_scope', {}).get(key)
        new = after.get('sample_scope', {}).get(key)
        if old != new:
            gaps.append(f'sample_scope_changed: {key} {old!r} -> {new!r}')
    before_time = parse_time(before['as_of'], 'baseline as_of')
    after_time = parse_time(after['as_of'], 'as_of')
    before_quote = parse_time(before['quote_time'], 'baseline quote_time')
    after_quote = parse_time(after['quote_time'], 'quote_time')
    if before_time >= after_time:
        gaps.append(f'time_not_ordered: baseline {before["as_of"]} >= current {after["as_of"]}')
    if before_quote >= after_quote:
        gaps.append(f'quote_time_not_advanced: current {after["quote_time"]} <= baseline {before["quote_time"]}')
    return gaps


def numeric_fields(value: Any, prefix: str = '') -> dict[str, float]:
    fields: dict[str, float] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            fields.update(numeric_fields(child, f'{prefix}.{key}' if prefix else str(key)))
    elif isinstance(value, list):
        for child in value:
            if isinstance(child, dict) and isinstance(child.get('name'), str):
                rest = {k: v for k, v in child.items() if k != 'name'}
                fields.update(numeric_fields({child['name']: rest}, prefix))
    elif number(value):
        fields[prefix] = float(value)
    return fields


def next_check(current: dict[str, Any]) -> dict[str, Any]:
    return {'after': current['as_of'], 'require': {
        'trading_day': current['trading_day'], 'phase': current['phase'],
        'source': current['source'], 'caliber': current['caliber'],
        'sample_scope': current['sample_scope']},
        'verify': '复核新增变化、反例与失效条件；不可比时仅报 gaps'}


def project(previous: dict[str, Any] | None, current: dict[str, Any],
            store_invalid: bool, ignored_days: list[str]) -> dict[str, Any]:
    gaps = ['invalid_baseline_ignored'] if store_invalid else []
    if ignored_days:
        gaps.append('cross_day_isolated: ignored ' + ', '.join(ignored_days))
    unavailable = {'available': False, 'baseline': None, 'changes': [],
                   'counterexamples': [], 'invalidation': [], 'next_check': next_check(current)}
    if previous is None:
        return dict(unavailable, gaps=gaps + ['missing baseline'])
    reasons = comparability_gaps(previous, current)
    if reasons:
        return dict(unavailable, gaps=gaps + reasons)
    before = numeric_fields({'market': previous['market'], 'themes': previous['themes']})
    after = numeric_fields({'market': current['market'], 'themes': current['themes']})
    changes: list[dict[str, Any]] = []
    for key in sorted(set(before) | set(after)):
        if key not in before:
            changes.append({'field': key, 'status': 'added', 'current': after[key]})
        elif key not in after:
            changes.append({'field': key, 'status': 'removed', 'previous': before[key]})
        elif after[key] != before[key]:
            changes.append({'field': key, 'previous': before[key], 'current': after[key],
                            'delta': after[key] - before[key]})
    counterexamples = [item for item in changes if 'delta' in item
                       and item['previous'] * item['current'] < 0]
    return {'available': True,
            'baseline': {key: previous[key] for key in ('as_of', 'quote_time', 'trading_day',
                                                        'phase', 'source', 'caliber', 'sample_scope')},
            'gaps': gaps, 'changes': changes, 'counterexamples': counterexamples,
            'invalidation': [
                '若来源、口径、样本范围、交易阶段或交易日任一变化，本次增量失效；不可比时仅报 gaps',
                '若下一观察点行情时间未推进或早于当前，本次增量失效',
            ] + [f"{item['field']} 由 {item['previous']} 转为 {item['current']}，原方向判断失效"
                 for item in counterexamples],
            'next_check': next_check(current)}


def observe(data: dict[str, Any]) -> dict[str, Any]:
    current = clean_snapshot(data)
    directory = store_dir()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    day = current['trading_day']
    path = directory / f'{day}.json'
    observations, store_invalid = load(path, day)
    if store_invalid:
        raise ValueError('existing snapshot file is invalid; refusing to overwrite')
    ignored_days = sorted(p.stem for p in directory.glob('????-??-??.json') if p.stem != day)
    previous = max(observations, key=lambda item: parse_time(item['as_of'], 'as_of')) if observations else None
    result = project(previous, current, store_invalid, ignored_days)
    if ignored_days:
        result['cross_day'] = {'loaded_day': day, 'ignored_days': ignored_days}
    observations.append(current)
    payload = {'version': VERSION, 'trading_day': day, 'observations': observations}
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                         encoding='utf-8')
    temporary.chmod(0o600)
    temporary.replace(path)
    result['store'] = {'dir': str(directory), 'path': str(path), 'observations': len(observations)}
    return result


def main() -> int:
    try:
        print(json.dumps(observe(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, json.JSONDecodeError, OverflowError) as exc:
        message = str(exc)
        if 'quote_time' in message:
            detail = 'quote_time must be current Beijing day and no later than as_of'
        elif 'outside the repository' in message:
            detail = 'snapshot directory must be outside the repository'
        else:
            detail = 'check JSON fields, timestamps, and snapshot storage'
        print(f'❌ Invalid observation: {detail}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
