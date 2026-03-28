#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -d ".venv" ]]; then
  echo "Virtualenv missing. Run ./scripts/bootstrap_mac.sh first." >&2
  exit 1
fi

source .venv/bin/activate

ruff check .
ruff format --check .
pytest -q
pytest tests/e2e -q
python -m app.main healthcheck
python -m app.main verify-live-suite
