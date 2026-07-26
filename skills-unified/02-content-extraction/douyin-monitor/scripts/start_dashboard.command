#!/bin/sh

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(dirname -- "$SCRIPT_DIR")

if ! UV_EXECUTABLE=$(command -v uv 2>&1); then
    printf 'Error: uv is required to start the Douyin Monitor dashboard.\n' >&2
    exit 127
fi

cd "$SKILL_DIR"
exec uv run python -m web.server "$@"
