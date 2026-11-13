#!/usr/bin/env python3
"""Analyze supplied theme observations; never fetch data or execute trades."""
import json
import math
import sys


def number(value):
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def finite_median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return ordered[middle - 1] / 2 + ordered[middle] / 2


def validate_list(value, field):
    if not isinstance(value, list):
        raise ValueError(f'{field} must be a list')
    if any(not isinstance(item, dict) for item in value):
        raise ValueError(f'{field} entries must be objects')
    return value


def analyze(data):
    if not isinstance(data, dict):
        raise ValueError('input must be an object')
    if 'themes' not in data:
        return {'themes': [], 'gaps': ['themes_unavailable'],
                'limitations': ['成分统计仅代表所提供的样本；业务映射需核验来源和时效', '仅供理论学习和理论练习使用，不构成投资建议']}
    themes = validate_list(data['themes'], 'themes')
    output = []
    gaps = []
    for theme_index, theme in enumerate(themes):
        members = validate_list(theme.get('constituents', []), 'constituents')
        companies = validate_list(theme.get('companies', []), 'companies')
        values = []
        for member_index, member in enumerate(members):
            if number(member.get('change_pct')):
                values.append(member['change_pct'])
            else:
                gaps.append(f'theme_{theme_index}_constituent_{member_index}_change_pct_unavailable')
        up = sum(v > 0 for v in values)
        down = sum(v < 0 for v in values)
        source = theme.get('source') if isinstance(theme.get('source'), str) else None
        coverage = theme.get('coverage', 'unknown') if source and isinstance(theme.get('coverage', 'unknown'), str) else 'unknown'
        board_change = theme.get('change_pct') if number(theme.get('change_pct')) else None
        if board_change is None:
            suffix = 'invalid' if 'change_pct' in theme else 'missing'
            gaps.append(f'theme_{theme_index}_change_pct_{suffix}')
        assessment = 'unavailable'
        if source and values and board_change is not None:
            if board_change > 0 and down > len(values) / 2:
                assessment = 'concentrated_move'
            elif board_change > 0 and up > len(values) / 2:
                assessment = 'broad_participation'
            else:
                assessment = 'mixed'
        safe_companies = []
        for company in companies:
            exposures = validate_list(company.get('exposures', []), 'exposures')
            safe_exposures = []
            for evidence in exposures:
                level = evidence.get('level')
                claim = evidence.get('claim')
                evidence_source = evidence.get('source')
                if level not in ('theme_association', 'direct_business', 'revenue_realization'):
                    status = 'unverified_unknown_level'
                elif not evidence_source or not claim:
                    status = 'unverified_missing_source' if not evidence_source else 'unverified_missing_claim'
                else:
                    status = 'sourced_claim'
                safe = {key: evidence[key] for key in ('level', 'claim', 'source', 'url', 'date')
                        if isinstance(evidence.get(key), str)}
                safe['status'] = status
                safe_exposures.append(safe)
            numeric_company = {}
            for key in ('change_pct', 'relative_strength', 'drawdown_pct', 'turnover'):
                if number(company.get(key)):
                    numeric_company[key] = company[key]
                else:
                    suffix = 'invalid' if key in company else 'missing'
                    gaps.append(f'theme_{theme_index}_company_{len(safe_companies)}_{key}_{suffix}')
            name = {key: company[key] for key in ('code', 'quote_source', 'quote_time')
                    if isinstance(company.get(key), str)}
            safe_companies.append({**name, **numeric_company, 'board_resonance': 'unverified',
                                   'exposures': safe_exposures,
                                   'mapping_status': 'provided' if any(e['status'] == 'sourced_claim' for e in safe_exposures) else 'unknown'})
        theme_name = theme.get('name') if isinstance(theme.get('name'), str) else None
        output.append({'name': theme_name, 'source': source,
                       'quote_time': theme.get('quote_time') if isinstance(theme.get('quote_time'), str) else None,
                       'coverage': coverage,
                       'ranking_scope': 'covered_sample' if coverage != 'complete' else 'provided_universe',
                       'change_pct': board_change,
                       'participation': {'assessment': assessment, 'up': up, 'down': down,
                                         'flat': len(values) - up - down, 'observed': len(values),
                                         'supplied': len(members),
                                         'sample_median_change_pct': finite_median(values) if values else None},
                       'companies': safe_companies})
    return {'themes': output, 'gaps': gaps,
            'limitations': ['成分统计仅代表所提供的样本；业务映射需核验来源和时效', '仅供理论学习和理论练习使用，不构成投资建议']}


def main():
    try:
        print(json.dumps(analyze(json.load(sys.stdin)), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError):
        print('❌ Invalid input; gaps: invalid_theme_input', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
