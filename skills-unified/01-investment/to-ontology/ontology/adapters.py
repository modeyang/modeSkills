"""Filesystem adapters for ontology inputs and output locations."""
import json
import re
from pathlib import Path, PureWindowsPath

from .companies import load_companies

GENERIC_PATH_KEYS = ('sources', 'extracted', 'companies', 'concept', 'edges', 'output')
GENERIC_DIRECTORIES = ('sources', 'extracted', 'companies')
GENERIC_FILES = ('concept', 'edges')
INVESTRAG_PATH_KEYS = GENERIC_PATH_KEYS + ('source_index', 'concepts')
INVESTRAG_DIRECTORIES = GENERIC_DIRECTORIES + ('source_index', 'concepts')


def normalize_marks(raw):
    marks = []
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
    for key in required:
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


class InvestragAdapter(GenericAdapter):
    """Read INVESTRAG knowledge-base layout, including legacy chain fields."""

    def __init__(self, directory, paths, errors, edge_kind=None):
        self.directory = directory
        self.edge_kind = edge_kind
        required = INVESTRAG_PATH_KEYS if edge_kind is None else tuple(k for k in INVESTRAG_PATH_KEYS if k != 'edges')
        files = GENERIC_FILES if edge_kind is None else ('concept',)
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
        nodes = []
        header = None
        for line in lines:
            if not line.startswith('|'):
                header = None
                continue
            cells = [re.sub(r'[*`]+', '', c.strip()).strip()
                     for c in line.strip().strip('|').split('|')]
            if cells and cells[0].lower() == 'id':
                header = [cell.lower() for cell in cells]
                continue
            if not header or len(cells) != len(header):
                continue
            row = dict(zip(header, cells))
            ident = row['id']
            if not re.fullmatch(r'[a-z][a-z0-9]*\.[a-z0-9_]+(?:\.[a-z0-9_]+)+', ident):
                continue
            marks = normalize_marks(row.get('代际') or row.get('标记', ''))
            nodes.append({'id': ident, 'name': row.get('名称') or ident.rsplit('.', 1)[-1],
                          'segment': ident.split('.')[1],
                          'summary': row.get('术语来源') or '本体卡节点表',
                          'bottleneck': row.get('卡点') or '未标注',
                          'facets': [mark for mark in marks if mark in facets],
                          'grades': marks, 'external': row.get('外部本体', ''),
                          'upstreamText': row.get('上游') or row.get('输入', ''),
                          'downstreamText': row.get('下游') or row.get('输出', '')})
        return nodes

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
            for candidate in re.findall(r'```json\s*\n(.*?)\n```', text, re.S):
                try:
                    block = json.loads(candidate)
                except ValueError:
                    continue
                if isinstance(block, dict) and block.get('_kind') == self.edge_kind:
                    blocks.append(block)
            if len(blocks) != 1 or not isinstance(blocks[0].get('edges'), list):
                errors.append(f'{path.name}: expected one valid edge block of kind {self.edge_kind!r}')
                return []
            return [dict(edge, facets=edge.get('facets', [])) if isinstance(edge, dict) else edge
                    for edge in blocks[0]['edges']]
        except (OSError, UnicodeError) as exc:
            errors.append(f'{path.name}: {exc}')
            return []

    def companies(self, nodes, facets, errors):
        path = self.paths.get('companies')
        if not path or not path.is_dir():
            return []
        # INVESTRAG stores cards flat and one directory deep (02_knowledge/companies/<code>_<name>/).
        cards = sorted(path.glob('*.md')) + sorted(path.glob('*/*.md'))
        return load_companies(self.directory, path, nodes, facets, errors, cards=cards,
                              allow_legacy=True, normalize=normalize_investrag_card)


def normalize_investrag_card(company, card, errors):
    """Map INVESTRAG field names onto the shared company/exposure model."""
    if not company.get('ticker') and isinstance(company.get('code'), str):
        company['ticker'] = company['code']
    if not company.get('company_id'):
        company['company_id'] = card.stem
    if 'chain_exposures' in company:
        if 'exposures' in company and company['exposures'] != company['chain_exposures']:
            errors.append(f'{card.name}: exposures and chain_exposures disagree; keep one business-level list')
        company.setdefault('exposures', company['chain_exposures'])


def make_adapter(directory, name, paths, errors, edge_kind=None):
    if name == 'investrag':
        return InvestragAdapter(directory, paths, errors, edge_kind)
    return GenericAdapter(directory, paths, errors)
