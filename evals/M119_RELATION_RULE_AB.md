# M119: "translate each relation word independently" rule (not shipped)

**Trigger:** in two live 5-call smokes (M71, M118), en→mr *"Thatha, Amma said she will bring metformin tomorrow morning."* came out as *"आजोबा, आजीने…"* (Amma = mother, rendered as grandmother).

**Candidate:** one general sentence added to the relation rule (no word lists): translate each family relation word independently by its exact link and generation, including Indian kinship words spoken inside English sentences, never shifting a relation to match another relative in the sentence.

**Harness:** 70 standard items + 3 new en→mr code-mixed cases (IL31–IL33), text-only, placeholders off (same as production), 1 run each. Cost 1.92 credits.

| Run | Meaning | Perfect | Added words | Relation OK |
| :-- | :--: | :--: | :--: | :--: |
| Baseline prompt (`m119_base`) | 4.86 | 61/73 | 3/73 | 68/73 |
| With rule (`m119_rule`) | 4.86 | 66/73 | 4/73 | 69/73 |

**IL31 (the live failure sentence):** the baseline already gives *आजोबा, आई म्हणाली…* (correct), so the text harness does not reproduce the live error.

**Decision:** not shipped. It misses the clear-win bar (+0.3 meaning or 2 fewer added-word items), and the +5 perfect is within one-run judge noise. The live error must come from something the text-only harness does not exercise (likely clause streaming or the previous turns carried as context in a live call), so the next step is to reproduce it on the live path, not to change the prompt. Both commits were reverted.

Raw: `evals/mt_harness_m119_base.json`, `evals/mt_harness_m119_rule.json`.
