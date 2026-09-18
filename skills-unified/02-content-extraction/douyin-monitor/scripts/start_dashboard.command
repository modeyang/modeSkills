#!/bin/sh

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SKILL_DIR=$(dirname -- "$SCRIPT_DIR")

if ! UV_EXECUTABLE=$(command -v uv 2>&1); then
    printf 'Error: uv is required to start the Douyin Monitor dashboard.\n' >&2
    exit 127
fi

cd "$SKILL_DIR"

# Never inherit the launching shell's instrumentation: a broker proxy makes
# every LLM analysis call fail, and an injected sitecustomize shim aborts the
# digest cache pruning.
unset HTTP_PROXY HTTPS_PROXY http_proxy https_proxy ALL_PROXY all_proxy
unset PYTHONPATH PYTHONSTARTUP

exec uv run python -m web.server "$@"
