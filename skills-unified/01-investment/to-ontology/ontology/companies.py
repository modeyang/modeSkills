"""Read and validate company cards and business exposures."""
import re
from datetime import date
from pathlib import Path, PureWindowsPath

import yaml

from .config import check_facets, check_percentage, yaml_error

SUPPLY_TIERS = ('tier_1', 'tier_2', 'sub_contractor')
MARKETS = ('CN-A', 'HK', 'US', 'JP', 'TW', 'KR', 'EU', 'PRIVATE', 'OTHER')
PUBLIC_MARKETS = tuple(market for market in MARKETS if market != 'PRIVATE')


def load_companies(directory, path, nodes, facets, errors, cards=None,
                   allow_legacy=False, normalize=None):
    companies = []
    ids = set()
    if not path.is_dir():
        errors.append('paths.companies: directory missing')
        return companies
    for card in cards if cards is not None else sorted(path.glob('*.md')):
        if not card.resolve().is_relative_to(directory.resolve()):
            errors.append(f'{card.name}: company card escapes ontology directory')
            continue
        try:
            text = card.read_text(encoding='utf-8')
            parts = text.split('---', 2)
            if len(parts) != 3 or parts[0].strip():
                raise ValueError('expected YAML frontmatter')
            company = yaml.safe_load(parts[1])
            if not isinstance(company, dict):
                raise ValueError('expected mapping')
        except yaml.YAMLError as exc:
            errors.append(f'{card.name}: {yaml_error(exc)}')
            continue
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f'{card.name}: {exc}')
            continue
        if normalize:
            normalize(company, card, errors)
        name_errors = []
        check_no_host_paths(company.get('name'), 'company', name_errors)
        label = f'{card.name} ({company.get("name", "company")})' if not name_errors else 'company'
        path_errors = []
        check_no_host_paths(company, label, path_errors)
        if path_errors:
            errors.extend(path_errors)
            continue
        for field in ('company_id', 'name'):
            if not isinstance(company.get(field), str) or not company[field].strip():
                errors.append(f'{label}.{field}: required string')
        validate_security_identity(company, label, allow_legacy, errors)
        ident = company.get('company_id')
        if isinstance(ident, str):
            if ident in ids:
                errors.append(f'{label}.company_id: duplicate {ident}')
            ids.add(ident)
        exposures = company.get('exposures')
        legacy_only = exposures is None and allow_legacy and ('chain_nodes' in company or 'chain_adjacent' in company)
        company.pop('legacy_only', None)
        if legacy_only:
            exposures = legacy_exposures(company, label, errors)
            company['legacy_only'] = True
        if not isinstance(exposures, list):
            errors.append(f'{label}.exposures: expected list'
                          + ('; add business exposures or legacy chain fields' if allow_legacy else ''))
            exposures = []
        business_ids = set()
        assigned = {'direct': set(), 'adjacent': set()}
        declared = set()
        for i, exposure in enumerate(exposures):
            if not isinstance(exposure, dict):
                errors.append(f'{label}.exposures[{i}]: expected mapping')
                continue
            node = exposure.get('node')
            context = f'{label} node {node} exposure {exposure.get("business_id", i)}'
            business_id = exposure.get('business_id')
            if not isinstance(business_id, str) or not business_id.strip() or business_id in business_ids:
                errors.append(f'{context}.business_id: required unique string')
            else:
                business_ids.add(business_id)
            if not isinstance(node, str) or node not in nodes:
                errors.append(f'{context}.node: unknown node')
            if isinstance(node, str):
                declared.add(node)
            role = exposure.get('role')
            if role not in ('direct', 'adjacent'):
                errors.append(f'{context}.role: expected direct or adjacent')
            elif isinstance(node, str):
                assigned[role].add(node)
            check_facets(exposure, context, facets, errors)
            if legacy_only:
                continue
            validate_business_exposure(exposure, context, directory, errors)
        if not legacy_only:
            for field, role in (('chain_nodes', 'direct'), ('chain_adjacent', 'adjacent')):
                if field in company:
                    values = company[field]
                    if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                        errors.append(f'{label}.{field}: expected node list')
                    else:
                        for node in sorted(set(values) ^ assigned[role]):
                            errors.append(f'{label} node {node}: {field} disagrees with exposures')
        validate_chain_grade(company, label, nodes, declared, errors)
        company['exposures'] = exposures
        companies.append(company)
    return companies



CNA_PREFIX = re.compile(r'^(SH|SZ|BJ)[.\-_]?(\d{6})$')
CNA_SUFFIX = re.compile(r'^(\d{6})\.(SH|SZ|BJ)$')
CNA_BARE = re.compile(r'^(\d{6})$')
HK_SUFFIX = re.compile(r'^(\d{1,5})\.HK$')
HK_PREFIX = re.compile(r'^HK[.\-_]?(\d{1,5})$')
HK_BARE = re.compile(r'^(\d{1,5})$')


def infer_market_from_ticker(ticker):
    raw = ticker.strip().upper()
    if CNA_PREFIX.fullmatch(raw) or CNA_SUFFIX.fullmatch(raw):
        return 'CN-A'
    if HK_SUFFIX.fullmatch(raw) or HK_PREFIX.fullmatch(raw):
        return 'HK'
    return None


def normalize_ticker(ticker, market=None):
    raw = ticker.strip().upper()
    resolved = market or infer_market_from_ticker(raw)
    if resolved == 'CN-A':
        match = CNA_PREFIX.fullmatch(raw)
        if match:
            return f'{match[2]}.{match[1]}'
        match = CNA_SUFFIX.fullmatch(raw)
        if match:
            return f'{match[1]}.{match[2]}'
        match = CNA_BARE.fullmatch(raw)
        if match:
            digits = match[1]
            if digits.startswith(('6', '900')):
                return f'{digits}.SH'
            if digits.startswith(('0', '2', '3')):
                return f'{digits}.SZ'
            if digits.startswith(('4', '8', '92')):
                return f'{digits}.BJ'
        return raw
    if resolved == 'HK':
        match = HK_SUFFIX.fullmatch(raw) or HK_PREFIX.fullmatch(raw) or HK_BARE.fullmatch(raw)
        if match:
            return f'{int(match[1]):05d}.HK'
        return raw
    return raw


def validate_security_identity(company, label, allow_legacy, errors):
    market = company.get('market')
    has_market = 'market' in company
    if has_market and (not isinstance(market, str) or market not in MARKETS):
        errors.append(f'{label}.market: expected one of {" / ".join(MARKETS)}; got {market!r}')
    is_private = market == 'PRIVATE'
    ticker = company.get('ticker')
    if is_private:
        if 'ticker' in company and ticker is not None and not isinstance(ticker, str):
            errors.append(f'{label}.ticker: expected string or null for PRIVATE market')
    elif not allow_legacy or (isinstance(market, str) and market in PUBLIC_MARKETS):
        if not isinstance(ticker, str) or not ticker.strip():
            errors.append(f'{label}.ticker: required string')
    listings = company.get('listings')
    if listings is None:
        return
    if not isinstance(listings, list):
        errors.append(f'{label}.listings: expected list of security listings')
        return
    seen = set()
    if isinstance(ticker, str) and ticker.strip():
        primary_market = (
            market if isinstance(market, str) and market in PUBLIC_MARKETS
            else (infer_market_from_ticker(ticker) if not has_market else None)
        )
        if primary_market:
            seen.add((primary_market, normalize_ticker(ticker, primary_market)))
    for idx, entry in enumerate(listings):
        context = f'{label}.listings[{idx}]'
        if not isinstance(entry, dict):
            errors.append(f'{context}: expected mapping')
            continue
        entry_market = entry.get('market')
        entry_ticker = entry.get('ticker')
        market_ok = isinstance(entry_market, str) and entry_market in PUBLIC_MARKETS
        if not market_ok:
            errors.append(f'{context}.market: expected one of {" / ".join(PUBLIC_MARKETS)}; got {entry_market!r}')
        ticker_ok = isinstance(entry_ticker, str) and bool(entry_ticker.strip())
        if not ticker_ok:
            errors.append(f'{context}.ticker: required string')
        if market_ok and ticker_ok:
            key = (entry_market, normalize_ticker(entry_ticker, entry_market))
            if key in seen:
                errors.append(f'{context}: duplicate security listing ({key[0]}, {key[1]})')
            else:
                seen.add(key)

def check_evidence_paths(directory, values, context, errors):
    """Shared strict check for evidence lists: existing files relative to the ontology root."""
    if not isinstance(values, list) or not values:
        errors.append(f'{context}.evidence: expected nonempty list')
        return
    for value in values:
        if (not isinstance(value, str) or not value or Path(value).is_absolute()
            or PureWindowsPath(value).is_absolute() or PureWindowsPath(value).drive
            or '\0' in value or '..' in Path(value.replace('\\', '/')).parts or '\\' in value
            or not (directory / value).resolve().is_relative_to(directory.resolve())
            or not (directory / value).is_file()):
            detail = '' if isinstance(value, str) and '\0' in value else f' {value!r}'
            errors.append(f'{context}.evidence: invalid or missing{detail}; use an existing file within the ontology directory')


def validate_business_exposure(exposure, context, directory, errors):
    if exposure.get('commercial') not in (None, '研发', '验证', '试产', '在售') or 'commercial' not in exposure:
        errors.append(f'{context}.commercial: invalid')
    if not isinstance(exposure.get('revenue_disclosed'), str) or not exposure['revenue_disclosed'].strip():
        errors.append(f'{context}.revenue_disclosed: required string')
    try:
        if not isinstance(exposure.get('as_of'), str):
            raise ValueError()
        date.fromisoformat(exposure['as_of'])
    except ValueError:
        errors.append(f'{context}.as_of: expected ISO date string')
    if exposure.get('verification_status') not in ('unverified', 'verified', 'disputed', 'outdated'):
        errors.append(f'{context}.verification_status: invalid')
    check_quantitative_exposure(exposure, context, errors)
    check_evidence_paths(directory, exposure.get('evidence'), context, errors)


def check_quantitative_exposure(exposure, context, errors):
    """Validate optional size-of-business fields; absence means unknown, not zero."""
    for field in ('revenue_exposure_pct', 'profit_contribution_pct'):
        value = exposure.get(field)
        if value is None:
            continue
        if isinstance(value, list):
            valid = (len(value) == 2 and check_percentage(value[0]) and check_percentage(value[1])
                     and value[0] <= value[1])
            if not valid:
                errors.append(f'{context}.{field}: expected 0-100 number or ascending [low, high]')
        elif not check_percentage(value):
            errors.append(f'{context}.{field}: expected 0-100 number or ascending [low, high]')
    # Explicit null means "unknown" for every optional field, so omission and null behave alike.
    tier = exposure.get('supply_tier')
    if tier is not None and tier not in SUPPLY_TIERS:
        errors.append(f'{context}.supply_tier: expected tier_1, tier_2 or sub_contractor')
    anchors = exposure.get('customer_anchors')
    if anchors is not None and anchors != [] and (not isinstance(anchors, list)
                                                  or any(not isinstance(a, str) or not a.strip() for a in anchors)):
        errors.append(f'{context}.customer_anchors: expected list of names')


def legacy_exposures(company, label, errors):
    """Read-only view of legacy chain fields; coverage reports the card as unmigrated."""
    records = []
    company_id = company.get('company_id', 'legacy')
    for field, role in (('chain_nodes', 'direct'), ('chain_adjacent', 'adjacent')):
        values = company.get(field)
        if values is None:
            continue
        if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
            errors.append(f'{label}.{field}: expected node list')
            continue
        for node in values:
            records.append({'business_id': f'{company_id}:{node}', 'node': node, 'role': role,
                            'facets': [], 'commercial': None, 'revenue_disclosed': '未知',
                            'as_of': None, 'verification_status': 'unverified',
                            'evidence': [], 'legacy': True})
    return records


def validate_chain_grade(company, label, nodes, declared, errors):
    grades = company.get('chain_grade')
    if grades is None:
        return
    if not isinstance(grades, dict):
        errors.append(f'{label}.chain_grade: expected mapping of node ids to grade lists')
        return
    for node, values in grades.items():
        context = f'{label} node {node}'
        if not isinstance(node, str) or node not in nodes:
            errors.append(f'{context}.chain_grade: unknown node')
        elif node not in declared:
            errors.append(f'{context}.chain_grade: not declared in chain_nodes, chain_adjacent, or exposures')
        if not isinstance(values, list) or not values or any(not isinstance(v, str) or not v.strip() for v in values):
            errors.append(f'{context}.chain_grade: expected nonempty grade list')


# shortcut: free text cannot distinguish every path from a label; use explicit path fields for strict validation.
HOST_PATH = re.compile(
    r'(?:/(?:Users|home|root|Volumes|private|tmp|etc|var|opt|mnt|srv|usr|media|run|用户)(?:/|\b)'
    r'|~[/\\]|[A-Za-z]:[/\\]|\\\\[^\s\\]+\\[^\s\\]+'
    r'|(?<![\w.])/(?=[^\s/]*[A-Za-z0-9])[^\s/]+/[^\s/]+)'
)
URL_OR_CLOSING_TAG = re.compile(r"https?://[^\s<>\"']+|</[A-Za-z][A-Za-z0-9:-]*\s*>", re.IGNORECASE)


def check_no_host_paths(value, label, errors, field=''):
    """Reject host paths without exposing their contents in diagnostics."""
    if isinstance(value, dict):
        for index, (key, child) in enumerate(value.items()):
            if key == 'evidence':
                continue
            key_field = f'{field}[key {index}]'
            check_no_host_paths(key, label, errors, key_field)
            child_field = f'{field}.{key}' if isinstance(key, str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key) else key_field
            check_no_host_paths(child, label, errors, child_field)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            check_no_host_paths(child, label, errors, f'{field}[{index}]')
    elif isinstance(value, str) and HOST_PATH.search(URL_OR_CLOSING_TAG.sub('', value)):
        errors.append(f'{label}{field}: host absolute path is not allowed')
