#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$SCRIPT_DIR/finagent-runtime-paths.sh"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LABEL="com.nexalpha.finagent-monitor.dashboard"
PLIST_SOURCE="$ROOT_DIR/references/${LABEL}.plist"
PLIST_TARGET="$HOME/Library/LaunchAgents/${LABEL}.plist"
LOG_DIR="$FINAGENT_LOG_DIR"
DOMAIN="gui/$(id -u)"

mkdir -p "$LOG_DIR"

require_macos() {
  if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "This service script requires macOS launchd." >&2
    exit 1
  fi
}

service_exists() {
  launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1
}

install_service() {
  require_macos
  mkdir -p "$HOME/Library/LaunchAgents"
  local tmp_plist
  tmp_plist="$(mktemp "${PLIST_TARGET}.XXXXXX")"
  trap 'rm -f "$tmp_plist"' RETURN
  local node_bin
  node_bin="$(dirname "$(command -v node || printf '%s' /opt/homebrew/bin/node)")"
  sed -e "s|@SKILL_DIR@|$ROOT_DIR|g" -e "s|@DATA_DIR@|$FINAGENT_DATA_DIR|g" -e "s|@NODE_BIN@|$node_bin|g" "$PLIST_SOURCE" > "$tmp_plist"
  plutil -lint "$tmp_plist" >/dev/null
  mv "$tmp_plist" "$PLIST_TARGET"
  trap - RETURN
  launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
  launchctl bootstrap "$DOMAIN" "$PLIST_TARGET"
  echo "Installed and started $LABEL"
  echo "Dashboard: http://127.0.0.1:8766"
}

start_service() {
  require_macos
  if [[ ! -f "$PLIST_TARGET" ]]; then
    install_service
    return
  fi
  if service_exists; then
    echo "$LABEL is already running"
    return
  fi
  launchctl bootstrap "$DOMAIN" "$PLIST_TARGET"
  echo "Started $LABEL"
}

stop_service() {
  require_macos
  launchctl bootout "$DOMAIN/$LABEL" >/dev/null 2>&1 || true
  echo "Stopped $LABEL"
}

restart_service() {
  stop_service
  start_service
}

status_service() {
  require_macos
  if service_exists; then
    launchctl print "$DOMAIN/$LABEL"
  else
    echo "$LABEL is not running"
    if [[ -f "$PLIST_TARGET" ]]; then
      echo "Installed plist: $PLIST_TARGET"
    else
      echo "Installed plist: no"
    fi
    return 1
  fi
}

uninstall_service() {
  require_macos
  stop_service
  rm -f "$PLIST_TARGET"
  echo "Uninstalled $LABEL"
}

case "${1:-status}" in
  install) install_service ;;
  start) start_service ;;
  stop) stop_service ;;
  restart) restart_service ;;
  status) status_service ;;
  uninstall) uninstall_service ;;
  *)
    echo "Usage: $0 {install|start|stop|restart|status|uninstall}" >&2
    exit 2
    ;;
esac
