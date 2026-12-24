#!/usr/bin/env bash
# Zero-credit helper: expose Calls Translator over HTTPS via cloudflared quick tunnel
# so two phones can open the PWA with mobile microphone permissions.
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${PORT:-8000}"
LOG_FILE="${TMPDIR:-/tmp}/calls_translator_tunnel.log"
SERVER_PID=""

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "ERROR: cloudflared not found. Install with: brew install cloudflared"
  exit 1
fi

cleanup() {
  if [[ -n "$SERVER_PID" ]] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

# Start local server if nothing is listening on PORT
if ! lsof -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Starting Calls Translator on http://127.0.0.1:${PORT} ..."
  (
    cd "$APP_DIR"
    if [[ -f .env ]]; then
      set -a; . .env; set +a
    fi
    exec python3 -m calls_translator.server
  ) &
  SERVER_PID=$!
  sleep 1.2
else
  echo "Using existing server listening on port ${PORT}."
fi

echo "Opening cloudflared HTTPS quick tunnel..."
rm -f "$LOG_FILE"
cloudflared tunnel --no-autoupdate --url "http://127.0.0.1:${PORT}" >"$LOG_FILE" 2>&1 &
CF_PID=$!
trap 'kill "$CF_PID" 2>/dev/null || true; cleanup' EXIT INT TERM

URL=""
for _ in $(seq 1 40); do
  if [[ -f "$LOG_FILE" ]]; then
    URL="$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG_FILE" | head -n 1 || true)"
    if [[ -n "$URL" ]]; then
      break
    fi
  fi
  sleep 0.5
done

if [[ -z "$URL" ]]; then
  echo "ERROR: Could not find trycloudflare.com URL. Check log: $LOG_FILE"
  tail -n 20 "$LOG_FILE" || true
  exit 1
fi

echo ""
echo "=========================================================="
echo "  Calls Translator — Live 2-Phone HTTPS Tunnel Ready"
echo "=========================================================="
echo "  Open on Phone 1 (Caller) or Phone 2 (Callee):"
echo "    $URL"
echo ""
echo "  1. Open $URL on Phone 1, pick lang_a + lang_b, tap Create."
echo "  2. Tap 'Copy Callee Link' and send/scan it on Phone 2."
echo "  3. Tap 'Join & Speak' on both phones."
echo "=========================================================="
echo ""

if command -v qrencode >/dev/null 2>&1; then
  qrencode -t ANSIUTF8 "$URL"
elif python3 -c "import qrcode" >/dev/null 2>&1; then
  python3 - "$URL" <<'PY'
import sys, qrcode
qr = qrcode.QRCode(border=1)
qr.add_data(sys.argv[1])
qr.make(fit=True)
qr.print_ascii(invert=True)
PY
else
  echo "(Tip: install 'qrencode' or 'pip install qrcode' to print a terminal QR code.)"
fi

echo ""
echo "Press Ctrl+C to stop the tunnel."
wait "$CF_PID"
