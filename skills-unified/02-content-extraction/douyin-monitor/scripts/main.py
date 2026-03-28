#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Entrypoint for the redesigned douyin-monitor CLI."""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.cli import run_cli


def main() -> None:
    """Run the CLI and exit with its status code."""
    raise SystemExit(run_cli(sys.argv[1:]))


if __name__ == "__main__":
    main()
