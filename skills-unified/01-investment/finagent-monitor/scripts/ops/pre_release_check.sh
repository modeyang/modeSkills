#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT_DIR"

DB_PATH="${FINAGENT_DB_PATH:-$ROOT_DIR/scripts/v3/data/finagent_monitor_v3.db}"
REPORTS_DIR="${FINAGENT_REPORTS_DIR:-$ROOT_DIR/scripts/v3/reports}"
WINDOW_HOURS="${FINAGENT_ACCEPTANCE_WINDOW_HOURS:-72}"

echo "[1/4] run unit regressions"
PYTHONPATH=scripts/v3 python3 -m unittest discover -s scripts/v3/tests -p 'test_*.py' -v

echo "[2/4] run acceptance report"
PYTHONPATH=scripts/v3 python3 scripts/v3/ops/acceptance_report.py \
  --db-path "$DB_PATH" \
  --reports-dir "$REPORTS_DIR" \
  --window-hours "$WINDOW_HOURS"

echo "[3/4] run healthcheck"
bash scripts/finagent-monitor-v3-healthcheck.sh

echo "[4/4] verify launchd config compatibility"
if ! rg -n "<string>auto</string>" references/com.nexalpha.finagent-monitor.v3.plist >/dev/null; then
  echo "[ERROR] v3 plist does not pass scheduler mode as 'auto'" >&2
  exit 1
fi
if ! bash -n scripts/finagent-monitor-v3-scheduler.sh; then
  echo "[ERROR] scheduler script syntax failed" >&2
  exit 1
fi

echo "[OK] pre-release checks passed"
