"""CLI for validating and building an offline ontology graph."""
import argparse
from pathlib import Path
import sys

from .build import render
from .config import load


def main():
    parser = argparse.ArgumentParser(description='Build an offline ontology graph')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('validate', 'build'):
        command = commands.add_parser(name)
        command.add_argument('ontology_dir', type=Path)
        if name == 'build':
            command.add_argument('--out', type=Path)
    args = parser.parse_args()
    data, errors = load(args.ontology_dir)
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    if args.command == 'build':
        out = args.out or data['paths']['output'] / 'index.html'
        try:
            content = render(data, out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(content, encoding='utf-8')
        except OSError as exc:
            print(f'build: {exc}', file=sys.stderr)
            return 2
        print(f'Built {out}')
    else:
        print('Valid ontology')
    return 0


if __name__ == '__main__':
    sys.exit(main())
