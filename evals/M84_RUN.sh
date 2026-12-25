#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
trap 'rm -rf .venv_m84' EXIT
python3 -m venv .venv_m84
.venv_m84/bin/pip install -q -r requirements.txt -r requirements-dev.txt
env -u SARVAM_API_KEY -u ACCESS_KEY -u PREMIUM_TTS_MODEL .venv_m84/bin/python -m pytest -q
