#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/console_check_m105.py --base http://127.0.0.1:8000 --out evals/m105_console.json
