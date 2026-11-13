#!/usr/bin/env python3
"""Analyze supplied theme observations; never fetch data or execute trades."""
import json
import math
import statistics
import sys


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def analyze(data):
    output = []
    for theme in data.get('themes', []):
        source = theme.get('source')
        coverage = theme.get('coverage', 'unknown') if source else 'unknown'
        members = theme.get('constituents', [])
        values = [m['change_pct'] for m in members if number(m.get('change_pct'))]
        up = sum(v > 0 for v in values)
        down = sum(v < 0 for v in values)
        board_change = theme.get('change_pct')
        assessment = 'unavailable'
        if source and values and number(board_change):
            if board_change > 0 and down > len(values) / 2:
                assessment = 'concentrated_move'
            elif board_change > 0 and up > len(values) / 2:
                assessment = 'broad_participation'
            else:
                assessment = 'mixed'
        companies = []
        for company in theme.get('companies', []):
            exposures = []
            for evidence in company.get('exposures', []):
                item = dict(evidence)
                if item.get('level') not in ('theme_association', 'direct_business', 'revenue_realization'):
                    item['status'] = 'unverified_unknown_level'
                elif not item.get('source') or not item.get('claim'):
                    item['status'] = 'unverified_missing_source' if not item.get('source') else 'unverified_missing_claim'
                else:
                    item['status'] = 'sourced_claim'
                exposures.append(item)
            companies.append({'code': company.get('code'), 'change_pct': company.get('change_pct'),
                              'relative_strength': company.get('relative_strength'), 'drawdown_pct': company.get('drawdown_pct'),
                              'turnover': company.get('turnover'), 'quote_source': company.get('quote_source'),
                              'quote_time': company.get('quote_time'), 'board_resonance': 'unverified',
                              'exposures': exposures, 'mapping_status': 'provided' if any(e['status'] == 'sourced_claim' for e in exposures) else 'unknown'})
        output.append({'name': theme.get('name'), 'source': source, 'quote_time': theme.get('quote_time'),
                       'coverage': coverage, 'ranking_scope': 'covered_sample' if coverage != 'complete' else 'provided_universe',
                       'change_pct': board_change, 'participation': {'assessment': assessment, 'up': up, 'down': down,
                       'flat': len(values) - up - down, 'observed': len(values), 'supplied': len(members),
                       'sample_median_change_pct': statistics.median(values) if values else None}, 'companies': companies})
    return {'themes': output, 'limitations': ['成分统计仅代表所提供的样本；业务映射需核验来源和时效', '仅供理论学习和理论练习使用，不构成投资建议']}


def main():
    try:
        print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError) as exc:
        print(f'❌ Invalid input: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
