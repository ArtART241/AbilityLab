# Experiment plan

*Draft of 12.11.2026, for Artem to decide. Nothing has run yet. Everything marked **open** is a decision; the rest is a proposal that follows from the research questions and the development runs. Once it's decided, the plan is frozen with a tag (`prereg-v1`) before the first run that counts.*

## What is fixed

Frozen with `dsl-v0.3.1` (11.11.2026) and not varied: the language, the prompt with its seven few-shot examples, the grammar without whitespace, `top_p` 0.95, `max_tokens` 1024 (4096 with thinking), context 8192, llama.cpp b11669, `--parallel 1`, all layers on the GPU. Seeds: repetition *n* of a description uses seed 42 + *n*, for every model and mode. Both fence policies (`reject`, `strip`) are evaluated from the same raw outputs, without running anything twice.

## The corpus

**30 descriptions in 3 complexity levels**, 10 each. Artem writes them; they must not overlap with the dev set (`data/dev/`), the depth-2 set or the few-shot examples, and no description names a known spell ("cast Accio"), so the model works from the description, not from what it knows. Every description gets a **checklist** of what a fitting spell must contain.

Proposal for the levels:
1. **Simple:** one body, one effect ("Freeze the enemy I'm aiming at").
2. **Composed:** several effects, a filter, a state or a lasting body ("A ring of fire around me that burns enemies for five seconds").
3. **Nested:** a spawn or a timed event ("A grenade that splits into three bombs that each leave a slowing cloud").

**Checklists as small rules on the program**, not prose, so the fit can be scored automatically and the same way every time. For example, for "a fireball that explodes and sets the ground on fire":

```json
{"id": "c2_firebomb", "must": ["body=projectile", "element=fire", "on_hit has damage on area|spawned zone", "a spawned zone applies burning"],
 "must_not": ["target caster with damage"]}
```

The score is the share of `must` items met, and zero if any `must_not` item holds. How exactly the rules are written is **open**; a handful of rule kinds (body, element, effect with target, state, spawn depth, event) should cover the corpus.

Files: `experiments/corpus/descriptions.jsonl` and `experiments/corpus/checklists.jsonl`.

## The experiments

Times are estimated from the development runs (11.11.: 1.4–4.8 s median per call without the game, Qwen with thinking 6–15 s).

| # | For | Models | Varies | Per cell | Calls | Time |
|---|---|---|---|---|---|---|
| **E1** | FF2, FF3 | Gemma 3 4B, Gemma 4 E4B, Gemma 4 12B, Qwen3.5-9B, Nemotron 3 Nano 4B | decoding: free, constrained | 30 descriptions × 10 repetitions | 5 × 2 × 300 = **3,000** | ~2.5 h |
| **E2** | FF2 | Gemma 3 4B, Qwen3.5-9B, Gemma 4 12B | temperature 0 and 1.0 (0.7 is E1); constrained | 30 × 10 | 3 × 2 × 300 = **1,800** | ~1.5 h |
| **E3** | FF3, side question | Qwen3.5-9B | thinking on; constrained and free | 30 × 5 | 2 × 150 = **300** | ~1 h |
| **E4** | baseline | 2 hosted models (**open** which) | free only | 30 × 10 | 2 × 300 = **600** | ~0.5 h, a few euros |
| **E5** | FF1 | Gemma 3 4B, Qwen3.5-9B, Gemma 4 12B | frame cap 30, 60, none; in the running game | 10 descriptions × 3 repetitions | 3 × 3 × 30 = **270** spells | ~3–4 h |

**E1, the main experiment.** Every model in both decoding modes at the study's temperature. It answers FF3 (model and decoding against validity, fidelity and time) and gives FF2's consistency per model and mode. Nemotron is the odd one out (another family, a weak free mode) and is cheap to keep.

**E2, temperature.** Does consistency come from the model or from sampling? Temperature 0 is the control: the same program every time, unless the server is nondeterministic, which is itself worth knowing. 1.0 shows how quickly consistency falls apart. Three models across sizes and families are enough for the trend.

**E3, thinking.** A side question, not a factor of the main design: the study holds chain of thought off. Only Qwen3.5-9B, because its thinking works with our grammar (`</think>`); Gemma 4 thinks in another format that hasn't been tried. Five repetitions, because a call takes 6–15 s. Expect cut-offs at 4096 tokens on level 3 (8 of 69 in development).

**E4, hosted models.** The upper bound: how good does it get with a large model and the same prompt? Free mode only, since APIs take no grammar (`CAVEATS.md` C-42). This compares directly with E1's free mode. Which providers and models is **open**; a dated snapshot each, and the access date goes into the thesis.

**E5, runtime cost in the game.** At home, at the machine, not remotely: the packaged game fullscreen at **1920×1080** (Artem's display), windowed or fullscreen **open**. Per model and frame cap: 10 descriptions from the corpus (a mix of all three levels), 3 repetitions, constrained, with a pause between spells so the "just before" figures show the idle game. `scripts/log-gpu.ps1` runs alongside. **Baselines:** the game alone for 5 minutes per frame cap (no model loaded, then a model loaded but idle), and the model alone from E1. Gemma 4 12B may not fit next to the game at 1080p (11.9 of 12.3 GB at 720p on 05.11.); if so, that's a result.

**Total:** about 5,700 calls without the game, roughly 6 hours unattended, plus E5's 3–4 hours at the machine.

## What each experiment measures

| Measure | From | FF |
|---|---|---|
| Validity L0–L3, per fence policy; how often numbers were capped; first failing rule | every record | FF3 |
| Fit to the description (checklist score) | records + checklists | FF3 |
| Identity rate across repetitions (`strip_presentation`, the main FF2 measure), masked identity, tree edit distance, Jaccard | canonical forms per description | FF2 |
| Time to the first token, total time, tokens per second, output tokens | every record | FF1, FF3 |
| Frame rate and frame times (p50, p95, p99, slowest, frames slower than 33 ms) while building and while idle | `Saved/SpellMeasurements.csv` | FF1 |
| VRAM, GPU load, clock, power; RAM of the system, llama-server and the game (current and peak) | `scripts/log-gpu.ps1` | FF1 |

**Statistics** (proposal): proportions with Wilson intervals; free against constrained paired per description and seed (McNemar); times and distances with medians and a rank test between models; FF2 per description, then averaged. Everything per complexity level as well as overall.

## What has to be built before the runs

1. **Checklist scoring** in the harness, once the rule kinds are settled.
2. **An unattended in-game run for E5:** today `-SpellForgeTest` uses a fixed list. It needs the descriptions from a file, a number of repetitions, a pause between spells, and the frame cap from the command line.
3. **A runner for E1–E4** that goes through the matrix (starting and stopping the server per model) and writes the logs into `experiments/runs/<experiment>/`, kept out of git like `runs/`.
4. **The analysis script** that turns the logs into the tables above.

## Open decisions

| | Question | Proposal |
|---|---|---|
| 1 | Hypotheses and thresholds, written down before the runs (`prereg-v1`) | e.g. "constrained decoding raises L1 validity by at least 20 points on every model"; to be worded together |
| 2 | Temperatures for E2 | 0 and 1.0 |
| 3 | Repetitions | 10 in E1, E2, E4; 5 in E3; 3 in E5 |
| 4 | Hosted models for E4 | two, from different providers; a dated snapshot each |
| 5 | E5: fullscreen or windowed at 1080p, and which frame caps | fullscreen; 30, 60 and uncapped |
| 6 | Nemotron in E1 | keep |
| 7 | How the checklist rules are written | a few rule kinds, as in the example |
