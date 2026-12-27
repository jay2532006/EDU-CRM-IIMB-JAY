#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Installing system packages (postgresql, nginx, nodejs, npm, curl)..."
sudo apt-get update -qq
sudo apt-get install -y postgresql nginx nodejs npm curl ca-certificates

# Stop system-wide nginx & postgresql services so our project-local instances own their ports.
sudo systemctl stop nginx || true
sudo systemctl disable nginx || true

if ! command -v uv >/dev/null 2>&1; then
  echo "==> Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

echo "==> Creating Python 3.14 virtualenv and installing backend dependencies..."
uv venv --python 3.14 .venv --seed
.venv/bin/python -m pip install --quiet --disable-pip-version-check --only-binary :all: -r backend/requirements.txt

echo "==> Installing web dependencies and building frontend..."
npm ci --prefix web --ignore-scripts --no-audit --no-fund
npm run build --prefix web

echo "==> Initializing EduCRM (tools, certs, secrets, database, seed)..."
.venv/bin/python deploy/linux.py init

echo ""
echo "Setup complete! Next:"
echo "  1. Fill in .env (LIVEKIT_*, GEMINI_API_KEY or AI_MODE=rules)"
echo "  2. Start EduCRM:  .venv/bin/python deploy/linux.py start"
