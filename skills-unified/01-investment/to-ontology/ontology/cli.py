"""CLI for validating and building an offline ontology graph."""
import argparse
import json
import os
import tempfile
from pathlib import Path
import sys

from .build import render
from .config import load
from .coverage import coverage


def main():
    parser = argparse.ArgumentParser(description='Build an offline ontology graph')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('validate', 'build', 'coverage'):
        command = commands.add_parser(name)
        command.add_argument('ontology_dir', type=Path)
        if name == 'coverage':
            command.add_argument('--json', action='store_true')
        if name == 'build':
            command.add_argument('--out', type=Path)
    args = parser.parse_args()
    data, errors = load(args.ontology_dir)
    manifest = coverage(data, errors)
    if args.command == 'coverage':
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 1 if errors else 0
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    if args.command == 'build':
        out = args.out or data['paths']['output'] / 'index.html'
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
