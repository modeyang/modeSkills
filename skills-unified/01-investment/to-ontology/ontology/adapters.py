"""Filesystem adapters for ontology inputs and output locations."""
import json
from pathlib import Path, PureWindowsPath

from .companies import load_companies

GENERIC_PATH_KEYS = ('sources', 'extracted', 'companies', 'concept', 'edges', 'output')
GENERIC_DIRECTORIES = ('sources', 'extracted', 'companies')
GENERIC_FILES = ('concept', 'edges')
INVESTRAG_PATH_KEYS = GENERIC_PATH_KEYS + ('source_index', 'concepts')
INVESTRAG_DIRECTORIES = GENERIC_DIRECTORIES + ('source_index', 'concepts')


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

    def __init__(self, directory, paths, errors):
        self.directory = directory
        self.paths = resolve_paths(directory, paths, errors, INVESTRAG_PATH_KEYS,
                                   INVESTRAG_DIRECTORIES, GENERIC_FILES)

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


def make_adapter(directory, name, paths, errors):
    return (InvestragAdapter if name == 'investrag' else GenericAdapter)(directory, paths, errors)
