#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -d ".venv" ]]; then
  echo "Virtualenv missing. Run ./scripts/bootstrap_mac.sh first." >&2
  exit 1
fi

source .venv/bin/activate
export APP_PORT="${APP_PORT:-47173}"

python -m app.main serve
