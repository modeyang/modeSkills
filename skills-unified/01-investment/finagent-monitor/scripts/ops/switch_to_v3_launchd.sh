#!/bin/bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT_DIR/scripts/finagent-runtime-paths.sh"
mkdir -p "$FINAGENT_LOG_DIR"
V3_SRC="$ROOT_DIR/references/com.nexalpha.finagent-monitor.v3.plist"
LAUNCH_DIR="$HOME/Library/LaunchAgents"
V2_DST="$LAUNCH_DIR/com.nexalpha.finagent-monitor.plist"
V3_DST="$LAUNCH_DIR/com.nexalpha.finagent-monitor.v3.plist"

mkdir -p "$LAUNCH_DIR"

if [[ ! -f "$V3_SRC" ]]; then
  echo "[ERROR] v3 plist not found: $V3_SRC" >&2
  exit 1
fi

# Stop v2 if loaded. Ignore if it does not exist.
launchctl bootout "gui/$(id -u)" "$V2_DST" >/dev/null 2>&1 || true
launchctl unload "$V2_DST" >/dev/null 2>&1 || true

NODE_BIN="$(dirname "$(command -v node || printf '%s' /opt/homebrew/bin/node)")"
sed -e "s|@SKILL_DIR@|$ROOT_DIR|g" -e "s|@DATA_DIR@|$FINAGENT_DATA_DIR|g" -e "s|@NODE_BIN@|$NODE_BIN|g" "$V3_SRC" > "$V3_DST"
plutil -lint "$V3_DST" >/dev/null
launchctl bootstrap "gui/$(id -u)" "$V3_DST" >/dev/null 2>&1 || launchctl load "$V3_DST"
launchctl kickstart -k "gui/$(id -u)/com.nexalpha.finagent-monitor.v3" >/dev/null 2>&1 || true

echo "[OK] switched to v3 launchd"
launchctl list | rg 'com\.nexalpha\.finagent-monitor(\.v3)?' || true
