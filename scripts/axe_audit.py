"""WCAG 2 A/AA audit of every page with axe-core (zero Sarvam API calls).

Usage: python3 scripts/axe_audit.py --axe /path/to/axe.min.js [--base http://127.0.0.1:8000] [--out evals/axe_audit.json]
Get axe.min.js from https://cdn.jsdelivr.net/npm/axe-core@4.10.2/axe.min.js (not vendored).
Only opens pages; never presses anything that starts a call.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = ["/", "/call/axe-room", "/call/axe-room?role=callee&lang=kn-IN", "/try", "/autotalk", "/memories", "/memories?lang=kn-IN", "/privacy", "/privacy?lang=kn-IN"]
VIEWPORTS = [(390, 844), (1280, 800)]
RUN = "async()=>{const r=await axe.run(document,{runOnly:['wcag2a','wcag2aa']});" \
      "return {version: axe.version, violations: r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.length})), passes: r.passes.length}}"
CALL_STATES_SETUP = """() => {
  // Same as setIncomingVisible(false) in web/app.js: the answered-call screen.
  const inc = document.getElementById('incomingCallScreen');
  if (inc) inc.classList.add('hidden');
  for (const id of ['callHero', 'callControls', 'latencyChip']) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('hidden');
  }
  const ai = document.getElementById('aiVoiceBadge');
  if (ai && ai.parentElement) ai.parentElement.classList.remove('hidden');
  const btn = document.getElementById('resumeAudioBtn');
  if (btn) btn.classList.remove('hidden');
  const st = document.getElementById('stateText');
  if (st) st.textContent = "Wait — they're talking";
  const box = document.getElementById('captions');
  if (box) {
    box.classList.remove('hidden');
    const b = document.createElement('div');
    b.className = 'bubble peer bubble-latest';
    const p = document.createElement('p');
    p.textContent = 'Sample translated line';
    b.appendChild(p);
    box.appendChild(b);
  }
}"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--axe", required=True)
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default="evals/axe_audit.json")
    args = ap.parse_args()
    axe = Path(args.axe).read_text()
    results = {}
    call_states = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for w, h in VIEWPORTS:
            ctx = browser.new_context(viewport={"width": w, "height": h})
            for path in PAGES:
                page = ctx.new_page()
                page.goto(args.base + path, wait_until="load")
                page.wait_for_timeout(600)
                page.add_script_tag(content=axe)
                results[f"{w}x{h} {path}"] = page.evaluate(RUN)
                page.close()
            state_path = "/call/axe-room?role=callee"
            page = ctx.new_page()
            page.goto(args.base + state_path, wait_until="load")
            page.wait_for_timeout(600)
            page.evaluate(CALL_STATES_SETUP)
            page.add_script_tag(content=axe)
            call_states[f"{w}x{h} {state_path}"] = page.evaluate(RUN)
            page.close()
            ctx.close()
        browser.close()
    total = sum(len(r["violations"]) for r in results.values()) + sum(len(r["violations"]) for r in call_states.values())
    Path(args.out).write_text(json.dumps({"total_violations": total, "pages": results, "call_states": call_states}, indent=1))
    for k, r in {**results, **{f"[call_states] {k}": v for k, v in call_states.items()}}.items():
        print(f"{k:24s} violations={len(r['violations'])} passes={r['passes']}")
    print(f"TOTAL violations: {total} (axe {next(iter(results.values()))['version']}) -> {args.out}")


if __name__ == "__main__":
    main()
