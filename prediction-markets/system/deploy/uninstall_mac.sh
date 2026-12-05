#!/bin/bash
# Stops and removes the launchd services. Keeps ~/.pmbot (ledger, data, config).
for svc in paper dashboard collect live; do
  launchctl bootout "gui/$(id -u)/com.pmbot.$svc" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/com.pmbot.$svc.plist"
done
echo "pmbot services removed. Data kept in ~/.pmbot"
