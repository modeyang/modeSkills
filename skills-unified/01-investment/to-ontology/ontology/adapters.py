"""Generic filesystem adapter for ontology inputs and output locations."""
import json
from pathlib import Path, PureWindowsPath

from .companies import load_companies


class GenericAdapter:
    """Resolve configured paths and load generic edge and company records."""

    def __init__(self, directory, paths, errors):
        self.directory = directory
        self.paths = {}
        if not isinstance(paths, dict):
            paths = {}
        for key in ('sources', 'extracted', 'companies', 'output', 'concept', 'edges'):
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
            self.paths[key] = path
            if key in ('sources', 'extracted', 'companies') and not path.is_dir():
                errors.append(f'paths.{key}: directory {value!r} missing; create it or update the path')
            elif key in ('concept', 'edges') and not path.is_file():
                errors.append(f'paths.{key}: file {value!r} missing; create it or update the path')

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
