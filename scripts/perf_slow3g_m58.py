"""M58: Measure / and /call at 390x844 under CDP Slow 3G (400 kbps, 400 ms RTT)."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

BASE = "http://127.0.0.1:8000"


async def measure_url(browser, base: str, path: str, ready_selector: str) -> dict:
    ctx = await browser.new_context(viewport={"width": 390, "height": 844})
    page = await ctx.new_page()
    cdp = await ctx.new_cdp_session(page)
    await cdp.send("Network.enable")
    await cdp.send("Network.emulateNetworkConditions", {
        "offline": False,
        "latency": 400,
        "downloadThroughput": 400 * 1024 // 8,
        "uploadThroughput": 400 * 1024 // 8,
    })

    reqs: list[str] = []
    headers_sample: dict[str, dict] = {}

    async def on_resp(resp) -> None:
        url = resp.url
        h = resp.headers
        ct = h.get("content-type", "")
        if any(k in ct for k in ("html", "javascript", "css")) or "/static/" in url:
            key = url.replace(base, "") or "/"
            headers_sample[key] = {
                "status": resp.status,
                "content_type": ct.split(";")[0],
                "content_encoding": h.get("content-encoding", ""),
                "cache_control": h.get("cache-control", ""),
                "etag": h.get("etag", ""),
            }

    page.on("response", lambda r: asyncio.create_task(on_resp(r)))

    encoded_bytes = 0

    def on_loading_finished(ev) -> None:
        nonlocal encoded_bytes
        encoded_bytes += ev.get("encodedDataLength", 0)
        reqs.append(ev.get("requestId", ""))

    cdp.on("Network.loadingFinished", on_loading_finished)

    t0 = time.perf_counter()
    await page.goto(base + path, wait_until="load")
    await page.locator(ready_selector).first.wait_for(state="visible", timeout=30000)
    interactive_ms = round((time.perf_counter() - t0) * 1000, 1)

    paints = await page.evaluate("""() => {
        const out = {};
        for (const e of performance.getEntriesByType('paint')) {
            out[e.name] = Math.round(e.startTime);
        }
        return out;
    }""")
    await page.wait_for_timeout(200)
    await ctx.close()
    return {
        "path": path,
        "requests": len(reqs),
        "total_bytes": encoded_bytes,
        "first_paint_ms": paints.get("first-paint"),
        "fcp_ms": paints.get("first-contentful-paint"),
        "interactive_ms": interactive_ms,
        "headers": headers_sample,
    }


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=BASE)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    req = urllib.request.Request(
        args.base + "/api/rooms",
        data=json.dumps({"lang_a": "en-IN", "lang_b": "kn-IN"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        room = json.loads(r.read().decode())
    room_id = room["room_id"]

    async with async_playwright() as p:
        b = await p.chromium.launch()
        home_m = await measure_url(b, args.base, "/", "button:has-text('Start call')")
        call_m = await measure_url(b, args.base, f"/call/{room_id}?role=caller", "#joinBtn")
        await b.close()

    out = json.dumps({"home": home_m, "call": call_m}, indent=2)
    if args.out:
        Path(args.out).write_text(out + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
