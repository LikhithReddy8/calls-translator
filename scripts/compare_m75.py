"""M75: Compare FRAGMENT_HOLD_ON_RESUME=0 (OFF) vs 1 (ON) JSON outputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--off", default="app/evals/m75_off.json")
    ap.add_argument("--on", default="app/evals/m75_on.json")
    args = ap.parse_args()

    off_d = json.loads(Path(args.off).read_text(encoding="utf-8"))
    on_d = json.loads(Path(args.on).read_text(encoding="utf-8"))
    on_by = {r["leg"]: r for r in on_d["rows"]}

    print("| Clip | Dir | OFF turns | ON turns | Merged? | OFF `clip_EOS→Audio` | ON `clip_EOS→Audio` | Delta |")
    print("|---|---|---:|---:|---|---:|---:|---:|")
    for r0 in off_d["rows"]:
        leg = r0["leg"]
        r1 = on_by[leg]
        t0, t1 = r0.get("turns", 1), r1.get("turns", 1)
        merged = "yes" if (len(r1.get("tgt_text", "")) > len(r0.get("tgt_text", "")) + 10 or t1 < t0) else "no"
        ms0, ms1 = r0["clip_eos_ms"], r1["clip_eos_ms"]
        delta = round(ms1 - ms0, 1)
        print(f"| `{leg}` | `{r0['dir']}` | {t0} | {t1} | {merged} | {ms0} ms | {ms1} ms | {delta:+.1f} ms |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
