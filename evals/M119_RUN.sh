#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/mt_harness.py --no-placeholders --credit-cap 1.2 --prompt-commit da50f88 --tag m119_base
python3 scripts/mt_harness.py --no-placeholders --credit-cap 1.2 --tag m119_rule --baseline evals/mt_harness_m119_base.json
