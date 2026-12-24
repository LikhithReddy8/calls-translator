# Deploying Calls Translator

Latency is dominated by the round trip to Sarvam's APIs (India), so **host in India**. A server in
Mumbai adds only a few ms per hop. A US/EU host adds roughly 150–250 ms to *every* turn and wipes out
most of the latency work.

## Option A: zero-cost demo from a laptop (cloudflared quick tunnel)
For phone testing and live judge demos with no hosting account at all:
```bash
cp .env.example .env          # add SARVAM_API_KEY
./scripts/tunnel.sh           # starts the server + prints an https://*.trycloudflare.com link
```
Open the link on two phones (HTTPS is required for microphone access). The URL changes every run
and stops when the laptop sleeps, so it's good for testing, not for a link that has to stay up.

## Option B: container on an India-region host
```bash
docker build -t calls-translator .
docker run -d --name calls-translator -p 8000:8000 \
  --env-file .env -v calls-translator-data:/data \
  --restart unless-stopped calls-translator
curl -fsS http://localhost:8000/api/status
```
Any Docker host in an India region works: an AWS `ap-south-1` (Mumbai) EC2/Lightsail instance, GCP
`asia-south1`, Azure Central India, or a Fly.io `bom` machine. Put it behind HTTPS (Caddy/nginx with
Let's Encrypt, or a named Cloudflare Tunnel), because mobile browsers block the mic over plain HTTP.
WebSockets must be allowed through the proxy (`/ws/*`, `/twilio/ws/*`).

### Data
`/data` holds the TTS/demo caches and `usage.jsonl` (the credit meter). Mount it as a volume so the
meter and the cached audio survive restarts.

## Judge / public-demo protection (set in `.env`)
| Var | Default | Meaning |
|---|---|---|
| `MAX_CALL_SECONDS` | 180 | hard cap per call |
| `MAX_DAILY_CALLS` | 20 | global calls per day |
| `MAX_CALLS_PER_IP_DAY` | 10 | per-IP calls per day |
| `DEMO_DISABLED` | 0 | kill switch; `1` disables new calls/messages instantly |

Check spend anytime: `python -m calls_translator.usage` (or `docker exec calls-translator python -m calls_translator.usage`).

## Keypad-phone leg (Twilio, optional)
Set `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and `TWILIO_FROM_NUMBER`, and point the number's voice webhook at
`https://<host>/twilio/twiml`. The media stream then connects to `wss://<host>/twilio/ws/{room}`.
