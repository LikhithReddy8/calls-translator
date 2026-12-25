#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
. spikes/.env
set +a
python3 -u app/scripts/smoke_live_m71.py --only mr --base http://127.0.0.1:8000 --out app/evals/m75_off.json
python3 -u app/scripts/smoke_live_m71.py --only mr --base http://127.0.0.1:8001 --out app/evals/m75_on.json
python3 -u app/scripts/compare_m75.py --off app/evals/m75_off.json --on app/evals/m75_on.json
