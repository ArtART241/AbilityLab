# Iteration 0: first comparison of four models

*Run on 05.11.2026, out of curiosity after Iteration 0. Development data, not a measurement.*

Logs (`runs/`, not in git):
- `20261105-180157-gemma-3-4b-it-Q4_K_M.jsonl`
- `20261105-174338-NVIDIA-Nemotron3-Nano-4B-Q4_K_M.jsonl`
- `20261105-174634-gemma-4-E4B_q4_0-it.jsonl`
- `20261105-175217-gemma-4-12b-it-qat-q4_0.jsonl`

## Setup

The same for all four: 12 dev descriptions × free/constrained × 3 seeds = 72 calls, temperature 0.7, top_p 0.95, max 1024 tokens, context 8192, `--reasoning off`, identical prompt (same hash), llama-server b11669, editor closed.

**Limits:** few descriptions and repetitions, all of them mine. Each model ran once. Quantisations differ (Q4_K_M, QAT Q4_0). Fidelity remarks are spot checks, with no reference programs.

## Results

Validity with the fence policy `strip` (share of 36 calls per cell):

| Model | Constrained L1 | Constrained L2 | Free L1 | Free L2 | Free L2, `reject` | Free L3 |
|---|---|---|---|---|---|---|
| Gemma 3 4B | 97 % | **75 %** | 31 % | 31 % | 0 % | 31 % |
| Nemotron 3 Nano 4B | 86 % | **33 %** | 25 % | 17 % | 17 % | 19 % |
| Gemma 4 E4B | 100 % | **58 %** | 42 % | 25 % | 25 % | 36 % |
| Gemma 4 12B | 100 % | **78 %** | 47 % | 47 % | 42 % | 53 % |

L2 by description level (1 / 2 / 3, fence `strip`):

| Model | Constrained | Free |
|---|---|---|
| Gemma 3 4B | 100 / 75 / 50 % | 67 / 25 / 0 % |
| Nemotron 3 Nano 4B | 33 / 58 / 8 % | 25 / 25 / 0 % |
| Gemma 4 E4B | 75 / 58 / 42 % | 42 / 25 / 8 % |
| Gemma 4 12B | 100 / 92 / 42 % | 100 / 25 / 17 % |

Speed and size (timings without another load on the GPU, but only one run each):

| Model | File | Median s, constrained / free | Output tokens, constrained / free | Tokens/s | First token cold / warm |
|---|---|---|---|---|---|
| Gemma 3 4B | 2.49 GB | 3.4 / 3.5 | 248 / 266 | 75 | 1.37 / 0.14 s |
| Nemotron 3 Nano 4B | 2.84 GB | 1.5 / 1.3 | 119 / 104 | 86 | 2.15 / 0.07 s |
| Gemma 4 E4B | 5.15 GB | 2.3 / 1.5 | 149 / 92 | 68 | 1.81 / 0.16 s |
| Gemma 4 12B | 6.98 GB | 6.7 / 3.1 | 213 / 99 | 34 | 3.25 / 0.31 s |

With a model loaded, VRAM use was about 3.8 GB (Gemma 3), 3.9 GB (Nemotron), 4.2 GB (E4B) and 8.3 GB (12B), of which about 0.85 GB was already in use.

Behaviour (per 36 constrained calls unless noted):

| | Gemma 3 4B | Nemotron | E4B | 12B |
|---|---|---|---|---|
| Programs with `spawn` | 3 | 7 | 8 | 12 |
| with `barrier` | 1 | 3 | 3 | 3 |
| with `every` | 1 | 2 | 5 | 6 |
| with `properties` (light) | 0 | 0 | 2 | 5 |
| with `set_motion` | 0 | 0 | 3 | 3 |
| Mean tree edit distance between repetitions | 0.16 | 0.35 | 0.19 | 0.16 |
| Free outputs with a fence (of 36) | 35 | 0 | 0 | 9 |
| Pretty-printed, constrained / free (of 36) | 35 / 35 | 0 / 0 | 16 / 0 | 22 / 7 |
| Same seed, both L1-valid: identical programs | 11 of 11 | 9 of 9 | 0 of 15 | 7 of 17 |
| Valid only thanks to salvage | 0 | 2 | 4 | 2 |

## What this changes in the first-run findings

Several conclusions from `iteration-0-first-run.md` turn out to be Gemma 3 habits, not general results:

| First run said | With four models |
|---|---|
| Free nearly always uses a fence | Only Gemma 3 (35 of 36), and 12B sometimes (9). Nemotron and E4B never. |
| The grammar costs no latency | True for Gemma 3 and nearly for Nemotron. E4B takes 1.5× as long and 12B about 2× as long, mainly because constrained outputs are longer (149 vs. 92 and 213 vs. 99 tokens). |
| Same seed gives the same program in both modes | Gemma 3 and Nemotron yes; E4B never; 12B partly. So the "guard rail" reading doesn't hold in general. |
| Salvage gains nothing | Gains a little on the other three models: up to 11 percentage points in free for E4B. So L3 stays. |
| Composition and much of the vocabulary hardly get used | Mostly Gemma 3. 12B uses `spawn` in a third of its programs and gives the torch a light every time. |
| Few-shot doesn't change formatting | It does: Nemotron is compact throughout, and E4B in free. |

## What seems to hold across models

These are observations from one run, worth checking later.

1. **The constraint always improves validity**, on every model and at every description level but one (Gemma 4 12B at level 1, a tie at 100 %). This supports H3's direction.
2. **Constrained L1 is not 100 % everywhere.** Gemma 3 and especially Nemotron break decimal ranges (`minimum`, `maximum`; C-01). The two Gemma 4 models didn't in this run.
3. **Size isn't the whole story.** Gemma 4 E4B is twice the file size of Gemma 3 4B and scores lower (58 % vs. 75 %), while Nemotron, about the same size, scores far lower (33 %). So model family matters at least as much as size, which is relevant to FF3: the plan's "one family in several sizes" would isolate size better than this mix does.
4. **`occupants_without_zone` is the top or near-top semantic failure in all four models.** The models want "explode on impact" as a projectile's `hit` acting on `occupants`, without spawning a zone. This looks like a mismatch between what models find natural and what the language allows, rather than a model weakness. Worth considering before the freeze (C-29).
5. **Free failures differ by model:**
   - Nemotron and E4B write compact JSON and often lose track of closing brackets (18 and 10 calls don't parse, mostly `Expecting ',' delimiter`). The grammar prevents exactly this.
   - 12B wraps the program in `{"spell": {...}}` (6×), so `name`, `style` and `body` count as missing.
   - Gemma 3 nests effects (`{"effect": {"damage": ...}}`) and uses `motion` as a word.
6. **Spot checks suggest better fidelity on the larger model.** `dev_wall` becomes a `barrier` on Nemotron, E4B and 12B, but mostly a `zone` on Gemma 3; `dev_split` uses `spawn` on all but Gemma 3; `dev_torch` has a light only on the Gemma 4 models. Validity doesn't capture this (C-27), so FF3 needs reference programs.

## Two things this run taught about the method

- **Hidden reasoning changes everything.** The first attempt ran with the server's default, and Nemotron and 12B spent their tokens thinking: empty answers in half (Nemotron) to nearly all (12B) of the calls, first token after 9–24 s, only 8–11 % constrained L2. Those logs (04.11., `190043`, `191343`, `192424`) aren't comparable, though E4B's 75 % constrained L2 with thinking against 58 % without hints that thinking might help. That would be a study of its own. `run.py` now logs `reasoning_chars`, and it was 0 in all four runs.
- **The prompt is sensitive.** Gemma 3 went from 69 % to 75 % constrained L2 between 04.11. and 05.11. with the same seeds. The relevant differences: one changed line in the prompt's rules and a server flag. So the prompt must be frozen before the runs that count, and small differences between configurations shouldn't be overinterpreted.

## For later

- **FF1:** 12B needs about 7.5 GB of VRAM of its own. With the UE editor's roughly 3 GB next to it, that's tight on 12 GB, so it's worth measuring in a packaged build. It's also about 2–4× slower than the others.
- **Model selection:** nothing here decides it. A size series from one family would answer FF3 better; Gemma 3 4B stays as the anchor to Drake & Dong.
