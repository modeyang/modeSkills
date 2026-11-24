"""Load and validate a generic ontology configuration and edge list."""
import re

import yaml

RELATIONS = {'feeds', 'uses', 'processed_into', 'adjacent_to', 'competes_with', 'substitute_for'}
# Neutral, directional phrasing: the arrow always reads from 'from' to 'to'.
RELATION_SEMANTICS = {
    'feeds': '前者的产出是后者的输入',
    'uses': '前者在实现中消费后者',
    'processed_into': '前者经加工成为后者',
    'adjacent_to': '两者结构相邻，无直接供应关系',
    'competes_with': '两者在同一需求下竞争',
    'substitute_for': '前者是后者的技术路线替代',
}
CONFIDENCE_LABELS = {'high': '高置信度', 'medium': '中置信度', 'low': '低置信度'}
# Lifecycle stage is optional: an absent stage stays unknown, never inferred as mature.
STAGE_LABELS = {
    'R&D': '研发 R&D',
    '0_to_1': '0→1',
    '1_to_10': '1→10',
    'mature': '成熟',
    'declining': '衰退',
}
GLOBAL_ALIGNMENT_LABELS = {
    'global_supply_chain': '切入海外龙头供应链',
    'domestic_substitution': '对标国产替代',
}
NODE_KINDS = ('supply', 'sink', 'external', 'bridge')
NODE_ID = re.compile(r'^[a-z][a-z0-9]*\.[a-z0-9_]+(?:\.[a-z0-9_]+)+$')
SLUG = re.compile(r'^[a-z][a-z0-9-]*$')


def yaml_error(exc):
    mark = getattr(exc, 'problem_mark', None)
    location = f' at line {mark.line + 1}, column {mark.column + 1}' if mark else ''
    return f'invalid YAML{location}'


def load(directory, config_path=None):
    errors = []
    try:
        config = yaml.safe_load((config_path or directory / 'ontology.yaml').read_text(encoding='utf-8'))
    except yaml.YAMLError as exc:
        return None, [f'ontology.yaml: {yaml_error(exc)}']
    except (OSError, UnicodeError) as exc:
        return None, [f'ontology.yaml: {exc}']
    if not isinstance(config, dict):
        return None, ['ontology.yaml: expected mapping']
    from .companies import check_evidence_paths, check_no_host_paths
    for key in ('title', 'subtitle', 'segments', 'facets', 'nodes', 'relation_labels'):
        check_no_host_paths(config.get(key), key, errors)
    relation_labels = config.get('relation_labels', {})
    if not isinstance(relation_labels, dict) or any(
            not isinstance(key, str) or not isinstance(label, str) or not label.strip()
            for key, label in relation_labels.items()):
        errors.append('relation_labels: expected mapping of relation ids to nonempty labels')
    if errors:
        return None, errors
    if type(config.get('schema_version')) is not int or config['schema_version'] != 1:
        errors.append('schema_version: expected 1')
    for key in ('id', 'title', 'subtitle', 'adapter'):
        if not isinstance(config.get(key), str) or not config[key].strip():
            errors.append(f'{key}: required string')
    if not isinstance(config.get('id'), str) or not SLUG.fullmatch(config['id']):
        errors.append('id: expected slug')
    if config.get('adapter') not in ('generic', 'investrag'):
        errors.append('adapter: expected generic or investrag')
    root = config.get('root', config.get('id', '').split('-')[0] if isinstance(config.get('id'), str) else '')
    if not isinstance(root, str) or not re.fullmatch(r'[a-z][a-z0-9]*', root):
        errors.append('root: invalid')
        root = ''
    if 'edge_kind' in config:
        if not isinstance(config['edge_kind'], str) or not config['edge_kind'].strip():
            errors.append('edge_kind: expected a nonempty string')
        if config.get('adapter') != 'investrag':
            errors.append('edge_kind: supported only by the investrag adapter')
    if 'allow_missing_edges' in config and not isinstance(config['allow_missing_edges'], bool):
        errors.append('allow_missing_edges: expected boolean')
    if 'heat_path_kind' in config and (not isinstance(config['heat_path_kind'], str)
                                       or not config['heat_path_kind'].strip()
                                       or config.get('adapter') != 'investrag'):
        errors.append('heat_path_kind: expected a nonempty string supported only by the investrag adapter')
    from .adapters import make_adapter
    adapter = make_adapter(directory, config.get('adapter'), config.get('paths'), errors,
                           config.get('edge_kind'), config.get('allow_missing_edges', False),
                           config.get('heat_path_kind'))
    original_config = dict(config)
    if config.get('adapter') == 'investrag' and 'nodes' not in config:
        facet_ids = {item.get('id') for item in config.get('facets', []) if isinstance(item, dict)} if isinstance(config.get('facets'), list) else set()
        config['nodes'] = adapter.nodes(facet_ids, errors)
        path_errors = []
        check_no_host_paths(config['nodes'], 'nodes', path_errors)
        if path_errors:
            return None, path_errors
    collections = {}
    for key in ('segments', 'facets', 'nodes'):
        value = config.get(key)
        if not isinstance(value, list) or (key != 'facets' and not value):
            errors.append(f'{key}: expected list' + (' with entries' if key != 'facets' else ''))
            value = []
        ids = set()
        for index, item in enumerate(value):
            label = f'{key}[{index}]'
            if not isinstance(item, dict):
                errors.append(f'{label}: expected mapping')
                continue
            ident = item.get('id')
            if not isinstance(ident, str) or not ident:
                errors.append(f'{label}.id: required string')
                continue
            if ident in ids:
                errors.append(f'{label}: duplicate id {ident}')
            ids.add(ident)
            for field in (('label', 'short') if key == 'segments' else ('label',) if key == 'facets' else ('name', 'segment', 'summary', 'bottleneck')):
                if (not isinstance(item.get(field), str) or
                        (not item[field].strip() and not (key == 'nodes' and field == 'bottleneck'
                         and config.get('adapter') == 'investrag' and 'nodes' not in original_config))):
                    errors.append(f'{ident}.{field}: required string')
            if key == 'nodes' and (not NODE_ID.fullmatch(ident) or not ident.startswith(root + '.')):
                errors.append(f'{ident}: invalid node id/root')
            if key == 'nodes' and 'stage' in item and (
                    not isinstance(item['stage'], str) or item['stage'] not in STAGE_LABELS):
                errors.append(f'{ident}.stage: expected one of {" / ".join(STAGE_LABELS)}; got {item["stage"]!r}')
            if key == 'nodes' and 'node_kind' in item and (
                    not isinstance(item['node_kind'], str) or item['node_kind'] not in NODE_KINDS):
                errors.append(f'{ident}.node_kind: expected one of {" / ".join(NODE_KINDS)}; got {item["node_kind"]!r}')
            if key == 'nodes' and 'global_benchmark' in item and (
                    not isinstance(item['global_benchmark'], str) or not item['global_benchmark'].strip()):
                errors.append(f'{ident}.global_benchmark: expected non-empty string')
            if key == 'nodes' and 'evidence' in item:
                check_evidence_paths(directory, item['evidence'], ident, errors)
            if (key == 'nodes' and isinstance(item.get('segment'), str)
                    and isinstance(ident, str) and NODE_ID.fullmatch(ident)
                    and ident.split('.')[1] != item['segment']):
                errors.append(f'{ident}: segment {item["segment"]!r} disagrees with node id')
        collections[key] = ids
    for item in config.get('nodes', []) if isinstance(config.get('nodes'), list) else []:
        if not isinstance(item, dict):
            continue
        ident = item.get('id', 'node')
        if not isinstance(item.get('segment'), str) or item['segment'] not in collections['segments']:
            errors.append(f'{ident}: unknown segment {item.get("segment")}')
        check_facets(item, ident, collections['facets'], errors)
        check_economic_profile(item, ident, errors)
    if 'theses' in config:
        theses = config['theses']
        if not isinstance(theses, list):
            errors.append('theses: expected list')
        else:
            seen_theses = set()
            for index, thesis in enumerate(theses):
                if not isinstance(thesis, dict):
                    errors.append(f'theses[{index}]: expected mapping')
                    continue
                ident = thesis.get('id')
                label = f'thesis {ident!r}' if ident is not None else f'theses[{index}]'
                if not isinstance(ident, str) or not SLUG.fullmatch(ident):
                    errors.append(f'{label}.id: expected slug')
                elif ident in seen_theses:
                    errors.append(f'{label}.id: duplicate')
                else:
                    seen_theses.add(ident)
                if not isinstance(thesis.get('statement'), str) or not thesis['statement'].strip():
                    errors.append(f'{label}.statement: required non-empty string')
                for field in ('critical_path', 'key_drivers', 'falsification_triggers'):
                    values = thesis.get(field)
                    if not isinstance(values, list) or not values or any(
                            not isinstance(value, str) or not value.strip() for value in values):
                        errors.append(f'{label}.{field}: expected non-empty string list')
                    elif field == 'critical_path':
                        for node in values:
                            if node not in collections['nodes']:
                                errors.append(f'{label}.critical_path: unknown node {node}')
    edges = adapter.edges(errors)
    path_errors = []
    check_no_host_paths(edges, 'edges', path_errors)
    errors.extend(path_errors)
    for index, edge in enumerate(edges):
        label = f'edges[{index}]'
        if not isinstance(edge, dict):
            errors.append(f'{label}: expected mapping')
            continue
        for key in ('from', 'to'):
            if not isinstance(edge.get(key), str) or edge[key] not in collections['nodes']:
                errors.append(f'{label}.{key}: unknown node {edge.get(key)}')
        if not isinstance(edge.get('relation'), str) or edge['relation'] not in RELATIONS:
            errors.append(f'{label}: unknown relation {edge.get("relation")}')
        if not isinstance(edge.get('confidence'), str) or edge['confidence'] not in CONFIDENCE_LABELS:
            errors.append(f'{label}: invalid confidence')
        check_facets(edge, label, collections['facets'], errors)
        check_edge_economics(edge, label, errors)
        if edge.get('relation') == 'substitute_for':
            tipping = edge.get('tipping_point')
            if tipping is not None and (not isinstance(tipping, str) or not tipping.strip()):
                errors.append(f'{label} ({edge.get("from")} → {edge.get("to")}): substitute_for tipping_point must be a non-empty string or null')
        if 'evidence' in edge:
            check_evidence_paths(directory, edge['evidence'], label, errors)
    companies = adapter.companies(collections['nodes'], collections['facets'], errors)
    for company in companies:
        for exposure in company.get('exposures') or []:
            if not isinstance(exposure, dict) or 'global_alignment' not in exposure:
                continue
            alignment = exposure['global_alignment']
            if not isinstance(alignment, str) or alignment not in GLOBAL_ALIGNMENT_LABELS:
                context = (f'{company.get("name")} node {exposure.get("node")} '
                           f'exposure {exposure.get("business_id")}')
                errors.append(f'{context}.global_alignment: expected global_supply_chain or domestic_substitution; got {alignment!r}')
    heat_paths = adapter.heat_paths(collections['nodes'], collections['facets'], errors)
    path_errors = []
    check_no_host_paths(heat_paths, 'heat_paths', path_errors)
    if path_errors:
        return None, path_errors
    return {'config': config, 'edges': edges, 'paths': adapter.paths, 'companies': companies,
            'heat_paths': heat_paths, 'directory': directory,
            'unmapped_cards': getattr(adapter, 'unmapped_cards', [])}, errors


def check_facets(item, label, known, errors):
    facets = item.get('facets')
    if not isinstance(facets, list) or any(not isinstance(f, str) or f not in known for f in facets):
        errors.append(f'{label}.facets: expected known facet ids')


CAPEX_INTENSITY = ('high', 'medium', 'low')
PRICING_POWER = ('cost_pass_through', 'absorbed', 'squeezed')


def check_percentage(value):
    """Accept a 0-100 number, so unverified shares stay optional rather than guessed."""
    return type(value) in (int, float) and 0 <= value <= 100


def check_economic_profile(node, label, errors):
    """Validate optional node economics; a missing share stays unknown, never zero."""
    for field in ('bom_share_pct', 'cr3_cr5'):
        if field in node and not check_percentage(node[field]):
            errors.append(f'{label}.{field}: expected 0-100 number')
    if 'capex_intensity' in node and node['capex_intensity'] not in CAPEX_INTENSITY:
        errors.append(f'{label}.capex_intensity: expected high, medium or low')
    size = node.get('market_size')
    if size is None:
        return
    year = size.get('as_of') if isinstance(size, dict) else None
    if (not isinstance(size, dict) or type(size.get('value')) not in (int, float)
            or size['value'] <= 0 or type(size.get('value')) is bool
            or not isinstance(size.get('unit'), str) or not size['unit'].strip()
            or type(year) is not int or not 1900 <= year <= 2100):
        errors.append(f'{label}.market_size: expected positive value, unit and as_of year within 1900-2100')


def check_edge_economics(edge, label, errors):
    if 'pricing_power' in edge and edge['pricing_power'] not in PRICING_POWER:
        errors.append(f'{label}.pricing_power: expected cost_pass_through, absorbed or squeezed')
    if 'cost_sensitivity' in edge and not check_percentage(edge['cost_sensitivity']):
        errors.append(f'{label}.cost_sensitivity: expected 0-100 number')
