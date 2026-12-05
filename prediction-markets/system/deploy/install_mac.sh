#!/bin/bash
# One-step install on macOS (Apple Silicon). Safe to re-run. Installs PAPER mode only.
set -euo pipefail
SYSTEM_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; assert sys.version_info >= (3,11), "need Python 3.11+ (brew install python@3.12)"'
mkdir -p "$HOME/.pmbot"; chmod 700 "$HOME/.pmbot"
"$PY" -m venv "$HOME/.pmbot/venv"
"$HOME/.pmbot/venv/bin/pip" install -q --upgrade pip
"$HOME/.pmbot/venv/bin/pip" install -q -r "$SYSTEM_DIR/requirements.txt"
VPY="$HOME/.pmbot/venv/bin/python"
for f in paper collect; do
  [ -f "$HOME/.pmbot/$f.toml" ] || cp "$SYSTEM_DIR/config/$f.example.toml" "$HOME/.pmbot/$f.toml"
done
"$VPY" -m pmbot status --config "$HOME/.pmbot/paper.toml" >/dev/null 2>&1 || true
for svc in paper dashboard ${PMBOT_WITH_COLLECTOR:+collect}; do
  dst="$HOME/Library/LaunchAgents/com.pmbot.$svc.plist"
  sed -e "s#__PYTHON__#$VPY#g" -e "s#__HOME__#$HOME#g" -e "s#__SYSTEM_DIR__#$SYSTEM_DIR#g" \
      "$SYSTEM_DIR/deploy/com.pmbot.$svc.plist" > "$dst"
  launchctl bootout "gui/$(id -u)/com.pmbot.$svc" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$dst"
done
echo "Installed. Dashboard: http://127.0.0.1:8765   Logs: ~/.pmbot/*.log"
echo "Stop everything:  $SYSTEM_DIR/deploy/uninstall_mac.sh   Emergency stop: $VPY -m pmbot kill --config ~/.pmbot/paper.toml"
