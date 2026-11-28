"""Runtime entry for investrag-workflow harness.

Loads step commands from the adapters env file so that the harness
can execute the log writer (and any other configured steps) without
requiring the caller to manually set environment variables each time.
"""

from __future__ import annotations

import os
from pathlib import Path

# Load step commands from the env file so subprocess steps (including log)
# are executed by the harness rather than silently skipped.
_env_file = Path(__file__).parent / "harness" / "adapters" / "investrag-step-commands.env"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _val = _line.split("=", 1)
            _key = _key.strip()
            _val = _val.strip()
            # Only set if not already overridden in the environment.
            if _key and _val and _key not in os.environ:
                os.environ[_key] = _val

from harness.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
