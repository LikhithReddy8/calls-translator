#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 app/scripts/perf_slow3g_m58.py --out app/evals/m58_perf.json
