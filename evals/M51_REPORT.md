# M51 — In-Law Relation Prompt Experiment (Reverted)

- **Goal:** Fix the remaining `3/30` in-law relation misses (`IL01`, `IL03` `ta→hi` `அத்தை→चाची`; `IL22` `ta→pa` `அத்தை→चाची जी`) using one general prompt rule without word lists or relation tables.
- **Candidate tested:** Added internal English relation disambiguation to Rule 2 in `calls_translator/sarvam_client.py` ("silently identify the exact family relation in English first (e.g. mother-in-law vs father's sister vs uncle's wife) and keep that exact relation...").
- **Command:** `mt_harness.py --tag m51_test --limit 30 --repeats 2 --no-placeholders --judge-cache evals/mt_harness_rule2b_r2_oracle.json --baseline evals/mt_harness_rule2b_r2_oracle.json --credit-cap 3.0` (`0.5342` cr, `42/60` judge cache hits).

| Metric | Baseline (`rule2b_r2_oracle`, 30 in-law) | Candidate (`m51_test`, 30 in-law x2) |
| :--- | :---: | :---: |
| In-law `relation_ok` | **27.0 / 30** (27–27) | **25.5 / 30** (25–26) |
| Mean meaning (1–5) | — | **4.75** (4.7–4.8) |
| Added content (bad) | — | **2.5 / 30** (2–3) |
| Names/dishes/numbers OK | — | **28.0 / 30** |
| Respect / Gender / Plain | — | **27.5 / 30.0 / 28.0** |
| Perfect (5/5, clean) | — | **23.5 / 30** (23–24) |
| Latency p50 / p95 | — | **336.3 / 694.25 ms** |

## Findings & Decision
- `IL01` (`ta→hi`) still produced `चाची`, and `IL30` (`hi→kn`) regressed in repeat 1 (`बहू` → `ಹೇಳಿ`, plus `cooking` instead of `cleaning the kitchen`).
- **Decision: REVERTED** `calls_translator/sarvam_client.py` because exact-match `relation_ok` dropped (`27.0 → 25.5 / 30`). Kept `evals/mt_harness_m51_test.json` and this report.
