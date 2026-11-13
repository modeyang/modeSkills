#!/usr/bin/env python3
"""Analyze caller-supplied normalized holdings and observations without I/O."""
import json
import math
import sys
from datetime import datetime, time, timedelta, timezone
from typing import Any, TypeGuard

BEIJING = timezone(timedelta(hours=8))


def number(value: Any) -> TypeGuard[int | float]:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def parse_time(value):
    if not isinstance(value, str):
        raise ValueError('timestamp is missing')
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError('timestamp has no timezone')
    return result.astimezone(BEIJING)


def phase(value):
    current = value.time().replace(tzinfo=None)
    if time(9, 30) <= current < time(11, 30):
        return 'continuous_morning'
    if time(13) <= current < time(15):
        return 'continuous_afternoon'
    return 'outside_session'


def available(branch):
    return isinstance(branch, dict) and bool(branch) and branch.get('status', 'ok') == 'ok'


def indexed(branch):
    return {item['code']: item for item in branch.get('items', [])
            if isinstance(item, dict) and isinstance(item.get('code'), str)} if available(branch) else {}


def evidence_scalars(items, kind):
    output = []
    if not isinstance(items, list):
        return output
    for item in items:
        if isinstance(item, dict):
            value = {key: item[key] for key in ('window', 'change_pct', 'source', 'time')
                     if isinstance(item.get(key), str) or number(item.get(key))}
            if number(item.get('value')):
                value['value'] = item['value']
            if value:
                output.append({'type': kind, **value})
        elif item == 'quote' or item == '5m acceleration':
            output.append({'type': kind, 'detail': item})
    return output


def analyze(data):
    if not isinstance(data, dict):
        raise ValueError('input must be an object')
    holdings = data.get('holdings', [])
    if not isinstance(holdings, list):
        raise ValueError('holdings must be a list')
    market, themes, momentum = (data.get(key, {}) for key in ('market', 'themes', 'momentum'))
    market_ok, themes_ok, momentum_ok = available(market), available(themes), available(momentum)
    market_by_code, momentum_by_code = indexed(market), indexed(momentum)
    theme_items = themes.get('items', []) if themes_ok else []
    values = [h.get('market_value') for h in holdings if isinstance(h, dict)]
    positive_values = [value for value in values if number(value) and value > 0]
    denominator_overflow = False
    try:
        denominator = math.fsum(positive_values) if positive_values else None
    except OverflowError:
        denominator = None
        denominator_overflow = True
    gaps = []
    for field in ('cash', 'financing'):
        if not isinstance(data.get('account_fields'), dict) or not number(data['account_fields'].get(field)):
            gaps.append(field + '_unavailable')
    for field in ('available_quantity', 'restrictions', 'lot_size', 'fees'):
        if not isinstance(data.get('trading_fields'), dict) or data['trading_fields'].get(field) is None:
            gaps.append(field + '_unavailable')
    if denominator is None:
        gaps.append('market_value_denominator_overflow' if denominator_overflow
                    else 'market_value_denominator_unavailable')
    if not market_ok:
        gaps.append('market_unavailable')
    if not themes_ok:
        gaps.append('themes_unavailable')
    if not momentum_ok:
        gaps.append('momentum_unavailable')
    news = data.get('news')
    if not available(news):
        gaps.append('news_unavailable')

    snapshot = data.get('account_snapshot', {})
    snapshot_as_of = snapshot.get('as_of') if isinstance(snapshot, dict) else None
    snapshot_status = 'unknown'
    safe_snapshot_as_of = safe_market_as_of = None
    try:
        account_time = parse_time(snapshot_as_of)
        safe_snapshot_as_of = account_time.isoformat()
    except (TypeError, ValueError, OverflowError):
        account_time = None
        if snapshot_as_of is not None:
            gaps.append('snapshot_or_market_time_invalid')
    try:
        market_time = parse_time(market.get('as_of')) if market_ok else None
        safe_market_as_of = market_time.isoformat() if market_time else None
    except (TypeError, ValueError, OverflowError):
        market_time = None
        if market_ok:
            gaps.append('snapshot_or_market_time_invalid')
    if isinstance(snapshot, dict) and snapshot.get('status') in ('previous', 'stale'):
        snapshot_status = 'previous_known' if account_time else 'unknown'
        if account_time is not None and market_time is not None and (
                account_time.date() != market_time.date() or phase(account_time) != phase(market_time)
                or account_time != market_time):
            gaps.append('snapshot_or_market_time_misaligned')
    elif isinstance(snapshot, dict) and snapshot.get('status') == 'current':
        if account_time is None or market_time is None:
            gaps.append('snapshot_or_market_time_unavailable')
        elif account_time > market_time:
            gaps.append('snapshot_or_market_time_misaligned')
        elif (account_time.date() != market_time.date() or phase(account_time) != phase(market_time)
              or phase(account_time) == 'outside_session'):
            snapshot_status = 'previous_known'
            gaps.append('snapshot_or_market_time_misaligned')
        elif account_time == market_time:
            snapshot_status = 'current'
        else:
            snapshot_status = 'previous_known'
            gaps.append('snapshot_or_market_time_misaligned')

    positions, theme_weights, weighted_risk = [], {}, []
    for holding in holdings:
        if not isinstance(holding, dict) or not isinstance(holding.get('code'), str):
            continue
        code = holding['code']
        quote = market_by_code.get(code, {})
        momentum_item = momentum_by_code.get(code, {})
        change = quote.get('change_pct') if number(quote.get('change_pct')) else None
        matches = []
        for theme in theme_items:
            if not isinstance(theme, dict):
                continue
            companies = theme.get('companies', [])
            if not isinstance(companies, list):
                continue
            company = next((item for item in companies if isinstance(item, dict) and item.get('code') == code), None)
            if company:
                exposures = []
                for exposure in company.get('exposures', []) if isinstance(company.get('exposures'), list) else []:
                    if isinstance(exposure, dict):
                        exposures.append({key: exposure[key] for key in ('level', 'claim', 'source', 'url', 'date')
                                         if isinstance(exposure.get(key), str)})
                theme_change = theme.get('change_pct') if number(theme.get('change_pct')) else None
                matches.append({'name': theme.get('name') if isinstance(theme.get('name'), str) else None,
                                'stock_change_pct': change, 'theme_change_pct': theme_change,
                                'relative_strength_pct': change - theme_change if change is not None and theme_change is not None else None,
                                'exposures': exposures})
        value = holding.get('market_value')
        weight = value / denominator * 100 if denominator and number(value) and value > 0 else None
        if weight is not None and not number(weight):
            weight = None
        if denominator_overflow and number(value) and value > 0:
            position_gaps = ['market_value_denominator_overflow']
        else:
            position_gaps = []
        for match in matches:
            if weight is not None and match.get('name'):
                theme_weights[match['name']] = theme_weights.get(match['name'], 0) + weight
        if not quote or change is None:
            position_gaps.append('quote_unavailable')
        if not matches:
            position_gaps.append('theme_match_unavailable')
        if not momentum_ok or not momentum_item:
            position_gaps.append('momentum_unavailable')
        if not market_ok:
            position_gaps.append('market_unavailable')
        if not themes_ok:
            position_gaps.append('themes_unavailable')
        if 'news_unavailable' in gaps:
            position_gaps.append('news_unavailable')
        invalidations = []
        if not market_ok or 'quote_unavailable' in position_gaps:
            invalidations.append('行情分支不可用')
        if not themes_ok or not matches:
            invalidations.append('板块或主题证据变化')
        if not invalidations:
            invalidations.append('行情或板块证据变化')
        evidence = []
        if change is not None:
            evidence.append({'type': 'stock_change_pct', 'value': change})
        evidence.extend(evidence_scalars(quote.get('evidence'), 'market'))
        evidence.extend({'type': 'theme_match', 'name': match.get('name'), 'exposures': match['exposures']}
                        for match in matches)
        evidence.extend(evidence_scalars(momentum_item.get('evidence'), 'momentum'))
        if 'quote_unavailable' in position_gaps or snapshot_status == 'unknown':
            attention = '优先复核风险'
        elif position_gaps:
            attention = '等待确认'
        else:
            attention = '保持跟踪'
        positions.append({'code': code, 'market_as_of': safe_market_as_of,
                          'theme_matches': matches, 'stock_change_pct': change,
                          'momentum_change': momentum_item.get('change') if isinstance(momentum_item.get('change'), str) else None,
                          'evidence': evidence, 'attention_order': attention,
                          'conditional_observation': '仅作条件性观察；核验持仓与行情时点后再评估，不构成交易指令；缺少可卖数量、交易限制、交易单位或费用时不得判断做T可行性',
                          'invalidations': invalidations, 'gaps': position_gaps, 'weight_pct': weight})
        if weight is not None and change is not None:
            raw_risk = weight * abs(change)
            if number(raw_risk):
                weighted_risk.append({'code': code, 'raw': raw_risk})
            else:
                weighted_risk.append({'code': code, 'raw': None})
                positions[-1]['gaps'].append('risk_contribution_overflow')
                gaps.append(f'risk_contribution_overflow:{code}')

    finite_risk = [item for item in weighted_risk if item['raw'] is not None]
    try:
        risk_total = math.fsum(item['raw'] for item in finite_risk)
    except OverflowError:
        risk_total = None
        gaps.append('risk_contribution_total_overflow')
    risk_contribution = [{'code': item['code'], 'risk_contribution_pct':
                          item['raw'] / risk_total * 100 if item['raw'] is not None and risk_total else None}
                         for item in sorted(weighted_risk,
                                             key=lambda item: item['raw'] if item['raw'] is not None else -1,
                                             reverse=True)]
    overlap = [{'name': name, 'weight_pct': weight} for name, weight in sorted(theme_weights.items(), key=lambda item: item[1], reverse=True)]
    concentration = max((position['weight_pct'] for position in positions if position['weight_pct'] is not None), default=None)
    return {'account_snapshot_as_of': safe_snapshot_as_of,
            'market_as_of': safe_market_as_of,
            'snapshot_status': snapshot_status, 'positions': positions,
            'portfolio': {'denominator': 'supplied_holdings_market_value', 'market_value_denominator': denominator,
                          'gaps': ['news_unavailable'] if 'news_unavailable' in gaps else [],
                          'concentration_max_position_weight_pct': concentration, 'theme_overlap': overlap,
                          'risk_contribution_method': 'position_weight × absolute supplied price change; normalized among positions with valid quotes',
                          'risk_contribution': risk_contribution},
            'gaps': gaps, 'limitations': ['未推断现金、融资、杠杆、总仓位或做T可行性',
                                           '风险贡献是基于行情涨跌幅的描述性代理，不是账户损失或风险预测',
                                           '仅供理论学习和理论练习使用，不构成投资建议']}


def main():
    try:
        print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
        print('❌ Invalid input; gaps: invalid_holdings_input', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
