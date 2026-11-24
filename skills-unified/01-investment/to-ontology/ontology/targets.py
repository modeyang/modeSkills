"""Unified multi-ontology target resolution and loading."""
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
import re

import yaml

from .config import load, yaml_error
from .graph import contains_host_path


class TargetArgumentError(ValueError):
    """Raised when CLI target arguments or manifest syntax/safety are invalid."""


class TargetLoadError(RuntimeError):
    """Raised in fail-fast mode when one or more ontology targets fail to load."""

    def __init__(self, failures):
        self.failures = failures
        lines = []
        for failure in failures:
            target = failure['target']
            for err in failure['errors']:
                lines.append(f'{target}: {err}')
        super().__init__('\n'.join(lines))


@dataclass(frozen=True)
class TargetSpec:
    directory: Path
    config_path: Path | None
    adapter: str
    target_id: str
    precheck_error: str | None = None


@dataclass
class LoadedOntology:
    ontology_id: str
    title: str
    adapter: str
    data: dict


def add_target_arguments(parser):
    """Attach shared multi-ontology target arguments to a subparser."""
    parser.add_argument(
        '--ontology',
        action='append',
        type=Path,
        default=[],
        help='generic standalone ontology directory (repeatable)',
    )
    parser.add_argument(
        '--investrag-root',
        type=Path,
        default=None,
        help='shared INVESTRAG knowledge base root directory',
    )
    parser.add_argument(
        '--registry',
        action='append',
        type=Path,
        default=[],
        help='INVESTRAG ontology YAML file or directory of configs (repeatable)',
    )
    parser.add_argument(
        '--manifest',
        type=Path,
        default=None,
        help='Ontology Manifest YAML declaring generic and/or investrag targets',
    )
    parser.add_argument(
        '--skip-invalid',
        action='store_true',
        help='skip invalid ontologies and record them in skipped_ontologies',
    )


def sanitize_error_text(text: str) -> str:
    """Strip host absolute paths from diagnostic messages."""
    if not isinstance(text, str):
        return 'invalid ontology error'
    if not contains_host_path(text):
        return text
    cleaned = re.sub(r"'[^']*'", "'<path>'", text)
    cleaned = re.sub(r'"[^"]*"', '"<path>"', cleaned)
    if contains_host_path(cleaned):
        return 'ontology error (host path redacted)'
    return cleaned


def _safe_target_id(adapter: str, directory: Path, config_path: Path | None) -> str:
    config_file = config_path or (directory / 'ontology.yaml')
    try:
        if config_file.is_file():
            raw = yaml.safe_load(config_file.read_text(encoding='utf-8'))
            if isinstance(raw, dict) and isinstance(raw.get('id'), str) and raw['id'].strip():
                ident = raw['id'].strip()
                if not contains_host_path(ident):
                    return ident
    except (OSError, UnicodeError, yaml.YAMLError):
        pass
    if config_path is not None:
        stem = config_path.parent.name if config_path.name == 'ontology.yaml' else config_path.stem
        return f'{adapter}:{stem or "config"}'
    return f'{adapter}:{directory.name or "ontology"}'


def _resolve_manifest_relative_path(base_dir: Path, raw_value, context: str) -> Path:
    """Resolve a path relative to manifest directory, rejecting absolute paths or escapes."""
    if not isinstance(raw_value, str) or not raw_value.strip():
        raise TargetArgumentError(f'{context}: expected non-empty relative path string')
    value = raw_value.strip()
    if ('\0' in value or '\\' in value or value.startswith('~')
            or Path(value).is_absolute()
            or PureWindowsPath(value).is_absolute()
            or PureWindowsPath(value).drive
            or '..' in Path(value).parts
            or contains_host_path(value)):
        raise TargetArgumentError(f'{context}: path must stay relative within the manifest directory')
    resolved_base = base_dir.resolve()
    candidate = (base_dir / value)
    resolved_candidate = candidate.resolve()
    if not resolved_candidate.is_relative_to(resolved_base):
        raise TargetArgumentError(f'{context}: path escapes manifest directory')
    return candidate


def _scan_registry_configs(registry_path: Path) -> list[Path]:
    """Expand a single registry YAML file or a directory of ontology YAMLs deterministically."""
    if not registry_path.exists():
        raise TargetArgumentError(f'registry not found: {registry_path.name}')
    if registry_path.is_file():
        return [registry_path]
    if not registry_path.is_dir():
        raise TargetArgumentError(f'registry must be a YAML file or directory: {registry_path.name}')
    root_resolved = registry_path.resolve()
    found: dict[Path, Path] = {}
    for candidate in sorted(registry_path.iterdir(), key=lambda p: p.name):
        if candidate.is_file() and candidate.suffix.lower() in ('.yaml', '.yml'):
            if not candidate.resolve().is_relative_to(root_resolved):
                raise TargetArgumentError(f'registry entry escapes registry directory: {candidate.name}')
            found[candidate.resolve()] = candidate
        elif candidate.is_dir():
            nested = candidate / 'ontology.yaml'
            if nested.is_file():
                if not nested.resolve().is_relative_to(root_resolved):
                    raise TargetArgumentError(f'registry entry escapes registry directory: {candidate.name}/ontology.yaml')
                found[nested.resolve()] = nested
    configs = sorted(found.values(), key=lambda p: p.relative_to(registry_path).as_posix())
    if not configs:
        raise TargetArgumentError(f'registry directory contains no ontology YAML files: {registry_path.name}')
    return configs


def _expand_investrag_targets(investrag_root: Path, registries) -> list[TargetSpec]:
    root = Path(investrag_root)
    if not root.is_dir():
        return [TargetSpec(root, None, 'investrag', _safe_target_id('investrag', root, None),
                           precheck_error='investrag root directory not found')]
    reg_list = list(registries or ())
    if not reg_list:
        default_cfg = root / 'ontology.yaml'
        if default_cfg.is_file():
            return [TargetSpec(root, default_cfg, 'investrag', _safe_target_id('investrag', root, default_cfg))]
        raise TargetArgumentError('--investrag-root requires --registry <dir_or_yaml>')
    specs: list[TargetSpec] = []
    for reg in reg_list:
        reg_path = Path(reg)
        if not reg_path.exists():
            specs.append(
                TargetSpec(
                    root,
                    reg_path,
                    'investrag',
                    _safe_target_id('investrag', root, reg_path),
                    precheck_error=f'registry not found: {reg_path.name}',
                )
            )
            continue
        for cfg in _scan_registry_configs(reg_path):
            specs.append(TargetSpec(root, cfg, 'investrag', _safe_target_id('investrag', root, cfg)))
    return specs


def _load_manifest_targets(manifest_path: Path) -> list[TargetSpec]:
    path = Path(manifest_path)
    if not path.is_file():
        raise TargetArgumentError(f'manifest not found: {path.name}')
    try:
        doc = yaml.safe_load(path.read_text(encoding='utf-8'))
    except yaml.YAMLError as exc:
        raise TargetArgumentError(f'manifest: {yaml_error(exc)}') from exc
    except (OSError, UnicodeError) as exc:
        raise TargetArgumentError(f'manifest: {sanitize_error_text(str(exc))}') from exc
    if not isinstance(doc, dict):
        raise TargetArgumentError('manifest: expected YAML mapping')
    if 'schema_version' in doc and (type(doc['schema_version']) is not int or doc['schema_version'] != 1):
        raise TargetArgumentError('manifest.schema_version: expected 1')
    entries = doc.get('targets')
    if not isinstance(entries, list) or not entries:
        raise TargetArgumentError('manifest.targets: expected non-empty list')

    base_dir = path.parent
    specs: list[TargetSpec] = []
    for idx, entry in enumerate(entries):
        ctx = f'manifest.targets[{idx}]'
        if not isinstance(entry, dict):
            raise TargetArgumentError(f'{ctx}: expected mapping')
        adapter = entry.get('adapter')
        if adapter is None:
            adapter = 'investrag' if 'investrag_root' in entry else 'generic'
        if adapter not in ('generic', 'investrag'):
            raise TargetArgumentError(f'{ctx}.adapter: expected generic or investrag')
        if adapter == 'generic':
            target_dir = _resolve_manifest_relative_path(base_dir, entry.get('path'), f'{ctx}.path')
            specs.append(TargetSpec(target_dir, None, 'generic', _safe_target_id('generic', target_dir, None)))
        else:
            root_dir = _resolve_manifest_relative_path(base_dir, entry.get('investrag_root'), f'{ctx}.investrag_root')
            raw_reg = entry.get('registry')
            if raw_reg is None:
                reg_paths = []
            elif isinstance(raw_reg, str):
                reg_paths = [_resolve_manifest_relative_path(base_dir, raw_reg, f'{ctx}.registry')]
            elif isinstance(raw_reg, list) and raw_reg:
                reg_paths = [
                    _resolve_manifest_relative_path(base_dir, item, f'{ctx}.registry[{r_idx}]')
                    for r_idx, item in enumerate(raw_reg)
                ]
            else:
                raise TargetArgumentError(f'{ctx}.registry: expected relative path string or non-empty list')
            specs.extend(_expand_investrag_targets(root_dir, reg_paths))
    return specs


def _dedupe_specs(specs: list[TargetSpec]) -> list[TargetSpec]:
    seen = set()
    unique = []
    for spec in specs:
        resolved_dir = spec.directory.resolve()
        resolved_cfg = (spec.config_path or (spec.directory / 'ontology.yaml')).resolve()
        key = (resolved_dir, resolved_cfg)
        if key in seen:
            continue
        seen.add(key)
        unique.append(spec)
    return unique


def resolve_targets(ontologies=(), investrag_root=None, registries=(), manifest=None) -> list[TargetSpec]:
    """Resolve CLI target options into a deduplicated, deterministic list of TargetSpec."""
    specs: list[TargetSpec] = []
    if manifest is not None:
        specs.extend(_load_manifest_targets(manifest))
    for directory in ontologies or ():
        path = Path(directory)
        specs.append(TargetSpec(path, None, 'generic', _safe_target_id('generic', path, None)))
    if registries and investrag_root is None:
        raise TargetArgumentError('--registry requires --investrag-root')
    if investrag_root is not None:
        specs.extend(_expand_investrag_targets(investrag_root, registries))
    if not specs:
        raise TargetArgumentError('specify at least one target via --ontology, --investrag-root/--registry, or --manifest')
    return _dedupe_specs(specs)


def load_targets(ontologies=(), investrag_root=None, registries=(), manifest=None, skip_invalid=False):
    """Load and validate all resolved ontology targets."""
    specs = resolve_targets(ontologies, investrag_root, registries, manifest)
    loaded: list[LoadedOntology] = []
    skipped: list[dict] = []
    failures: list[dict] = []
    seen_ids: set[str] = set()

    for spec in specs:
        if spec.precheck_error:
            data, errors = None, [spec.precheck_error]
        else:
            data, errors = load(spec.directory, spec.config_path)
        sanitized = [sanitize_error_text(err) for err in errors]
        if not sanitized and data is not None:
            ontology_id = data['config']['id']
            if ontology_id in seen_ids:
                sanitized.append(f'duplicate ontology id {ontology_id!r}')
            else:
                seen_ids.add(ontology_id)
                loaded.append(
                    LoadedOntology(
                        ontology_id=ontology_id,
                        title=data['config']['title'],
                        adapter=data['config']['adapter'],
                        data=data,
                    )
                )
                continue
        entry = {
            'target': (
                data['config']['id']
                if data and isinstance(data.get('config'), dict) and isinstance(data['config'].get('id'), str)
                and not contains_host_path(data['config']['id'])
                else spec.target_id
            ),
            'adapter': spec.adapter,
            'errors': sanitized or ['unable to load ontology'],
        }
        if skip_invalid:
            skipped.append(entry)
        else:
            failures.append(entry)

    if failures:
        raise TargetLoadError(failures)
    return loaded, skipped
