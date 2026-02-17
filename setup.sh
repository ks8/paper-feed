#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "==> Setting up RSS Papers Feed in $PROJECT_DIR"

# 1. Create virtualenv
if [ ! -d "venv" ]; then
    echo "--> Creating Python virtual environment..."
    python3 -m venv venv
else
    echo "--> Virtual environment already exists, skipping."
fi

# 2. Install dependencies
echo "--> Installing Python dependencies (this may take a few minutes)..."
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install -r requirements.txt -q
echo "--> Dependencies installed."

# 3. Create data directory
mkdir -p data

# 4. Copy config template if config.yaml doesn't exist
if [ ! -f "config.yaml" ]; then
    cp config.example.yaml config.yaml
    echo "--> Created config.yaml from template. EDIT IT before running."
else
    echo "--> config.yaml already exists, skipping."
fi

# 5. Install LaunchAgent
echo "--> Installing LaunchAgent..."
bash launchagent/install_agent.sh

echo ""
echo "==> Setup complete!"
echo ""
echo "Next steps:"
echo "  1. Edit config.yaml with your research interests"
echo "  2. Run: bash run.sh"
echo "  3. Open: http://localhost:8000"
echo "  4. Trigger a fetch: curl -X POST http://localhost:8000/api/fetch/trigger"
