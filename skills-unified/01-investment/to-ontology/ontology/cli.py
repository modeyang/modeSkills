"""CLI for validating and building an offline ontology graph."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import yaml

from .build import render
from .config import SLUG, load, yaml_error
from .companies import MARKETS, PUBLIC_MARKETS
from .coverage import coverage
from .graph import query, export, shock
from .lookup import run_lookup
from .purity import format_pure_plays_table
from .targets import TargetArgumentError, TargetLoadError, add_target_arguments, load_targets, sanitize_error_text
from .watchlist import VALID_ROLES, run_watchlist
from .xray import XRayInputError, read_portfolio_input, run_xray


def scaffold(target, name, title, force):
    if not SLUG.fullmatch(name) or not title.strip():
        print('init: name must be a slug and title must not be empty', file=sys.stderr)
        return 2
    templates = Path(__file__).resolve().parents[1] / 'assets' / 'templates'
    files = {'ontology.yaml': 'ontology.yaml', 'concept.md': 'concept.md',
             'edges.json': 'edges.json', 'company.md': 'companies/example.md',
             'sources/source-index.md': 'sources/source-index.md',
             'extracted/demo-alpha-vision.md': 'extracted/demo-alpha-vision.md'}
    try:
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            raise ValueError('target must be a directory, not a symlink')
        if target.exists() and any(target.iterdir()) and not force:
            raise ValueError('target is non-empty; use --force to merge without overwriting')
        for relative in (*files.values(), 'dist'):
            path = target / relative
            while path != target:
                if path.is_symlink():
                    raise ValueError(f'symlink in target: {path}')
                path = path.parent
        config = yaml.safe_load((templates / 'ontology.yaml').read_text(encoding='utf-8'))
        root = name.split('-', 1)[0]
        config.update(id=name, title=title, root=root)
        config = _reroot(config, root)
        for source, relative in files.items():
            path = target / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            content = (yaml.safe_dump(config, allow_unicode=True, sort_keys=False)
                       if source == 'ontology.yaml' else
                       (templates / source).read_text(encoding='utf-8').replace('demo.', root + '.'))
            try:
                with path.open('x', encoding='utf-8') as output:
                    output.write(content)
            except FileExistsError:
                if not force or not path.is_file():
                    raise
        (target / 'dist').mkdir(parents=True, exist_ok=True)
    except yaml.YAMLError as exc:
        print(f'init: {yaml_error(exc)}', file=sys.stderr)
        return 2
    except (OSError, ValueError) as exc:
        print(f'init: {exc}', file=sys.stderr)
        return 2
    print(f'Initialized {target}')
    return 0


def _reroot(value, root):
    if isinstance(value, dict):
        return {key: _reroot(child, root) for key, child in value.items()}
    if isinstance(value, list):
        return [_reroot(child, root) for child in value]
    if isinstance(value, str):
        return value.replace('demo.', root + '.')
    return value


def main():
    parser = argparse.ArgumentParser(description='Build an offline ontology graph')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('validate', 'build', 'coverage'):
        command = commands.add_parser(name)
        command.add_argument('ontology_dir', type=Path)
        command.add_argument('--config', type=Path, help='ontology configuration file (paths remain relative to ontology_dir)')
        if name == 'coverage':
            command.add_argument('--json', action='store_true')
        if name == 'build':
            command.add_argument('--out', type=Path)
            command.add_argument('--adapter', choices=('generic', 'investrag'),
                                 help='require the adapter declared in ontology.yaml')
    query_parser = commands.add_parser('query')
    query_parser.add_argument('ontology_dir', type=Path)
    query_parser.add_argument('--node')
    direction = query_parser.add_mutually_exclusive_group()
    direction.add_argument('--upstream', action='store_true')
    direction.add_argument('--downstream', action='store_true')
    query_parser.add_argument('--depth', type=int, default=1)
    query_parser.add_argument('--pure-plays', action='store_true')
    query_parser.add_argument('--include-adjacent', action='store_true')
    query_parser.add_argument('--theses', action='store_true', help='show declared theses')
    query_parser.add_argument('--stage')
    query_parser.add_argument('--json', action='store_true')
    export_parser = commands.add_parser('export')
    export_parser.add_argument('ontology_dir', type=Path)
    export_parser.add_argument('--format', required=True, choices=('networkx', 'graphml', 'jsonl'))
    shock_parser = commands.add_parser('simulate-shock')
    shock_parser.add_argument('ontology_dir', type=Path)
    shock_parser.add_argument('--node', required=True)
    shock_parser.add_argument('--depth', type=int, required=True)
    shock_parser.add_argument('--json', action='store_true')
    init = commands.add_parser('init', help='scaffold a synthetic ontology')
    init.add_argument('target', type=Path)
    init.add_argument('--name', required=True, help='ontology slug')
    init.add_argument('--title', required=True)
    init.add_argument('--force', action='store_true', help='merge without overwriting existing files')
    lookup_parser = commands.add_parser('lookup', help='cross-ontology lookup by ticker or company name/id')
    add_target_arguments(lookup_parser)
    lookup_key = lookup_parser.add_mutually_exclusive_group(required=True)
    lookup_key.add_argument('--ticker', help='security ticker or bare numeric code')
    lookup_key.add_argument('--query', help='company name or company_id (includes PRIVATE entities)')
    lookup_parser.add_argument('--market', choices=PUBLIC_MARKETS, help='optional market hint to disambiguate bare codes')
    lookup_parser.add_argument('--depth', type=int, default=0, help='directed supply neighbor expansion depth (default: 0)')
    lookup_parser.add_argument('--json', action='store_true', help='emit JSON output')
    watchlist_parser = commands.add_parser('watchlist', help='export read-only Watchlist Contract across loaded ontologies')
    add_target_arguments(watchlist_parser)
    watchlist_parser.add_argument('--node', action='append', default=[], help='filter by node id (repeatable)')
    watchlist_parser.add_argument('--segment', action='append', default=[], help='filter by segment id (repeatable)')
    watchlist_parser.add_argument('--facet', action='append', default=[], help='filter by facet id or key=value (repeatable)')
    watchlist_parser.add_argument('--thesis', action='append', default=[], help='filter by thesis id (repeatable)')
    watchlist_parser.add_argument('--market', action='append', choices=MARKETS, default=[], help='filter by market (repeatable)')
    watchlist_parser.add_argument('--role', choices=VALID_ROLES, default='all', help='exposure role filter (default: all)')
    watchlist_parser.add_argument('--include-external', action='store_true', help='include external node items in main items and reverse indices')
    watchlist_parser.add_argument('--json', action='store_true', help='emit JSON output')
    xray_parser = commands.add_parser('xray', help='stateless redacted portfolio X-Ray & substitution risk radar')
    add_target_arguments(xray_parser)
    xray_parser.add_argument('--input', required=True, help='path to portfolio JSON file or "-" for stdin')
    xray_parser.add_argument('--include-adjacent', action='store_true', help='include detailed adjacent exposure breakdowns in adjacent_reference')
    xray_parser.add_argument('--json', action='store_true', help='emit JSON output')
    args = parser.parse_args()
    if args.command == 'init':
        return scaffold(args.target, args.name, args.title, args.force)
    if args.command == 'lookup':
        try:
            ontologies, skipped = load_targets(
                ontologies=args.ontology,
                investrag_root=args.investrag_root,
                registries=args.registry,
                manifest=args.manifest,
                skip_invalid=args.skip_invalid,
            )
            result = run_lookup(
                ontologies,
                skipped,
                ticker=args.ticker,
                query_text=args.query,
                market=args.market,
                depth=args.depth,
            )
        except TargetArgumentError as exc:
            print(f'lookup: {exc}', file=sys.stderr)
            return 2
        except TargetLoadError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f'lookup: {exc}', file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'watchlist':
        try:
            ontologies, skipped = load_targets(
                ontologies=args.ontology,
                investrag_root=args.investrag_root,
                registries=args.registry,
                manifest=args.manifest,
                skip_invalid=args.skip_invalid,
            )
            result = run_watchlist(
                ontologies,
                skipped,
                nodes=args.node,
                segments=args.segment,
                facets=args.facet,
                theses=args.thesis,
                markets=args.market,
                role=args.role,
                include_external=args.include_external,
            )
        except TargetArgumentError as exc:
            print(f'watchlist: {exc}', file=sys.stderr)
            return 2
        except TargetLoadError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        except ValueError as exc:
            print(f'watchlist: {exc}', file=sys.stderr)
            return 2
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == 'xray':
        try:
            raw_input_text = read_portfolio_input(args.input)
            ontologies, skipped = load_targets(
                ontologies=args.ontology,
                investrag_root=args.investrag_root,
                registries=args.registry,
                manifest=args.manifest,
                skip_invalid=args.skip_invalid,
            )
            result = run_xray(
                ontologies,
                skipped,
                raw_input_text=raw_input_text,
                include_adjacent=args.include_adjacent,
            )
        except (TargetArgumentError, XRayInputError, ValueError) as exc:
            print(f'xray: {sanitize_error_text(str(exc))}', file=sys.stderr)
            return 2
        except TargetLoadError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    data, errors = load(args.ontology_dir, getattr(args, 'config', None))
    if args.command == 'build' and getattr(args, 'adapter', None) and data and data['config'].get('adapter') != args.adapter:
        errors.append(f'adapter: configuration does not match --adapter {args.adapter}')
    manifest = coverage(data, errors)
    if args.command == 'coverage':
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    if args.command in ('validate', 'build'):
        for edge in manifest['missingTippingPoints']:
            print(f'Warning: edges[{edge["index"]}] {edge["from"]} → {edge["to"]}: substitute_for tipping_point unknown', file=sys.stderr)
    if args.command in ('query', 'export', 'simulate-shock'):
        try:
            if args.command == 'export':
                print(export(data, args.format))
            else:
                result = query(data, args) if args.command == 'query' else shock(data, args)
                if args.command == 'query' and args.pure_plays and not args.json:
                    print(format_pure_plays_table(result, node_id=args.node))
                else:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
        except ValueError as exc:
            print(f'{args.command}: {exc}', file=sys.stderr)
            return 2
        return 0
    if args.command == 'build':
        out = args.out or data['paths']['output'] / 'index.html'
        if not out.resolve().is_relative_to(Path(args.ontology_dir).resolve()):
            print('build: --out must be inside the ontology directory', file=sys.stderr)
            return 2
        try:
            content = render(data, out, manifest)
            out.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=out.parent, delete=False) as f:
                    temporary = f.name
                    f.write(content)
                os.replace(temporary, out)
            finally:
                if temporary and os.path.exists(temporary):
                    os.unlink(temporary)
        except OSError as exc:
            print(f'build: {exc}', file=sys.stderr)
            return 2
        print(f'Built {out}')
    else:
        print('Valid ontology')
    return 0


if __name__ == '__main__':
    sys.exit(main())
