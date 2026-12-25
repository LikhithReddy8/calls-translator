#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
. spikes/.env
set +a
python3 -u app/scripts/smoke_live_m71.py
