#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST_TEMPLATE="$PROJECT_DIR/launchagent/com.user.rss-papers.plist"
AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST_DEST="$AGENTS_DIR/com.user.rss-papers.plist"

mkdir -p "$AGENTS_DIR"

# Substitute __PROJECT_DIR__ with actual path
sed "s|__PROJECT_DIR__|$PROJECT_DIR|g" "$PLIST_TEMPLATE" > "$PLIST_DEST"

# Unload if already loaded (ignore errors if not loaded)
launchctl unload "$PLIST_DEST" 2>/dev/null || true

# Load the agent
launchctl load "$PLIST_DEST"

echo "--> LaunchAgent installed at $PLIST_DEST"
echo "    Service will auto-start on login and restart if it crashes."
echo "    To check status: launchctl list | grep rss-papers"
echo "    To stop:         launchctl unload $PLIST_DEST"
echo "    To restart:      launchctl unload $PLIST_DEST && launchctl load $PLIST_DEST"
