#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

TOPIC="${1:-How container shipping changed global trade}"

if [[ ! -d ".venv" ]]; then
  echo "Virtualenv missing. Run ./scripts/bootstrap_mac.sh first." >&2
  exit 1
fi

source .venv/bin/activate
python -m app.main verify-live-run "$TOPIC" --launch cli
