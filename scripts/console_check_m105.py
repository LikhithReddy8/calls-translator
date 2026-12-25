"""M105 (zero API): Check every app page for console errors/warnings, failed requests, and load ms.

Usage (against an already running server, default http://127.0.0.1:8000):
    python3 app/scripts/console_check_m105.py
    python3 app/scripts/console_check_m105.py --base http://127.0.0.1:8000 --out app/evals/m105_console.json

Does NOT click anything that starts a live call or hits Sarvam APIs.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from playwright.sync_api import sync_playwright

APP_DIR = Path(__file__).resolve().parent.parent
PAGES = ("/", "/call/test-room", "/try", "/autotalk", "/memories", "/privacy")
VIEWPORTS = (
    ("mobile_390x844", {"width": 390, "height": 844}),
    ("desktop_1280x800", {"width": 1280, "height": 800}),
)


def check_pages(base_url: str) -> dict:
    base = base_url.rstrip("/")
    results: list[dict] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for vp_name, vp in VIEWPORTS:
                context = browser.new_context(viewport=vp)
                try:
                    for path in PAGES:
                        page = context.new_page()
                        console_errors: list[str] = []
                        console_warnings: list[str] = []
                        page_errors: list[str] = []
                        failed_requests: list[dict] = []

                        def _on_console(msg, errs=console_errors, warns=console_warnings):
                            if msg.type == "error":
                                errs.append(msg.text)
                            elif msg.type == "warning":
                                warns.append(msg.text)

                        def _on_pageerror(err, perrs=page_errors):
                            perrs.append(str(err))

                        def _on_response(resp, fails=failed_requests):
                            if resp.status >= 400:
                                fails.append({"status": resp.status, "url": resp.url})

                        def _on_reqfailed(req, fails=failed_requests):
                            fails.append({
                                "status": "failed",
                                "url": req.url,
                                "reason": req.failure or "unknown",
                            })

                        page.on("console", _on_console)
                        page.on("pageerror", _on_pageerror)
                        page.on("response", _on_response)
                        page.on("requestfailed", _on_reqfailed)

                        url = f"{base}{path}"
                        t0 = time.perf_counter()
                        resp = page.goto(url, wait_until="load", timeout=15000)
                        page.wait_for_timeout(400)
                        load_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                        doc_status = resp.status if resp is not None else None
                        page.close()

                        results.append({
                            "viewport": vp_name,
                            "path": path,
                            "doc_status": doc_status,
                            "load_ms": load_ms,
                            "console_errors": console_errors,
                            "console_warnings": console_warnings,
                            "page_errors": page_errors,
                            "failed_requests": failed_requests,
                        })
                finally:
                    context.close()
        finally:
            browser.close()

    total_console_errors = sum(len(r["console_errors"]) for r in results)
    total_console_warnings = sum(len(r["console_warnings"]) for r in results)
    total_page_errors = sum(len(r["page_errors"]) for r in results)
    total_failed_requests = sum(len(r["failed_requests"]) for r in results)

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "base_url": base,
        "checks": len(results),
        "totals": {
            "console_errors": total_console_errors,
            "console_warnings": total_console_warnings,
            "page_errors": total_page_errors,
            "failed_requests": total_failed_requests,
        },
        "results": results,
    }


def print_summary(report: dict) -> None:
    print(f"=== M105 Console & Request Check ({report['base_url']}) ===")
    print(f"{'Viewport':17s} {'Path':16s} {'HTTP':4s} {'Load':>8s} {'Err':>3s} {'Warn':>4s} {'PErr':>4s} {'Fail':>4s}")
    for r in report["results"]:
        print(
            f"{r['viewport']:17s} {r['path']:16s} {str(r['doc_status']):4s} "
            f"{r['load_ms']:7.1f}ms {len(r['console_errors']):3d} {len(r['console_warnings']):4d} "
            f"{len(r['page_errors']):4d} {len(r['failed_requests']):4d}"
        )
    t = report["totals"]
    print(
        f"TOTALS ({report['checks']} checks): console_errors={t['console_errors']}, "
        f"console_warnings={t['console_warnings']}, page_errors={t['page_errors']}, "
        f"failed_requests={t['failed_requests']}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="M105 Playwright console/request check (zero API).")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="Running app base URL.")
    ap.add_argument("--out", default=str(APP_DIR / "evals" / "m105_console.json"), help="Output JSON path.")
    args = ap.parse_args()

    report = check_pages(args.base)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print_summary(report)
    print(f"Saved: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
