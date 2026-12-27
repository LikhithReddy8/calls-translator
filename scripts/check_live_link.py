"""Zero-API fresh-browser readiness check for a live Calls Translator link.

Usage: ACCESS_KEY=... python3 scripts/check_live_link.py --base https://example.trycloudflare.com
Never prints ACCESS_KEY and never starts a live call or /try session (0 Sarvam credits).
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from typing import List, Tuple
from urllib.parse import quote

from playwright.async_api import async_playwright


def redact(text: str, key: str) -> str:
    if not key:
        return text
    out = text.replace(key, "<key>")
    enc = quote(key, safe="")
    if enc and enc != key:
        out = out.replace(enc, "<key>")
    return out


async def run_checks(base: str, access_key: str, *, remote_ip: str = "") -> Tuple[List[Tuple[str, bool, str]], int]:
    base = base.rstrip("/")
    checks: List[Tuple[str, bool, str]] = []
    ctx_headers = {"CF-Connecting-IP": remote_ip} if remote_ip else {}

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append((name, ok, redact(detail, access_key)))

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            # 1. Fresh context without key -> expect 403 friendly page (when ACCESS_KEY is set)
            ctx1 = await browser.new_context(viewport={"width": 390, "height": 844}, extra_http_headers=ctx_headers)
            page1 = await ctx1.new_page()
            if access_key:
                r403 = await page1.goto(f"{base}/", wait_until="domcontentloaded")
                body403 = await page1.locator("body").inner_text()
                ok_403 = (r403 is not None and r403.status == 403 and "private" in body403.lower())
                add("1. No key -> 403 friendly page", ok_403, f"status={r403.status if r403 else None}")

                # 2. Open /?key=<key> -> redirect strips key= and sets HttpOnly ct_access
                r_unlock = await page1.goto(f"{base}/?key={quote(access_key, safe='')}", wait_until="networkidle")
                cookies = await ctx1.cookies()
                ct = next((c for c in cookies if c["name"] == "ct_access"), None)
                ok_unlock = (
                    r_unlock is not None
                    and r_unlock.status == 200
                    and "key=" not in page1.url
                    and ct is not None
                    and bool(ct.get("httpOnly"))
                )
                add(
                    "2. ?key= unlocks & strips URL",
                    ok_unlock,
                    f"status={r_unlock.status if r_unlock else None}, url={page1.url}, httpOnly={ct.get('httpOnly') if ct else None}",
                )
            else:
                add("1. No key -> 403 (ACCESS_KEY unset)", True, "skipped (no ACCESS_KEY)")
                add("2. ?key= unlock (ACCESS_KEY unset)", True, "skipped (no ACCESS_KEY)")

            # 3. Core pages load with 0 page errors
            for path in ("/", "/try", "/memories", "/privacy"):
                errs: list[str] = []
                p_chk = await ctx1.new_page()
                p_chk.on("pageerror", lambda e, _e=errs: _e.append(str(e)))
                resp = await p_chk.goto(f"{base}{path}", wait_until="networkidle")
                ok_pg = resp is not None and resp.status == 200 and not errs
                add(f"3. GET {path}", ok_pg, f"status={resp.status if resp else None}, errors={len(errs)}")
                await p_chk.close()

            # 4. /api/status 200
            st_resp = await page1.request.get(f"{base}/api/status")
            add("4. GET /api/status", st_resp.status == 200, f"status={st_resp.status}")

            # 5. Create room via UI and open callee share link in a SECOND fresh context
            await page1.goto(f"{base}/", wait_until="networkidle")
            await page1.click('button[type="submit"]')
            await page1.wait_for_selector("#shareUrlText", state="visible", timeout=10000)
            callee_url = (await page1.locator("#shareUrlText").inner_text()).strip()
            has_key_if_needed = (not access_key) or ("key=" in callee_url)

            ctx2 = await browser.new_context(viewport={"width": 390, "height": 844}, extra_http_headers=ctx_headers)
            page2 = await ctx2.new_page()
            r_callee = await page2.goto(callee_url, wait_until="networkidle")
            ans_visible = await page2.locator("#answerBtn").is_visible()
            ok_callee = (
                has_key_if_needed
                and r_callee is not None
                and r_callee.status == 200
                and ans_visible
            )
            add(
                "5. Callee link in fresh browser",
                ok_callee,
                f"status={r_callee.status if r_callee else None}, answer_visible={ans_visible}, url={callee_url}",
            )
            await ctx2.close()
            await ctx1.close()
        finally:
            await browser.close()

    failed = sum(1 for _, ok, _ in checks if not ok)
    return checks, (1 if failed else 0)


def format_table(checks: List[Tuple[str, bool, str]], access_key: str) -> str:
    lines = ["Check | Result | Detail", "--- | --- | ---"]
    for name, ok, detail in checks:
        lines.append(f"{redact(name, access_key)} | {'PASS' if ok else 'FAIL'} | {redact(detail, access_key)}")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="Base URL of live Calls Translator server")
    ap.add_argument("--simulate-remote-ip", default="", help="Optional CF-Connecting-IP for local tests")
    args = ap.parse_args()
    access_key = os.environ.get("ACCESS_KEY", "").strip()
    checks, rc = asyncio.run(run_checks(args.base, access_key, remote_ip=args.simulate_remote_ip.strip()))
    print(format_table(checks, access_key))
    return rc


if __name__ == "__main__":
    sys.exit(main())
