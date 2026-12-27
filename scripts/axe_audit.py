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
CONTRAST_ON_GRADIENT_JS = """() => {
  function parseRgba(s) {
    if (!s || s === 'transparent') return null;
    const m = s.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    return m ? [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]] : null;
  }
  function blend(fg, bg) {
    const a = fg[3];
    return [Math.round(fg[0]*a + bg[0]*(1-a)), Math.round(fg[1]*a + bg[1]*(1-a)), Math.round(fg[2]*a + bg[2]*(1-a))];
  }
  function lum([r, g, b]) {
    const c = [r, g, b].map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function ratio(fg, bg) {
    const l1 = lum(fg), l2 = lum(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function effectiveBgs(el) {
    const layers = [];
    let gradStops = null;
    let cur = el;
    while (cur) {
      const cs = getComputedStyle(cur);
      const bi = cs.backgroundImage;
      if (!gradStops && bi && bi.includes('gradient')) {
        const ms = [...bi.matchAll(/rgba?\\([^)]+\\)/g)].map(m => parseRgba(m[0])).filter(Boolean);
        if (ms.length) gradStops = ms.map(c => c.slice(0, 3));
      }
      const c = parseRgba(cs.backgroundColor);
      if (c && c[3] > 0) layers.push(c);
      cur = cur.parentElement;
    }
    if (!gradStops) return null;
    // Check worst-case contrast across the gradient stops + solid bg layer
    return gradStops.map(stop => {
      let rgb = stop;
      for (let i = layers.length - 1; i >= 0; i--) rgb = blend(layers[i], rgb);
      return rgb;
    });
  }
  const bad = [];
  for (const el of document.querySelectorAll('h1, h2, h3, p, span, a, button, label, li, summary')) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    const txt = Array.from(el.childNodes).filter(n => n.nodeType === 3 && n.textContent.trim()).map(n => n.textContent.trim()).join(' ');
    if (!txt) continue;
    const bgs = effectiveBgs(el);
    if (!bgs) continue;
    const fgRgba = parseRgba(st.color);
    if (!fgRgba) continue;
    const fs = parseFloat(st.fontSize) || 16;
    const fw = parseInt(st.fontWeight, 10) || 400;
    const need = (fs >= 24 || (fs >= 18.66 && fw >= 700)) ? 3.0 : 4.5;
    let minRatio = 99;
    for (const bg of bgs) {
      const fg = fgRgba[3] < 1 ? blend(fgRgba, bg) : fgRgba.slice(0, 3);
      minRatio = Math.min(minRatio, ratio(fg, bg));
    }
    if (minRatio < need) {
      bad.push({ target: el.id ? '#' + el.id : el.tagName.toLowerCase(), ratio: Math.round(minRatio * 100) / 100, need });
    }
  }
  return bad;
}"""

def run_audit(page, axe_js: str) -> dict:
    page.add_script_tag(content=axe_js)
    res = page.evaluate(RUN)
    grad_bad = page.evaluate(CONTRAST_ON_GRADIENT_JS)
    if grad_bad:
        res["violations"].append({"id": "color-contrast-gradient", "impact": "serious", "nodes": len(grad_bad), "details": grad_bad})
    return res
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
                results[f"{w}x{h} {path}"] = run_audit(page, axe)
                page.close()
            for state_path in ("/call/axe-room?role=callee", "/call/axe-room"):
                page = ctx.new_page()
                page.goto(args.base + state_path, wait_until="load")
                page.wait_for_timeout(600)
                page.evaluate(CALL_STATES_SETUP)
                if "role=callee" not in state_path:
                    page.evaluate("() => { const r = document.getElementById('gateToggleRow'); if (r) r.classList.remove('hidden'); }")
                call_states[f"{w}x{h} {state_path}"] = run_audit(page, axe)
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
