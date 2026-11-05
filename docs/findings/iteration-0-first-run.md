# Iteration 0: what the first model runs showed

*Run on 04.11.2026. Notes for the thesis (build–evaluate cycle), not results: see "Limits" first.*

Everything can be recomputed from the raw log:

```
python -m harness.reevaluate runs/20261104-181905-gemma-3-4b-it-Q4_K_M.jsonl
```

(`runs/` is not in git, so keep this log.)

> **Read this with `iteration-0-model-comparison.md`.** This document describes one model, Gemma 3 4B. Comparing four models showed that several points here are Gemma 3 habits, not general results: the fence (1), same seed giving the same program (2), latency (3), rare composition and unused vocabulary (8, 9), formatting (22) and salvage (26).

## Setup

| | |
|---|---|
| Model | Gemma 3 4B IT, Q4_K_M, all layers on the RTX 3060 |
| Server | llama-server b11669-620d2225c, context 8192, one slot |
| Calls | 12 dev descriptions × free/constrained × 3 seeds (42, 43, 44) = 72, plus 24 in a first pass |
| Sampling | temperature 0.7, top_p 0.95, max 1024 tokens |
| Prompt | system rules + vocabulary doc + 4 few-shot examples: about 2900 tokens |

## Limits

- **Not a measurement.** The UE editor was open and another session was downloading models onto the same disk, so timings are only rough.
- **Small and not independent.** 12 descriptions, one model, 3 repetitions. The seeds are shared between modes.
- **The descriptions are mine** (Claude's), written to iterate on the DSL. They are not the evaluation corpus and must stay separate from it.
- **The fidelity remarks are my reading** of the programs, with no reference programs behind them.
- **The rules changed afterwards.** All numbers here are re-evaluated with the relaxed `formation` rule, on outputs generated with the old prompt text.

## Numbers for orientation

| | Constrained | Free, fence rejected | Free, fence stripped |
|---|---|---|---|
| L0 parses | 100 % | 0 % | 94 % |
| L1 schema | 97 % | 0 % | 36 % |
| L2 semantic | 69 % | 0 % | 36 % |

L2-valid share by description level:

| Level | Constrained | Free, fence stripped |
|---|---|---|
| 1 (simple) | 100 % | 75 % |
| 2 (medium) | 58 % | 25 % |
| 3 (complex) | 50 % | 8 % |

## Free vs. constrained

1. **Free decoding nearly always wraps its answer in a code fence**: 35 of 36 outputs, although the prompt forbids it and no example has one. So rejecting the fence measures a chat habit. This led to the fence policy (`--fence reject|strip`).
2. **The same seed gives the same program in both modes, as long as free stays valid.** In 4 of the 5 descriptions where both modes have schema-valid results, all stripped forms are shared (`dev_bolt`, `dev_push`, `dev_sleep`, `dev_firering`). So the grammar doesn't seem to change what the model writes until the model drifts. This needs checking on more data, but if it holds it's a useful way to explain the constraint: a guard rail rather than a different generator.
3. **Latency is about the same.** Median 3.3 s free, 3.4 s constrained; 80 vs. 76 tokens/s. The grammar's cost seems small here. Measure properly for FF1.
4. **The constraint moves failures to a deeper level.** Free fails at L1, constrained at L2. Free's L1-valid programs all pass L2 too (13 of 13); they are the simple ones. Constrained gets further on hard descriptions, then trips on meaning. `dev_daggers` shows it best: 3 of 3 constrained valid, 0 of 3 free.
5. **Why free fails at L1 tells us about the language**, and the grammar hides exactly this:
   - **Effects nested a level too deep:** `{"effect": {"damage": {...}}}` (10 issues).
   - **`"motion": "seek"` and similar as a plain word** on projectiles (8 issues). I caused this one: orb's `motion` *is* a plain word (step 1 decision), projectile's is an object. One field name with two shapes confuses the model.
   - **`"target": "caster"`** as a plain string instead of a selector.
   - **Missing or invented fields:** `lifetime` missing on orbs, `style.element: "earth"`, `motion_details`, `repeat`, `x`/`y`/`z`.
   - **Empty `"triggers": []`**, which my "no empty lists" rule forbids.
6. **So free decoding is useful even if it loses on validity:** it's a free diagnostic for which parts of the language a model finds unnatural. That's a possible answer to the question whether unconstrained decoding has benefits of its own, and it's a hypothesis to test, not a result.

## What the model does with the language

7. **Simple spells come out right.** `dev_heal` becomes `self` + `start` + `heal` on `caster`; `dev_sleep` becomes a ray that puts the subject to sleep. Level 1 is 100 % valid under the constraint, and the programs do what was asked.
8. **Composition rarely appears, although it's the DSL's central idea.** `spawn` occurs in only 2 of 36 constrained programs and 4 of 34 free ones, although Bombarda in the examples shows it. "Splits into three" became `count: 3` at launch instead of a spawn on hit.
9. **Large parts of the vocabulary were never used:**
   - `barrier`: 0, even when asked for a wall, and although Protego is an example.
   - `set_motion`: 0. `properties`/`light`: 0, even when asked for a *light*.
   - `every`: 0 under the constraint and 1 in free, even for "every second" and "keeps damaging".
   - `heal`, `kill`, `teleport`, `carry`, `remove_state` barely or not at all, partly because few descriptions ask for them.
10. **Valid doesn't mean it does what was asked:**
    - `dev_torch`: a floating light without any light, so it's invisible.
    - `dev_wall`: a `zone` with an inward impulse instead of a `barrier`.
    - `dev_firering` and `dev_storm`: "keeps damaging" and "every second" became one hit on `start`.
    - `dev_daggers`, one valid variant: damage on `target_in_range` while nothing flies at anyone.
11. **Filters are overused and sometimes can't match anything.** `tags_all: ["Creature", "Destructible", "Enemy"]` (2×) and `["Creature", "Enemy", "Movable"]` (2×) require all tags at once, on "everything inside". `tags_all` probably reads like "any of these" to the model. `dev_storm` filters on `Conductive` (9×), so it hits only conductive things, which seems to be free association with lightning.
12. **The examples get copied, including where they don't apply.** `at: {anchor: "this"}` on the cast spell (invalid, 3×) looks taken from Bombarda's sub-spell. Names follow the Harry Potter examples into pseudo-Latin (`Fulmine`, `Sanatio`, `Somnus`, `Tempestas`). The fixtures being what they are, that's expected, but it's worth keeping in mind for the thesis, since it shows how strongly few-shot shapes the output.
13. **`gravity: 1`** appears on several projectiles nobody asked to arc, and `direction: toward_subject` on 6 cast bodies (see point 15).
14. **Constrained semantic failures** (first issue per program, out of 36): `occupants_without_zone` 5, `anchor_context` 3, `event_body` 2 (`enter` on a projectile), and `maximum` 1. The last is C-01 in practice: a decimal range the grammar can't enforce (`duration: 60`).

## Findings about the validator and the DSL

15. **A gap in L2: `direction: toward_subject` on a cast body.** There is no subject at cast time, so it means nothing, and the interpreter silently flies straight ahead. 6 constrained programs have it, all pass L2. Candidate for a new rule; not added yet.
16. **My `formation` rule was too strict.** `count: 1` with `formation: single` is harmless, so it's now allowed and equals no formation (C-28).
17. **Orb's plain-word `motion` is worth rethinking** (see point 5), for example by making it a `motion` object as on projectiles.
18. **The `name` is more stable than I claimed.** 6 of 12 descriptions got the same name in every parsable run (`Fulmine` 6 of 6). `strip_presentation` changes the identity count for only 2 of 12. It's still the right main measure, since a name doesn't affect gameplay, but my stated reason was wrong. Other models or higher temperatures may differ.
19. **Numbers cause much of the remaining variation:** masking them reduces the number of distinct forms for 6 of 12 descriptions. All four level 1 descriptions end up with only 1 or 2 forms.
20. **Identity rate says little with 3 repetitions.** Its floor is 33 %. The evaluation's 10 repetitions will help. Tree edit distance was more informative here: 0.00–0.10 for simple descriptions, up to 0.46 for complex ones.

## Findings about prompt and output

21. **Few-shot examples fixed the number problem.** 0 of 96 outputs have long decimals, against 772 tokens in one output before (C-11).
22. **Examples don't fix the formatting.** 35 of 36 constrained outputs are pretty-printed although all examples are compact. That's 1.85× the characters of the same JSON without whitespace. Every whitespace token costs latency, so a compact grammar could be a cheap FF1 win. Token effect not measured yet.
23. **The prompt cache works.** First token after 1.71 s cold, about 0.13 s warm (median). Only the first call after a server start is cold.
24. **Nothing was truncated.** Longest output 852 tokens, with a limit of 1024.
25. **Internal notes nearly reached the model.** Text like "Spec §8 Q2 still open" was in `vocab.py`'s docs and would have ended up in the prompt. Model-facing text has to be treated as part of the experiment.

## L3: what salvage adds

Same 72 outputs, evaluated later (fence policy `strip`):

| | L2 valid | L3 valid (after salvage) |
|---|---|---|
| Constrained | 25 of 36 | 25 of 36 |
| Free | 13 of 36 | 13 of 36 |

26. **Salvage as specified gains nothing over removing the fence.** The repairs do run (35 text extractions, 14 dropped keys, 2 dropped empty lists, 1 clamped number), but no program ends up valid because of them. Against the strict `reject` policy, L3 still lifts free from 0 % to 36 %, and all of that comes from the fence.
27. **The repairs miss where the failures are.** The remaining free failures are structural (`unknown_variant` 13, `type` 11, `required` 8, `enum` 3), and the constrained ones semantic (`occupants_without_zone` 13, `anchor_context` 3, `required_filter` 2, `event_body` 2; all issues counted). The one clamped program (`duration: 60` to 30) also breaks an L2 rule, so it still fizzles.
28. **Programs often have several problems at once:** 6 of 11 constrained and 9 of 23 free fizzles have more than one issue. So a repair for a single error type would gain less than its count suggests (see my 83 % error below).
29. **A possible extension, not built:** two free failure patterns are mechanical enough to repair deterministically: unwrapping `{"effect": {"damage": {...}}}` and turning `"motion": "seek"` into an object. That would go beyond the spec's list, and fixing the language might be better (C-29). It would also make free look better for reasons that have nothing to do with the model, so it's a method decision for the thesis.

## Errors of mine worth keeping

- **"L2 would rise to about 83 %."** It went from 67 % to 69 %. I'd counted only each program's first error, and most of those programs also broke another rule. Failure statistics have to look at all issues, or at most state clearly that they count first issues.
- **"A model invents a new name in almost every run"** was an assumption I never checked (point 18).
- **The reason for both:** I stated expectations before looking at the data. Re-evaluating the log caught them, which is an argument for keeping raw outputs.

## Questions this leaves open

- Should the few-shot examples change before the freeze (fewer Harry Potter names; one with `every`, one with `spawn` as a split)? Any change must apply equally to all configurations.
- Should `tags_all` be explained better or get a simpler form?
- Do the descriptions need to be checked against the vocabulary, so that every word gets asked for at least once?
- Do these patterns hold for the other models?
