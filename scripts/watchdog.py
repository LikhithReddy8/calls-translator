"""Simple health & budget watchdog for Calls Translator (M39).

Polls `/api/status` every N seconds (default 60) and prints ONE concise ALERT line when:
  - remaining credits < --min-remaining (default 100)
  - today credits > --max-daily (default 120)
  - credit freeze (`usage.freeze_active`) or kill switch (`limits.disabled`) turns on
  - rolling error/fallback rate in the last 50 turns > --max-error-rate (default 0.10)
  - server is unreachable or returns invalid JSON

Optional `--email` sends alerts via SMTP using env vars (SMTP_HOST, SMTP_USER, SMTP_PASSWORD,
SMTP_TO, optional SMTP_PORT default 587, SMTP_FROM default SMTP_USER). Never hardcodes creds;
if required SMTP vars are unset, falls back to printing only.

Usage:
    python3 app/scripts/watchdog.py --url http://127.0.0.1:8000/api/status --once
    python3 app/scripts/watchdog.py --url https://your-host/api/status --interval 60 --email
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import json
import os
import smtplib
import sys
import time
from typing import List, Optional, Tuple
import urllib.error
import urllib.request

IST = timezone(timedelta(hours=5, minutes=30))


def _ts_now() -> str:
    return datetime.now(IST).isoformat(timespec="seconds")


def evaluate_status(
    payload: Optional[dict],
    *,
    error: str = "",
    min_remaining: float = 100.0,
    max_daily: float = 120.0,
    max_error_rate: float = 0.10,
) -> List[str]:
    """Return a list of alert reasons for one `/api/status` response (empty = healthy)."""
    if error:
        return [f"server unreachable: {error}"]
    if not isinstance(payload, dict):
        return ["server unreachable: invalid status payload"]

    alerts: List[str] = []
    usage = payload.get("usage") or {}
    limits = payload.get("limits") or {}
    health = payload.get("turn_health") or {}

    remaining = usage.get("remaining_credits")
    if isinstance(remaining, (int, float)) and remaining < min_remaining:
        alerts.append(f"remaining credits {remaining:.2f} < {min_remaining:.2f}")

    today = usage.get("today_credits")
    if isinstance(today, (int, float)) and today > max_daily:
        alerts.append(f"today credits {today:.2f} > {max_daily:.2f}")

    if usage.get("freeze_active"):
        alerts.append("credit freeze is active")
    if limits.get("disabled"):
        alerts.append("kill-switch (limits.disabled) is on")

    turns = int(health.get("turns") or 0)
    err_rate = health.get("error_rate")
    if turns > 0 and isinstance(err_rate, (int, float)) and err_rate > max_error_rate:
        bad = int(health.get("errors") or 0) + int(health.get("fallbacks") or 0)
        alerts.append(f"turn error rate {err_rate * 100:.1f}% ({bad}/{turns}) > {max_error_rate * 100:.0f}%")

    return alerts


def fetch_status(url: str, timeout_s: float = 10.0) -> Tuple[Optional[dict], str]:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw), ""
    except urllib.error.HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except Exception as exc:
        return None, f"{exc.__class__.__name__}: {exc}"


def send_alert_email(subject: str, body: str) -> bool:
    """Send alert email using SMTP_* env vars; returns False if unconfigured."""
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "").strip()
    to_addr = os.environ.get("SMTP_TO", "").strip()
    if not (host and user and password and to_addr):
        return False
    port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    from_addr = os.environ.get("SMTP_FROM", user).strip() or user

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(body)

    with smtplib.SMTP(host, port, timeout=15) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(msg)
    return True


def check_once(
    url: str,
    *,
    min_remaining: float,
    max_daily: float,
    max_error_rate: float,
    use_email: bool,
) -> bool:
    payload, err = fetch_status(url)
    alerts = evaluate_status(
        payload,
        error=err,
        min_remaining=min_remaining,
        max_daily=max_daily,
        max_error_rate=max_error_rate,
    )
    ts = _ts_now()
    if alerts:
        line = f"ALERT [{ts}] " + "; ".join(alerts)
        print(line, flush=True)
        if use_email:
            try:
                sent = send_alert_email("Calls Translator ALERT", line + f"\nURL: {url}\n")
                if not sent:
                    print(f"NOTE [{ts}] --email skipped (SMTP_HOST/USER/PASSWORD/TO not all set)", flush=True)
            except Exception as exc:
                print(f"NOTE [{ts}] email send failed: {exc.__class__.__name__}: {exc}", flush=True)
        return False

    usage = (payload or {}).get("usage") or {}
    health = (payload or {}).get("turn_health") or {}
    print(
        f"OK [{ts}] remaining={usage.get('remaining_credits', '?')} "
        f"today={usage.get('today_credits', '?')} "
        f"turns={health.get('turns', 0)} err_rate={health.get('error_rate', 0.0)}",
        flush=True,
    )
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Poll Calls Translator /api/status and alert on thresholds.")
    ap.add_argument("--url", default="http://127.0.0.1:8000/api/status")
    ap.add_argument("--interval", type=int, default=60, help="Seconds between polls")
    ap.add_argument("--min-remaining", type=float, default=100.0)
    ap.add_argument("--max-daily", type=float, default=120.0)
    ap.add_argument("--max-error-rate", type=float, default=0.10)
    ap.add_argument("--email", action="store_true", help="Send alert via SMTP_* env vars when configured")
    ap.add_argument("--once", action="store_true", help="Run a single check and exit")
    args = ap.parse_args()

    if args.once:
        ok = check_once(
            args.url,
            min_remaining=args.min_remaining,
            max_daily=args.max_daily,
            max_error_rate=args.max_error_rate,
            use_email=args.email,
        )
        return 0 if ok else 1

    while True:
        check_once(
            args.url,
            min_remaining=args.min_remaining,
            max_daily=args.max_daily,
            max_error_rate=args.max_error_rate,
            use_email=args.email,
        )
        time.sleep(max(1, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
