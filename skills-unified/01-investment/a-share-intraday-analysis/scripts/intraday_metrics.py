#!/usr/bin/env python3
"""Create a provenance-aware snapshot from normalized, independently collected data."""
import json
import sys
import math
from statistics import median
from datetime import datetime, time, timezone, timedelta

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


def positive(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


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
                out['gaps'].append('incomplete_%s_minute_window' % n)
        prev = window(5, ct - timedelta(minutes=5))
        if prev and out['returns_pct']['5'] is not None:
            prior_return = (prev[-1]['price'] / prev[0]['price'] - 1) * 100
            out['acceleration_5m_pp'] = out['returns_pct']['5'] - prior_return
            out['change_status'] = 'available'
            out['label'] = '增强' if out['acceleration_5m_pp'] > 0 else '减弱' if out['acceleration_5m_pp'] < 0 else '持平'
            out['evidence'].append({'previous_5m_return_pct': prior_return, 'current_5m_return_pct': out['returns_pct']['5']})
            a, b = window(5), prev
            if all(isinstance(x.get('amount'), (int, float)) and not isinstance(x.get('amount'), bool) and math.isfinite(x['amount']) and x['amount'] >= 0 for x in a[1:] + b[1:]) and data.get('amount_unit') == 'CNY':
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
    if data.get('amount_unit') == 'CNY' and data.get('volume_unit') == 'shares' and positive(current.get('cumulative_amount')) and positive(current.get('cumulative_volume')):
        vwap = current['cumulative_amount'] / current['cumulative_volume']
        if positive(high) and vwap <= high and (not positive(current.get('low')) or vwap >= current['low']):
            out['vwap'] = vwap
            out['vwap_deviation_pct'] = (price / vwap - 1) * 100
        else:
            out['gaps'].append('invalid_vwap_units_or_range')
    else:
        out['gaps'].append('vwap_unavailable_or_units_unverified')
    members = data.get('members')
    if isinstance(members, list) and members and all(isinstance(x.get('change_pct'), (int, float)) and not isinstance(x.get('change_pct'), bool) and math.isfinite(x['change_pct']) for x in members):
        out['breadth'] = {'up_count': sum(x['change_pct'] > 0 for x in members), 'total': len(members), 'median_pct': median(x['change_pct'] for x in members)}
        out['breadth']['up_ratio'] = out['breadth']['up_count'] / len(members)
        prior = data.get('previous_members')
        if isinstance(prior, list) and all(isinstance(x, dict) and isinstance(x.get('id'), str) and isinstance(x.get('change_pct'), (int, float)) and not isinstance(x.get('change_pct'), bool) and math.isfinite(x['change_pct']) for x in prior) and all(isinstance(x.get('id'), str) for x in members) and len({x['id'] for x in members}) == len(members) == len(prior) and {x['id'] for x in members} == {x['id'] for x in prior} and previous and previous.get('source') == data.get('source') and valid_point(previous) and timestamp(previous['time']) < ct and phase(timestamp(previous['time']), True) == phase(ct, True):
            out['breadth']['up_count_change'] = out['breadth']['up_count'] - sum(x['change_pct'] > 0 for x in prior)
        elif prior:
            out['gaps'].append('incomparable_members')
    return out


def snapshot(data):
    now = timestamp(data['as_of'])
    day = data['trading_day']
    result = {'as_of_beijing': now.isoformat(), 'trading_day': day, 'phase': phase(now, day)}
    for key in ('market', 'industry', 'concept'):
        branch = data.get(key)
        if not isinstance(branch, dict):
            result[key] = {'gaps': ['unavailable']}
            continue
        out = dict(branch)
        out['gaps'] = list(branch.get('gaps', []))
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
            for field in ('indices', 'breadth', 'limit_up', 'limit_down', 'turnover'):
                if field not in branch:
                    out['gaps'].append('missing_' + field)
            comparison = branch.get('turnover_comparison')
            if comparison and (comparison.get('window') != branch.get('turnover_window') or not branch.get('turnover_window')):
                out.pop('turnover_comparison', None)
                out['gaps'].append('incomparable_turnover_window')
            out['daily_bar_status'] = 'intraday_unclosed' if phase(now, day) in ('auction', 'continuous_morning', 'lunch_break', 'continuous_afternoon') else 'not_verified_as_close'
        else:
            out.setdefault('coverage', 'unknown')
            if out['coverage'] != 'complete':
                out['ranking_scope'] = 'covered_sample'
            previous = data.get('previous', {}).get(key, {})
            comparable = bool(previous and previous.get('source') == branch.get('source') and branch.get('source') and previous.get('coverage') == branch.get('coverage') and branch.get('coverage') and previous.get('universe_id') and previous.get('universe_id') == branch.get('universe_id'))
            if previous and previous.get('source') != branch.get('source'):
                out['gaps'].append('source_changed')
            elif previous and not comparable:
                out['gaps'].append('baseline_not_comparable')
            previous_ranks = {x['name']: x['rank'] for x in previous.get('items', []) if 'name' in x and 'rank' in x} if comparable else {}
            items = sorted(branch.get('items', []), key=lambda x: x['change_pct'], reverse=True)
            out['items'] = []
            for rank, item in enumerate(items, 1):
                item = dict(item, rank=rank, rank_change=previous_ranks[item['name']] - rank if item.get('name') in previous_ranks else None)
                out['items'].append(item)
            if not items:
                out['gaps'].append('missing_ranking')
        result[key] = out
    if 'momentum' in data:
        result['momentum'] = momentum(data['momentum'], now, day)
    result['limitations'] = ['缺失数据不代表没有风险', '仅供理论学习和理论练习使用，不构成投资建议']
    return result


def main():
    try:
        print(json.dumps(snapshot(json.load(sys.stdin)), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f'❌ Invalid input: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
