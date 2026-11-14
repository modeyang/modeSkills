#!/usr/bin/env python3
"""Create a provenance-aware snapshot from normalized, independently collected data."""
import json
import math
import sys
from datetime import datetime, time, timedelta, timezone
from statistics import median
from typing import Any

SHANGHAI = timezone(timedelta(hours=8))


def timestamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError('timestamps require an explicit timezone')
    return dt.astimezone(SHANGHAI)


def phase(now, trading_day):
    t = now.time().replace(tzinfo=None)
    if not trading_day:
        return 'non_trading_day'
    for start, end, label in [(time(9, 15), time(9, 25), 'auction'), (time(9, 30), time(11, 30), 'continuous_morning'), (time(13), time(15), 'continuous_afternoon')]:
        if start <= t < end:
            return label
    if time(11, 30) <= t < time(13):
        return 'lunch_break'
    return 'outside_session'


def number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def positive(value):
    return number(value) and value > 0


def momentum(data, now, trading_day):
    current = data.get('current', {})
    out = {'mode': 'single_snapshot', 'returns_pct': {str(n): None for n in (5, 15, 30)},
           'relative_pct': {}, 'drawdown_pct': None, 'vwap': None, 'vwap_deviation_pct': None,
           'turnover_change_pct': None, 'change_status': 'unavailable', 'gaps': [], 'evidence': []}
    def valid_point(point):
        try:
            t = timestamp(point['time'])
            return (data.get('source') and point.get('source', data['source']) == data['source']
                    and t.date() == now.date() and t <= now and trading_day
                    and phase(t, True) in ('continuous_morning', 'continuous_afternoon')
                    and phase(t, True) == phase(now, True)
                    and positive(point.get('price')))
        except (KeyError, ValueError, TypeError):
            return False
    if not valid_point(current):
        out['gaps'].append('invalid_current_time_source_or_price')
        return out
    ct = timestamp(current['time'])
    price = current['price']
    high = current.get('high')
    if positive(high) and high >= price:
        out['drawdown_pct'] = (price / high - 1) * 100
    else:
        out['gaps'].append('invalid_or_missing_high')
    points = data.get('minutes', [])
    indexed = {}
    for point in points:
        if not valid_point(point):
            out['gaps'].append('invalid_minute_or_source')
            continue
        t = timestamp(point['time'])
        if t > ct or t.second or t.microsecond or t in indexed:
            out['gaps'].append('invalid_or_duplicate_minute')
            continue
        indexed[t] = point
    def window(n, end=ct):
        times = [end - timedelta(minutes=i) for i in range(n + 1)]
        if any(t not in indexed or phase(t, True) != phase(end, True) for t in times):
            return None
        return [indexed[t] for t in reversed(times)]
    if points:
        out['mode'] = 'minutes'
        for n in (5, 15, 30):
            w = window(n)
            if w and w[-1]['price'] == price:
                out['returns_pct'][str(n)] = (price / w[0]['price'] - 1) * 100
            else:
                out['gaps'].append(f'incomplete_{n}_minute_window')
        prev = window(5, ct - timedelta(minutes=5))
        if prev and out['returns_pct']['5'] is not None:
            prior_return = (prev[-1]['price'] / prev[0]['price'] - 1) * 100
            out['acceleration_5m_pp'] = out['returns_pct']['5'] - prior_return
            out['change_status'] = 'available'
            out['label'] = '增强' if out['acceleration_5m_pp'] > 0 else '减弱' if out['acceleration_5m_pp'] < 0 else '持平'
            out['evidence'].append({'previous_5m_return_pct': prior_return, 'current_5m_return_pct': out['returns_pct']['5']})
            a, b = window(5), prev
            if a and b and all(number(x.get('amount')) and x['amount'] >= 0 for x in a[1:] + b[1:]) and data.get('amount_unit') == 'CNY':
                old, new = sum(x['amount'] for x in b[1:]), sum(x['amount'] for x in a[1:])
                if old > 0:
                    out['turnover_change_pct'] = (new / old - 1) * 100
        for name, series in data.get('benchmarks', {}).items():
            bench = dict(data, current=series.get('current', {}), minutes=series.get('minutes', []), benchmarks={})
            bench['source'] = series.get('source')
            if bench['source'] and bench['source'] == data['source'] and series.get('current', {}).get('time') == current.get('time'):
                other = momentum(bench, now, trading_day)
                out['relative_pct'][name] = {str(n): out['returns_pct'][str(n)] - other['returns_pct'][str(n)] if out['returns_pct'][str(n)] is not None and other['returns_pct'][str(n)] is not None else None for n in (5, 15, 30)}
    previous = data.get('previous')
    if not points and previous:
        if previous.get('source') == data.get('source') and valid_point(previous) and timestamp(previous['time']) < ct and phase(timestamp(previous['time']), True) == phase(ct, True):
            out['mode'] = 'snapshots'
            out['interval_minutes'] = (ct - timestamp(previous['time'])).total_seconds() / 60
            out['observation_return_pct'] = (price / previous['price'] - 1) * 100
            out['change_status'] = 'available'
        else:
            out['gaps'].append('incomparable_previous_snapshot')
    session_start = time(9, 30) if phase(ct, True) == 'continuous_morning' else time(13)
    expected_minutes = ct.hour * 60 + ct.minute - (session_start.hour * 60 + session_start.minute) + 1
    complete_sequence = (bool(points) and len(indexed) == expected_minutes
                         and all(ct - timedelta(minutes=i) in indexed for i in range(expected_minutes)))
    if complete_sequence and data.get('amount_unit') == 'CNY' and data.get('volume_unit') == 'shares' and positive(current.get('cumulative_amount')) and positive(current.get('cumulative_volume')):
        vwap = current['cumulative_amount'] / current['cumulative_volume']
        if positive(high) and vwap <= high and (not positive(current.get('low')) or vwap >= current['low']):
            out['vwap'] = vwap
            out['vwap_deviation_pct'] = (price / vwap - 1) * 100
        else:
            out['gaps'].append('invalid_vwap_units_or_range')
    else:
        out['gaps'].append('vwap_unavailable_or_units_unverified')
    members = data.get('members')
    if isinstance(members, list) and members and all(isinstance(x, dict) and number(x.get('change_pct')) for x in members):
        out['breadth'] = {'up_count': sum(x['change_pct'] > 0 for x in members), 'total': len(members), 'median_pct': median(x['change_pct'] for x in members)}
        out['breadth']['up_ratio'] = out['breadth']['up_count'] / len(members)
        prior = data.get('previous_members')
        if isinstance(prior, list) and all(isinstance(x, dict) and isinstance(x.get('id'), str) and number(x.get('change_pct')) for x in prior) and all(isinstance(x, dict) and isinstance(x.get('id'), str) for x in members) and len({x['id'] for x in members}) == len(members) == len(prior) and {x['id'] for x in members} == {x['id'] for x in prior} and previous and previous.get('source') == data.get('source') and valid_point(previous) and timestamp(previous['time']) < ct and phase(timestamp(previous['time']), True) == phase(ct, True):
            out['breadth']['up_count_change'] = out['breadth']['up_count'] - sum(x['change_pct'] > 0 for x in prior)
        elif prior:
            out['gaps'].append('incomparable_members')
    return out


TEXT_FIELDS = {'name', 'code', 'coverage', 'source', 'quote_time', 'collected_at',
               'universe_id', 'turnover_window', 'window'}


def scalar_fields(source, keys, gaps=None, field='field'):
    output = {}
    for key in keys:
        if key not in source:
            continue
        valid = (isinstance(source[key], str) if key in TEXT_FIELDS
                 else number(source[key]))
        if valid:
            output[key] = source[key]
        elif gaps is not None:
            gaps.append(f'invalid_{field}_{key}')
    return output


def ranking_item(item, field, gaps):
    if not isinstance(item, dict) or not isinstance(item.get('name'), str) or not number(item.get('change_pct')):
        raise ValueError(f'{field} item requires name and finite change_pct')
    return scalar_fields(item, ('name', 'code', 'change_pct', 'momentum_change_pct', 'turnover',
                                'up', 'down', 'flat', 'total', 'coverage', 'source', 'quote_time'),
                         gaps, f'{field}_item')


def snapshot(data):
    if not isinstance(data, dict):
        raise ValueError('input must be an object')
    now = timestamp(data['as_of'])
    day = data['trading_day']
    if not isinstance(day, bool):
        raise ValueError('trading_day must be a boolean')
    result = {'as_of_beijing': now.isoformat(), 'trading_day': day, 'phase': phase(now, day)}
    for key in ('market', 'industry', 'concept'):
        branch = data.get(key)
        if not isinstance(branch, dict):
            result[key] = {'gaps': ['unavailable']}
            continue
        allowed = ('source', 'quote_time', 'collected_at', 'coverage', 'universe_id', 'sample_count',
                   'limit_up', 'limit_down', 'turnover', 'turnover_window')
        out: dict[str, Any] = {'gaps': []}
        out.update(scalar_fields(branch, allowed, out['gaps'], key))
        try:
            quote = timestamp(branch['quote_time'])
            collected = timestamp(branch['collected_at'])
            if quote.date() != now.date() or quote > now or collected > now or quote > collected:
                out['gaps'].append('invalid_or_stale_time')
            elif phase(quote, day) != phase(now, day):
                out['gaps'].append('different_session_phase')
        except (KeyError, ValueError, TypeError):
            out['gaps'].append('missing_or_invalid_time')
        if not branch.get('source'):
            out['gaps'].append('missing_source')
        if key == 'market':
            out['indices'] = [scalar_fields(item, ('name', 'change_pct'), out['gaps'], 'market_index')
                              for item in branch.get('indices', []) if isinstance(item, dict)]
            out['breadth'] = scalar_fields(branch.get('breadth', {}), ('up', 'down', 'flat', 'median_pct', 'up_ratio'), out['gaps'], 'market_breadth')
            for field in ('indices', 'breadth', 'limit_up', 'limit_down', 'turnover'):
                if field not in branch:
                    out['gaps'].append('missing_' + field)
            comparison = branch.get('turnover_comparison')
            if comparison and (not isinstance(comparison, dict) or comparison.get('window') != branch.get('turnover_window') or not branch.get('turnover_window')):
                out.pop('turnover_comparison', None)
                out['gaps'].append('incomparable_turnover_window')
            else:
                out['turnover_comparison'] = scalar_fields(comparison, ('window', 'value'), out['gaps'], 'turnover_comparison') if isinstance(comparison, dict) else None
            out['daily_bar_status'] = 'intraday_unclosed' if phase(now, day) in ('auction', 'continuous_morning', 'lunch_break', 'continuous_afternoon') else 'not_verified_as_close'
        else:
            coverage = branch.get('coverage', 'unknown')
            out['coverage'] = coverage if isinstance(coverage, str) else 'unknown'
            if out['coverage'] != 'complete':
                out['ranking_scope'] = 'covered_sample'
            previous = data.get('previous', {}).get(key, {}) if isinstance(data.get('previous'), dict) else {}
            comparable = bool(isinstance(previous, dict) and previous.get('source') == branch.get('source')
                              and branch.get('source') and previous.get('coverage') == coverage and coverage
                              and previous.get('universe_id') and previous.get('universe_id') == branch.get('universe_id'))
            if previous and isinstance(previous, dict) and previous.get('source') != branch.get('source'):
                out['gaps'].append('source_changed')
            elif previous and not comparable:
                out['gaps'].append('baseline_not_comparable')
            old_ranks = {x['name']: x['rank'] for x in previous.get('items', [])
                         if isinstance(x, dict) and isinstance(x.get('name'), str) and number(x.get('rank'))} if comparable else {}
            items = [ranking_item(item, key, out['gaps']) for item in branch.get('items', [])] if isinstance(branch.get('items', []), list) else []
            items.sort(key=lambda x: x['change_pct'], reverse=True)
            ranked = [dict(item, rank=rank, rank_change=old_ranks[item['name']] - rank if item['name'] in old_ranks else None)
                      for rank, item in enumerate(items, 1)]
            out['items'] = ranked
            out['top10'] = ranked[:10]
            if not items:
                out['gaps'].append('missing_ranking')
            ranked_momentum = [item for item in items if number(item.get('momentum_change_pct'))]
            provenance_ok = bool(branch.get('source') and branch.get('quote_time') and coverage
                                 and branch.get('universe_id') and branch.get('sample_count') is not None
                                 and len(ranked_momentum) == len(items) and items
                                 and all(item.get('source', branch['source']) == branch['source']
                                         and item.get('quote_time', branch['quote_time']) == branch['quote_time'] for item in items))
            if provenance_ok:
                out['momentum_ranking'] = {'status': 'available', 'items': sorted(
                    [{'name': item['name'], 'momentum_change_pct': item['momentum_change_pct']}
                     for item in items], key=lambda x: x['momentum_change_pct'], reverse=True)}
            else:
                out['momentum_ranking'] = {'status': 'unavailable', 'items': [], 'gaps': ['missing_or_inconsistent_momentum_provenance']}
        result[key] = out
    if 'momentum' in data:
        if not isinstance(data['momentum'], dict):
            raise ValueError('momentum must be an object')
        result['momentum'] = momentum(data['momentum'], now, day)
    result['limitations'] = ['缺失数据不代表没有风险', '仅供理论学习和理论练习使用，不构成投资建议']
    return result


def main():
    try:
        print(json.dumps(snapshot(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError, OverflowError):
        print('❌ Invalid input; gaps: invalid_snapshot_input (check fields, finite numbers, and timestamps)', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
