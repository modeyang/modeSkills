#!/usr/bin/env python3
"""Analyze caller-supplied normalized holdings and observations without I/O."""
import json
import math
import sys
from datetime import datetime


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def available(branch):
    return isinstance(branch, dict) and bool(branch) and branch.get('status', 'ok') == 'ok'


def indexed(branch):
    return {item.get('code'): item for item in branch.get('items', [])
            if isinstance(item, dict) and isinstance(item.get('code'), str)} if available(branch) else {}


def analyze(data):
    holdings = data.get('holdings', [])
    if not isinstance(holdings, list):
        raise ValueError('holdings must be a list')
    market, themes, momentum = (data.get(key, {}) for key in ('market', 'themes', 'momentum'))
    market_ok, themes_ok, momentum_ok = available(market), available(themes), available(momentum)
    market_by_code, momentum_by_code = indexed(market), indexed(momentum)
    theme_items = themes.get('items', []) if themes_ok else []

    values = [h.get('market_value') for h in holdings if isinstance(h, dict)]
    numeric_values = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)]
    positive_values = [v for v in numeric_values if v > 0]
    denominator = sum(positive_values) if positive_values else None
    gaps = []
    for field in ('cash', 'financing'):
        if not isinstance(data.get('account_fields'), dict) or not number(data['account_fields'].get(field)):
            gaps.append(field + '_unavailable')
    for field in ('available_quantity', 'restrictions', 'lot_size', 'fees'):
        if not isinstance(data.get('trading_fields'), dict) or data['trading_fields'].get(field) is None:
            gaps.append(field + '_unavailable')
    if denominator is None:
        gaps.append('market_value_denominator_unavailable')
    if not market_ok:
        gaps.append('market_unavailable')
    if not themes_ok:
        gaps.append('themes_unavailable')
    if not momentum_ok:
        gaps.append('momentum_unavailable')

    snapshot = data.get('account_snapshot', {})
    snapshot_as_of = snapshot.get('as_of') if isinstance(snapshot, dict) else None
    status = snapshot.get('status') if isinstance(snapshot, dict) else None
    snapshot_status = 'previous_known' if status in ('previous', 'stale') else 'current' if status == 'current' else 'unknown'
    if market_ok and snapshot_as_of and market.get('as_of'):
        try:
            account_time = datetime.fromisoformat(snapshot_as_of)
            market_time = datetime.fromisoformat(market['as_of'])
            if account_time.tzinfo and market_time.tzinfo and account_time < market_time:
                snapshot_status = 'previous_known'
        except (TypeError, ValueError):
            gaps.append('snapshot_or_market_time_invalid')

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
            company = next((x for x in theme.get('companies', []) if isinstance(x, dict) and x.get('code') == code), None)
            if company:
                matches.append({'name': theme.get('name'), 'stock_change_pct': change,
                                'theme_change_pct': theme.get('change_pct') if number(theme.get('change_pct')) else None,
                                'relative_strength_pct': change - theme['change_pct']
                                if number(change) and number(theme.get('change_pct')) else None,
                                'exposures': [{key: e[key] for key in ('level', 'claim', 'source', 'url', 'date')
                                               if isinstance(e.get(key), str)}
                                              for e in company.get('exposures', []) if isinstance(e, dict)]})
        if denominator and number(holding.get('market_value')) and holding['market_value'] > 0:
            weight = holding['market_value'] / denominator * 100
        else:
            weight = None
        for match in matches:
            if weight is not None:
                theme_weights[match.get('name')] = theme_weights.get(match.get('name'), 0) + weight
        position_gaps = []
        if not quote:
            position_gaps.append('quote_unavailable')
        if not matches:
            position_gaps.append('theme_match_unavailable')
        if not momentum_ok or not momentum_item:
            position_gaps.append('momentum_unavailable')
        if not market_ok:
            position_gaps.append('market_unavailable')
        if not themes_ok:
            position_gaps.append('themes_unavailable')
        invalidations = []
        if not market_ok:
            invalidations.append('行情分支不可用')
        if not themes_ok or not matches:
            invalidations.append('板块或主题证据变化')
        if not invalidations:
            invalidations.append('行情或板块证据变化')
        evidence = []
        if change is not None:
            evidence.append({'type': 'stock_change_pct', 'value': change})
        evidence.extend({'type': 'market', 'detail': item} for item in quote.get('evidence', []) if isinstance(item, str))
        evidence.extend({'type': 'theme_match', 'name': m.get('name'), 'exposures': m['exposures']} for m in matches)
        evidence.extend({'type': 'momentum', 'detail': item} for item in momentum_item.get('evidence', [])
                        if isinstance(item, str))
        positions.append({'code': code, 'market_as_of': market.get('as_of') if market_ok else None,
                          'theme_matches': matches, 'stock_change_pct': change,
                          'momentum_change': momentum_item.get('change') if isinstance(momentum_item.get('change'), str) else None,
                          'evidence': evidence, 'conditional_observation': '仅作条件性观察；核验持仓与行情时点后再评估，不构成交易指令；缺少可卖数量、交易限制、交易单位或费用时不得判断做T可行性',
                          'invalidations': invalidations, 'gaps': position_gaps, 'weight_pct': weight})
        if weight is not None and change is not None:
            weighted_risk.append({'code': code, 'raw': weight * abs(change)})

    risk_total = sum(item['raw'] for item in weighted_risk)
    risk_contribution = [{'code': item['code'], 'risk_contribution_pct': item['raw'] / risk_total * 100 if risk_total else None}
                         for item in sorted(weighted_risk, key=lambda x: x['raw'], reverse=True)]
    overlap = [{'name': name, 'weight_pct': weight} for name, weight in sorted(theme_weights.items(), key=lambda x: x[1], reverse=True)]
    concentration = max((p['weight_pct'] for p in positions if p['weight_pct'] is not None), default=None)
    return {'account_snapshot_as_of': snapshot_as_of, 'market_as_of': market.get('as_of') if market_ok else None,
            'snapshot_status': snapshot_status, 'positions': positions,
            'portfolio': {'denominator': 'supplied_holdings_market_value', 'market_value_denominator': denominator,
                          'concentration_max_position_weight_pct': concentration, 'theme_overlap': overlap,
                          'risk_contribution_method': 'position_weight × absolute supplied price change; normalized among positions with valid quotes',
                          'risk_contribution': risk_contribution},
            'gaps': gaps, 'limitations': ['未推断现金、融资、杠杆、总仓位或做T可行性',
                                           '风险贡献是基于行情涨跌幅的描述性代理，不是账户损失或风险预测',
                                           '仅供理论学习和理论练习使用，不构成投资建议']}


def main():
    try:
        print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f'❌ Invalid input: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
