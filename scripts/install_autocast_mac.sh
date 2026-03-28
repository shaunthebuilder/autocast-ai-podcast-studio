#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

log() {
  printf "\n==> %s\n" "$1"
}

note() {
  printf "    %s\n" "$1"
}

fail() {
  printf "Error: %s\n" "$1" >&2
  exit 1
}

ensure_platform() {
  if [[ "$(uname -s)" != "Darwin" ]]; then
    fail "This installer supports macOS only."
  fi
  if [[ "$(uname -m)" != "arm64" ]]; then
    fail "This installer supports Apple Silicon (arm64) only."
  fi
}

ensure_xcode_clt() {
  if xcode-select -p >/dev/null 2>&1; then
    return
  fi

  log "Requesting Xcode Command Line Tools"
  xcode-select --install >/dev/null 2>&1 || true
  fail "Finish the Xcode Command Line Tools installation prompted by macOS, then rerun this script."
}

setup_homebrew_shellenv() {
  if [[ -x /opt/homebrew/bin/brew ]]; then
    eval "$(/opt/homebrew/bin/brew shellenv)"
    return
  fi
  if command -v brew >/dev/null 2>&1; then
    eval "$(brew shellenv)"
  fi
}

ensure_homebrew() {
  setup_homebrew_shellenv
  if command -v brew >/dev/null 2>&1; then
    return
  fi

  log "Installing Homebrew"
  NONINTERACTIVE=1 /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
  setup_homebrew_shellenv

  if ! command -v brew >/dev/null 2>&1; then
    fail "Homebrew installation completed, but brew is still not on PATH."
  fi
}

ensure_brew_package() {
  local formula="$1"
  if brew list --formula "$formula" >/dev/null 2>&1; then
    note "Homebrew package already installed: $formula"
    return
  fi
  log "Installing $formula"
  brew install "$formula"
}

ensure_python_bin() {
  if command -v python3.13 >/dev/null 2>&1; then
    PYTHON_BIN="$(command -v python3.13)"
    return
  fi

  local brew_prefix
  brew_prefix="$(brew --prefix python@3.13 2>/dev/null || true)"
  if [[ -n "$brew_prefix" && -x "$brew_prefix/bin/python3.13" ]]; then
    PYTHON_BIN="$brew_prefix/bin/python3.13"
    return
  fi

  fail "python3.13 is unavailable after installing python@3.13."
}

create_virtualenv() {
  log "Creating virtual environment"
  "$PYTHON_BIN" -m venv .venv
  # shellcheck source=/dev/null
  source .venv/bin/activate
}

install_python_dependencies() {
  log "Installing Python dependencies"
  python -m pip install --upgrade pip setuptools wheel
  python -m pip install -e ".[dev,live]"
  python -m pip install --no-deps mlx-audio==0.3.1
}

install_browser_runtime() {
  log "Installing Playwright Chromium"
  python -m playwright install chromium
}

verify_runtime() {
  log "Verifying required modules and binaries"
  python - <<'PY'
import importlib.util
import shutil

checks = {
    "fastapi": "fastapi",
    "playwright": "playwright",
    "yt_dlp": "yt_dlp",
    "yt_dlp_ejs": "yt_dlp_ejs",
    "youtube_transcript_api": "youtube_transcript_api",
    "multipart": "multipart",
    "librosa": "librosa",
    "soundfile": "soundfile",
    "mlx_lm": "mlx_lm",
    "mlx_vlm": "mlx_vlm",
    "mlx_audio": "mlx_audio",
}

for label, module_name in checks.items():
    if importlib.util.find_spec(module_name) is None:
        raise SystemExit(f"Missing required Python module: {label}")

for binary in ("ffmpeg", "ffprobe", "node", "yt-dlp"):
    if shutil.which(binary) is None:
        raise SystemExit(f"Missing required binary: {binary}")
PY
}

maybe_preload_models() {
  if [[ "${AUTOCAST_PRELOAD_MODELS:-0}" != "1" ]]; then
    note "Skipping model preload. Re-run with AUTOCAST_PRELOAD_MODELS=1 to download models now."
    return
  fi

  log "Preloading models"
  python -m app.main preload-models
}

healthcheck_allows_missing_personas() {
  HEALTH_OUTPUT="$1" python - <<'PY'
import json
import os
import sys

raw = os.environ["HEALTH_OUTPUT"]
start = raw.find("{")
end = raw.rfind("}")
if start == -1 or end == -1 or end <= start:
    raise SystemExit(1)

report = json.loads(raw[start : end + 1])
failed_checks = {check["name"] for check in report.get("checks", []) if not check.get("ready")}
allowed_failed_checks = {"persona_library", "quality_preview", "fallback_preview"}

required_ok = [
    "database_ready",
    "ffmpeg_ready",
    "node_ready",
    "ytdlp_ready",
    "ytdlp_ejs_ready",
    "wikipedia_ready",
    "youtube_ready",
    "quality_text_ready",
    "fast_text_ready",
    "quality_tts_ready",
    "fallback_tts_ready",
]

if not failed_checks:
    raise SystemExit(1)

if not failed_checks.issubset(allowed_failed_checks):
    raise SystemExit(1)

if not all(bool(report.get(field)) for field in required_ok):
    raise SystemExit(1)

raise SystemExit(0)
PY
}

run_healthcheck() {
  log "Running AutoCast healthcheck"

  local health_output
  local health_status

  set +e
  health_output="$(python -m app.main healthcheck 2>&1)"
  health_status=$?
  set -e

  printf "%s\n" "$health_output"

  if [[ $health_status -eq 0 ]]; then
    return
  fi

  if healthcheck_allows_missing_personas "$health_output"; then
    note "Core runtime prerequisites are installed."
    note "AutoCast remains degraded until you create and certify at least two voice personas."
    return
  fi

  fail "AutoCast healthcheck failed. Review the report above and rerun after resolving the missing dependency."
}

print_next_steps() {
  log "Install complete"
  note "Activate the environment with: source .venv/bin/activate"
  note "Start the app with: ./scripts/run_dev.sh"
  note "Open http://localhost:47173"
}

main() {
  local PYTHON_BIN

  ensure_platform
  ensure_xcode_clt
  ensure_homebrew
  ensure_brew_package python@3.13
  ensure_brew_package ffmpeg
  ensure_brew_package node
  ensure_python_bin
  create_virtualenv
  install_python_dependencies
  install_browser_runtime
  verify_runtime
  maybe_preload_models
  run_healthcheck
  print_next_steps
}

main "$@"
