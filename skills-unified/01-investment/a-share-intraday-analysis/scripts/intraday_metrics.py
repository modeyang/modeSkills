#!/usr/bin/env python3
"""Create a provenance-aware snapshot from normalized, independently collected data."""
import json
import sys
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
