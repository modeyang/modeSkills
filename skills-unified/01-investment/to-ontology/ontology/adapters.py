"""Filesystem adapters for ontology inputs and output locations."""
import json
import re
from datetime import date, datetime
from pathlib import Path, PureWindowsPath

import yaml

from .companies import load_companies, validate_business_exposure
from .config import NODE_ID, yaml_error

GENERIC_PATH_KEYS = ('sources', 'extracted', 'companies', 'concept', 'edges', 'output')
GENERIC_DIRECTORIES = ('sources', 'extracted', 'companies')
GENERIC_FILES = ('concept', 'edges')
INVESTRAG_PATH_KEYS = GENERIC_PATH_KEYS + ('source_index', 'concepts')
INVESTRAG_DIRECTORIES = GENERIC_DIRECTORIES + ('source_index', 'concepts')


def normalize_marks(raw):
    marks = []
    raw = re.sub(r'(M\d+(?::[A-Za-z]+)?)\s*([–\-~])\s*(M\d+)', r'\1\2\3', raw)
    for part in re.split(r'[、,;/|\s]+', raw):
        if not part or part in ('—', '-', '–'):
            continue
        span = re.fullmatch(r'M(\d+)(?::([A-Za-z]+))?[–\-~]M(\d+)(?::([A-Za-z]+))?', part)
        if not span:
            marks.append(part)
            continue
        start, start_tag, end, end_tag = span.groups()
        if int(start) > int(end):
            marks.append(part)
            continue
        for value in range(int(start), int(end) + 1):
            tag = end_tag if value == int(end) else start_tag if value == int(start) else None
            marks.append(f'M{value}' + (f':{tag}' if tag else ''))
    return marks


def resolve_paths(directory, paths, errors, required=GENERIC_PATH_KEYS,
                  directories=GENERIC_DIRECTORIES, files=GENERIC_FILES):
    """Resolve configured relative paths, appending actionable errors."""
    resolved = {}
    if not isinstance(paths, dict):
        paths = {}
    for key in dict.fromkeys((*required, *paths)):
        value = paths.get(key)
        if (not isinstance(value, str) or not value or Path(value).is_absolute()
                or PureWindowsPath(value).drive or '\\' in value
                or '..' in Path(value).parts):
            errors.append(f'paths.{key}: {value!r}; provide a safe relative path within the ontology directory')
            continue
        path = directory / value
        if not path.resolve().is_relative_to(directory.resolve()):
            errors.append(f'paths.{key}: {value!r} escapes ontology directory; choose a path inside it')
            continue
        resolved[key] = path
        if key in directories and not path.is_dir():
            errors.append(f'paths.{key}: directory {value!r} missing; create it or update the path')
        elif key in files and not path.is_file():
            errors.append(f'paths.{key}: file {value!r} missing; create it or update the path')
    return resolved


class GenericAdapter:
    """Resolve configured paths and load generic edge and company records."""

    def __init__(self, directory, paths, errors):
        self.directory = directory
        self.paths = resolve_paths(directory, paths, errors)

    def nodes(self, facets, errors):
        return []

    def edges(self, errors):
        path = self.paths.get('edges')
        if not path or not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or not isinstance(data.get('edges'), list):
                errors.append(f'paths.edges: {path.name}: expected edges list')
                return []
            return data['edges']
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append(f'paths.edges: {path.name}: {exc}')
            return []

    def companies(self, nodes, facets, errors):
        path = self.paths.get('companies')
        return load_companies(self.directory, path, nodes, facets, errors) if path and path.is_dir() else []

    def heat_paths(self, node_ids, facet_ids, errors):
        return []


class InvestragAdapter(GenericAdapter):
    """Read INVESTRAG knowledge-base layout, including legacy chain fields."""

    def __init__(self, directory, paths, errors, edge_kind=None, allow_missing_edges=False,
                 heat_path_kind=None):
        self.directory = directory
        self.edge_kind = edge_kind
        self.heat_path_kind = heat_path_kind
        self.allow_missing_edges = allow_missing_edges
        embedded = isinstance(edge_kind, str) and bool(edge_kind.strip())
        required = INVESTRAG_PATH_KEYS if not embedded else tuple(k for k in INVESTRAG_PATH_KEYS if k != 'edges')
        if embedded and isinstance(paths, dict) and 'edges' in paths:
            required += ('edges',)
        files = GENERIC_FILES if not embedded else ('concept',)
        self.paths = resolve_paths(directory, paths, errors, required,
                                   INVESTRAG_DIRECTORIES, files)

    def nodes(self, facets, errors):
        path = self.paths.get('concept')
        if not path or not path.is_file():
            return []
        try:
            lines = path.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeError) as exc:
            errors.append(f'{path.name}: {exc}')
            return []
        nodes = {}
        header = None
        for line in lines:
            if not line.startswith('|'):
                header = None
                continue
            cells = [re.sub(r'[*`]+', '', c.strip()).strip()
                     for c in line.strip().strip('|').split('|')]
            if cells and cells[0].lower() in ('id', '节点'):
                header = [cell.lower() for cell in cells]
                if (header[0] == '节点' and {'已有映射', '新增候选'} & set(header)
                        and not {'名称', '说明'} & set(header)):
                    header = None
                    continue
                header[0] = 'id'
                continue
            if not header or len(cells) != len(header):
                continue
            row = dict(zip(header, cells, strict=True))
            ident = row['id']
            if not re.fullmatch(r'[a-z][a-z0-9]*\.[a-z0-9_]+(?:\.[a-z0-9_]+)+', ident):
                continue
            marks = normalize_marks(row.get('代际') or row.get('标记', ''))
            nodes[ident] = {'id': ident, 'name': row.get('名称') or ident.rsplit('.', 1)[-1],
                          'segment': ident.split('.')[1],
                          'summary': row.get('术语来源') or row.get('说明') or '本体卡节点表',
                          'source': row.get('术语来源', '本体卡节点表'),
                          'bottleneck': row.get('卡点', ''),
                          'facets': [mark for mark in marks if mark in facets],
                          'grades': marks, 'external': row.get('外部本体', ''),
                          'upstreamText': row.get('上游') or row.get('输入', ''),
                          'downstreamText': row.get('下游') or row.get('输出', '')}
        if not nodes:
            errors.append(f'paths.concept: {path.name}: no nodes found; provide a table with an ID or 节点 header')
        return list(nodes.values())

    def edges(self, errors):
        if self.edge_kind is None:
            return super().edges(errors)
        if not isinstance(self.edge_kind, str) or not self.edge_kind.strip():
            errors.append('edge_kind: expected a nonempty string')
            return []
        path = self.paths.get('concept')
        if not path or not path.is_file():
            return []
        try:
            text = path.read_text(encoding='utf-8')
            blocks = []
            for match in re.finditer(r'```json[^\S\n]*\n(.*?)(\n```|\Z)', text, re.S):
                if not match.group(2):
                    errors.append(f'{path.name}: unclosed JSON block while reading edges of kind {self.edge_kind!r}')
                    continue
                try:
                    block = json.loads(match.group(1))
                except ValueError:
                    errors.append(f'{path.name}: malformed JSON block while reading edges of kind {self.edge_kind!r}')
                    continue
                if isinstance(block, dict) and block.get('_kind') == self.edge_kind:
                    blocks.append(block)
            if not blocks and self.allow_missing_edges:
                return []
            if not blocks or not isinstance(blocks[0].get('edges'), list):
                errors.append(f'{path.name}: expected valid edge block of kind {self.edge_kind!r}')
                return []
            return [dict(edge, relation=edge.get('relation', 'feeds'), confidence=edge.get('confidence', 'low'), facets=edge.get('facets', [])) if isinstance(edge, dict) else edge
                    for edge in blocks[0]['edges']]
        except (OSError, UnicodeError) as exc:
            errors.append(f'{path.name}: {exc}')
            return []

    def heat_paths(self, node_ids, facet_ids, errors):
        kind = self.heat_path_kind
        if not kind:
            return []
        path = self.paths.get('concept')
        if not path or not path.is_file():
            return []
        try:
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as exc:
            errors.append(f'{path.name}: {exc}')
            return []
        blocks = []
        for match in re.finditer(r'```json[^\S\n]*\n(.*?)(\n```|\Z)', text, re.S):
            if not match.group(2):
                errors.append(f'{path.name}: unclosed JSON block while reading heat paths of kind {kind!r}')
                continue
            try:
                block = json.loads(match.group(1))
            except ValueError:
                errors.append(f'{path.name}: malformed JSON block while reading heat paths of kind {kind!r}')
                continue
            if isinstance(block, dict) and block.get('_kind') == kind:
                blocks.append(block)
        if len(blocks) != 1 or not isinstance(blocks[0].get('paths'), list):
            errors.append(f'{path.name}: expected one valid heat path block of kind {kind!r}')
            return []
        paths = []
        for index, item in enumerate(blocks[0]['paths']):
            label = f'{path.name}: heat_paths[{index}]'
            if not isinstance(item, dict):
                errors.append(f'{label}: expected mapping')
                continue
            nodes = item.get('nodes')
            if (not isinstance(item.get('label'), str) or not item['label'].strip()
                    or not isinstance(nodes, list) or len(nodes) < 2
                    or any(not isinstance(node, str) or node not in node_ids for node in nodes)):
                errors.append(f'{label}: expected label and at least two known nodes')
                continue
            route, phase = item.get('route'), item.get('phase')
            if any(mark is not None and (not isinstance(mark, str) or mark not in facet_ids)
                   for mark in (route, phase)):
                errors.append(f'{label}: route and phase must be known facets')
                continue
            conditional = item.get('conditional', '')
            evidence = item.get('evidence', [])
            if not isinstance(conditional, str) or not isinstance(evidence, list):
                errors.append(f'{label}: conditional must be a string and evidence a list')
                continue
            safe_evidence = []
            for ref in evidence:
                relative = Path(ref) if isinstance(ref, str) else Path('/')
                target = self.directory / relative
                if (not isinstance(ref, str) or not ref or relative.is_absolute()
                        or PureWindowsPath(ref).drive or PureWindowsPath(ref).is_absolute()
                        or '\\' in ref or '..' in relative.parts
                        or not target.resolve().is_relative_to(self.directory.resolve())
                        or not target.is_file()):
                    errors.append(f'{label}: invalid or missing evidence')
                else:
                    safe_evidence.append(ref)
            paths.append({'id': item.get('id', str(index)), 'label': item['label'],
                          'nodes': nodes, 'route': route, 'phase': phase,
                          'conditional': conditional, 'evidence': safe_evidence})
        return paths

    def companies(self, nodes, facets, errors):
        path = self.paths.get('companies')
        if not path or not path.is_dir():
            return []
        # INVESTRAG stores cards flat and one directory deep (02_knowledge/companies/<code>_<name>/).
        cards = sorted(path.glob('*.md')) + sorted(path.glob('*/*.md'))
        # Cards in one shared directory belong to many industries; only cards touching this root are validated.
        root = next(iter(nodes), '').split('.', 1)[0] + '.'
        selected = []
        self.unmapped_cards = []
        for card in cards:
            if not card.resolve().is_relative_to(self.directory.resolve()):
                errors.append(f'{card.name}: company card escapes ontology directory')
                continue
            company = read_frontmatter(card, errors)
            if isinstance(company, dict):
                for field in ('chain_nodes', 'chain_adjacent'):
                    if field in company and (not isinstance(company[field], list) or any(
                            not isinstance(node, str) or not NODE_ID.fullmatch(node) for node in company[field])):
                        errors.append(f'{card.name}: {field}: expected list of node strings')
                grades = company.get('chain_grade')
                if grades is not None and (not isinstance(grades, dict) or any(
                        not isinstance(node, str) or not NODE_ID.fullmatch(node)
                        or not isinstance(values, list) or not values
                        or any(not isinstance(value, str) or not value.strip() for value in values)
                        for node, values in grades.items())):
                    errors.append(f'{card.name}: chain_grade: expected mapping of node ids to nonempty grade lists')
                for field in ('exposures', 'chain_exposures'):
                    if field not in company:
                        continue
                    value = company[field]
                    if not isinstance(value, list):
                        errors.append(f'{card.name}: {field}: expected list')
                    else:
                        for index, item in enumerate(value):
                            if not isinstance(item, dict) or not isinstance(item.get('node'), str) or not NODE_ID.fullmatch(item['node']):
                                errors.append(f'{card.name}: {field}[{index}]: expected mapping with a node string')
                            elif not item['node'].startswith(root):
                                context = f'{card.name}: {field}[{index}]'
                                if not isinstance(item.get('business_id'), str) or not item['business_id'].strip():
                                    errors.append(f'{context}.business_id: required string')
                                if item.get('role') not in ('direct', 'adjacent'):
                                    errors.append(f'{context}.role: expected direct or adjacent')
                                item_facets = item.get('facets', [])
                                if not isinstance(item_facets, list) or any(not isinstance(f, str) or not f.strip() for f in item_facets):
                                    errors.append(f'{context}.facets: expected list of facet strings')
                                normalized = dict(item)
                                normalized.setdefault('commercial', None)
                                normalized.setdefault('revenue_disclosed', '未知')
                                if isinstance(normalized.get('as_of'), (date, datetime)):
                                    normalized['as_of'] = normalized['as_of'].isoformat()
                                validate_business_exposure(normalized, context, self.directory, errors, redact=True)
            if card_nodes(company, root):
                selected.append(card)
            elif isinstance(company, dict) and not card_nodes(company, ''):
                self.unmapped_cards.append(card.name)
        def normalize(company, card, errors):
            normalize_investrag_card(company, card, errors, root)

        companies = load_companies(self.directory, path, nodes, facets, errors, cards=selected,
                                   allow_legacy=True, normalize=normalize)
        return companies


def read_frontmatter(card, errors):
    parts = []
    try:
        parts = card.read_text(encoding='utf-8').split('---', 2)
        if len(parts) != 3 or parts[0].strip():
            if len(parts) == 2 and not parts[0].strip():
                errors.append(f'{card.name}: missing closing YAML frontmatter delimiter')
            else:
                errors.append(f'{card.name}: expected YAML frontmatter')
            return None
        company = yaml.safe_load(parts[1])
        if not isinstance(company, dict):
            errors.append(f'{card.name}: expected YAML frontmatter mapping')
            return None
        return company
    except yaml.YAMLError as exc:
        errors.append(f'{card.name}: {yaml_error(exc)}')
        return None
    except (OSError, UnicodeError, ValueError):
        errors.append(f'{card.name}: unable to read company card')
        return None


def card_nodes(company, prefix):
    """Whether a card maps any node, optionally only under the given root prefix."""
    if not isinstance(company, dict):
        return False
    values = []
    for field in ('chain_nodes', 'chain_adjacent'):
        value = company.get(field)
        values += value if isinstance(value, list) else [value]
    for field in ('exposures', 'chain_exposures'):
        value = company.get(field)
        if isinstance(value, list):
            values += [item.get('node') for item in value if isinstance(item, dict)]
    grades = company.get('chain_grade')
    if isinstance(grades, dict):
        values += list(grades)
    return any(isinstance(value, str) and value.startswith(prefix) for value in values)


def normalize_investrag_card(company, card, errors, root=''):
    """Map INVESTRAG field names, keeping only mappings for the selected industry."""
    def normalize_dates(value):
        if isinstance(value, (date, datetime)):
            return value.isoformat()
        if isinstance(value, dict):
            return {key: normalize_dates(child) for key, child in value.items()}
        if isinstance(value, list):
            return [normalize_dates(child) for child in value]
        return value
    company.update(normalize_dates(company))
    if not company.get('ticker') and isinstance(company.get('code'), str):
        company['ticker'] = company['code']
    if not isinstance(company.get('company_id'), str) or not company['company_id'].strip():
        company['company_id'] = card.stem
    if not isinstance(company.get('name'), str) or not company['name'].strip():
        title = company.get('title')
        company['name'] = title if isinstance(title, str) and title.strip() else re.sub(r'^(?:company_)?[^_]+_', '', card.stem)
    for field in ('chain_nodes', 'chain_adjacent'):
        if isinstance(company.get(field), list):
            company[field] = [node for node in company[field] if not isinstance(node, str) or node.startswith(root)]
    for field in ('exposures', 'chain_exposures'):
        if isinstance(company.get(field), list):
            company[field] = [item for item in company[field]
                              if not isinstance(item, dict) or not isinstance(item.get('node'), str) or item['node'].startswith(root)]
    if isinstance(company.get('chain_grade'), dict):
        company['chain_grade'] = {node: value for node, value in company['chain_grade'].items()
                                  if not isinstance(node, str) or node.startswith(root)}
    for field in ('exposures', 'chain_exposures'):
        if isinstance(company.get(field), list):
            for exposure in company[field]:
                if isinstance(exposure, dict):
                    exposure.setdefault('facets', [])
                    exposure.setdefault('commercial', None)
                    exposure.setdefault('revenue_disclosed', '未知')
    if 'chain_exposures' in company:
        if 'exposures' in company and company['exposures'] != company['chain_exposures']:
            errors.append(f'{card.name}: exposures and chain_exposures disagree; keep one business-level list')
        company.setdefault('exposures', company['chain_exposures'])


def make_adapter(directory, name, paths, errors, edge_kind=None, allow_missing_edges=False,
                 heat_path_kind=None):
    if name == 'investrag':
        return InvestragAdapter(directory, paths, errors, edge_kind, allow_missing_edges,
                                heat_path_kind)
    return GenericAdapter(directory, paths, errors)
