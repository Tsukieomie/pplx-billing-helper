#!/usr/bin/env bash
# Installs the MCP server as a launchd agent (runs at login, restarts on crash).
set -euo pipefail
cd "$(dirname "$0")/.."
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
# One-time auth token (stored in Keychain, never in a file)
security find-generic-password -a pplx -s pplx-mcp-token >/dev/null 2>&1 || \
  security add-generic-password -a pplx -s pplx-mcp-token -U -w "$(openssl rand -hex 32)"
mkdir -p ~/Library/LaunchAgents ~/Library/Logs
for n in com.pplx.mcp; do
  sed "s|__HOME__|$HOME|g" "deploy/$n.plist" > ~/Library/LaunchAgents/$n.plist
  launchctl bootout "gui/$(id -u)/$n" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" ~/Library/LaunchAgents/$n.plist
done
echo "MCP server up on 127.0.0.1:8765. Print your token with:"
echo "  security find-generic-password -a pplx -s pplx-mcp-token -w"
