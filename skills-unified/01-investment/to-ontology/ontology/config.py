"""Load and validate a generic ontology configuration and edge list."""
import json
from pathlib import Path, PureWindowsPath
import re

import yaml

RELATIONS = {'feeds', 'uses', 'processed_into', 'adjacent_to', 'competes_with', 'substitute_for'}
NODE_ID = re.compile(r'^[a-z][a-z0-9]*\.[a-z0-9_]+(?:\.[a-z0-9_]+)+$')
SLUG = re.compile(r'^[a-z][a-z0-9-]*$')


def load(directory):
    errors = []
    try:
        config = yaml.safe_load((directory / 'ontology.yaml').read_text(encoding='utf-8'))
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        return None, [f'ontology.yaml: {exc}']
    if not isinstance(config, dict):
        return None, ['ontology.yaml: expected mapping']
    if type(config.get('schema_version')) is not int or config['schema_version'] != 1:
        errors.append('schema_version: expected 1')
    for key in ('id', 'title', 'subtitle', 'adapter'):
        if not isinstance(config.get(key), str) or not config[key].strip():
            errors.append(f'{key}: required string')
    if not isinstance(config.get('id'), str) or not SLUG.fullmatch(config['id']):
        errors.append('id: expected slug')
    if config.get('adapter') != 'generic':
        errors.append('adapter: expected generic')
    root = config.get('root', config.get('id', '').split('-')[0] if isinstance(config.get('id'), str) else '')
    if not isinstance(root, str) or not re.fullmatch(r'[a-z][a-z0-9]*', root):
        errors.append('root: invalid')
        root = ''
    paths = config.get('paths')
    if not isinstance(paths, dict):
        paths = {}
    safe_paths = {}
    for key in ('sources', 'extracted', 'companies', 'output', 'concept', 'edges'):
        value = paths.get(key)
        if not isinstance(value, str) or not value or Path(value).is_absolute() or PureWindowsPath(value).is_absolute() or '..' in Path(value.replace('\\', '/')).parts:
            errors.append(f'paths.{key}: required safe relative path')
        else:
            path = directory / value
            if not path.resolve().is_relative_to(directory.resolve()):
                errors.append(f'paths.{key}: path escapes ontology directory')
            else:
                safe_paths[key] = path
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
                if not isinstance(item.get(field), str) or not item[field].strip():
                    errors.append(f'{ident}.{field}: required string')
            if key == 'nodes' and (not NODE_ID.fullmatch(ident) or not ident.startswith(root + '.')):
                errors.append(f'{ident}: invalid node id/root')
        collections[key] = ids
    for item in config.get('nodes', []) if isinstance(config.get('nodes'), list) else []:
        if not isinstance(item, dict):
            continue
        ident = item.get('id', 'node')
        if not isinstance(item.get('segment'), str) or item['segment'] not in collections['segments']:
            errors.append(f'{ident}: unknown segment {item.get("segment")}')
        check_facets(item, ident, collections['facets'], errors)
    edges = []
    if 'concept' in safe_paths and not safe_paths['concept'].is_file():
        errors.append('paths.concept: file missing')
    if 'edges' in safe_paths:
        try:
            data = json.loads(safe_paths['edges'].read_text(encoding='utf-8'))
            if not isinstance(data, dict) or not isinstance(data.get('edges'), list):
                errors.append('edges.json: expected edges list')
            else:
                edges = data['edges']
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f'edges.json: {exc}')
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
        if not isinstance(edge.get('confidence'), str) or edge['confidence'] not in ('high', 'medium', 'low'):
            errors.append(f'{label}: invalid confidence')
        check_facets(edge, label, collections['facets'], errors)
    from .companies import load_companies
    companies = load_companies(directory, safe_paths['companies'], collections['nodes'], collections['facets'], errors) if 'companies' in safe_paths else []
    return {'config': config, 'edges': edges, 'paths': safe_paths, 'companies': companies, 'directory': directory}, errors


def check_facets(item, label, known, errors):
    facets = item.get('facets')
    if not isinstance(facets, list) or any(not isinstance(f, str) or f not in known for f in facets):
        errors.append(f'{label}.facets: expected known facet ids')
