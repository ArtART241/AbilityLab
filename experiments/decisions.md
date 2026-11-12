# Experiments: decisions, open points, to-dos

*The one place where the state of the study design is kept, so nothing lives only in a chat. `plan.md` describes the design; this file says what of it is decided, what is still open, and what is left to do. When something is decided, it moves from "Open" to "Decided" with the date and the reason. Last updated 12.11.2026.*

## Open decisions

Roughly in the order they block other work.

| # | Question | Options | Recommendation | Blocks |
|---|---|---|---|---|
| O1 | **How fit to the description (fidelity) is measured** | (a) checklist only; (b) a reference program per description *and* a checklist, as the exposé promised the reference | (b): the checklist is the main measure; TED to the reference is reported next to it. The reference also proves each description can be built in v0.3.1, and comparing the two shows how often valid alternatives occur | the corpus, the scoring |
| O2 | How the checklist rules are written | free text; a few rule kinds (body, element, effect with target, state, spawn, event) | a few rule kinds, so a script can check them | the scoring |
| O3 | **Hypotheses and thresholds**, written down before the runs. The exposé promises "vorab festgelegte Schwellen für Latenz, Bildrate und Gültigkeit" | to be worded together | e.g. "constrained decoding raises L1 validity by at least 20 points on every model", plus a latency and a frame-rate threshold | `prereg-v1` |
| O4 | Temperature | fixed 0.7 in E1, and E2 varies it (0 and 1.0); or fixed everywhere | 0.7 in E1, 0 and 1.0 in E2. Temperature 0 also answers the exposé's question whether a fixed seed reproduces locally | E2 |
| O5 | Repetitions | | 10 in E1, E2, E4; 5 in E3; 3 in E5 | run time |
| O6 | Models for E1 | the five tried so far; or a size series within one family | the five, Nemotron included (another family, cheap) | E1 |
| O7 | Hosted models for E4 | | two, from different providers, a dated snapshot each | E4 |
| O8 | E5: fullscreen or windowed at 1080p, which frame caps | | fullscreen; 30, 60 and uncapped | E5 |
| O9 | E5: start llama-server with `--no-mmap`? | with mmap the server's working set includes pages of the model file, so its RAM figure looks higher than it is | yes for E5; the `private` column shows the real use either way | E5 |
| O10 | Log shared GPU memory (VRAM that Windows moves into system RAM when the card is full)? | nvidia-smi doesn't show it; Windows performance counters do | yes, mainly for Gemma 4 12B next to the game | E5 |
| O11 | How the three complexity levels are weighted | equal; by what real players type (unknown, C-37) | report every result per level and overall, unweighted; name the open weighting as a limitation | analysis |

## Decided

| Date | Decision | Why |
|---|---|---|
| 11.11. | The DSL (v0.3.1), the prompt with its seven few-shot examples, the sampling settings and the token limit are frozen (tag `dsl-v0.3.1`) | One changed prompt line moved results by several points (C-29); the experiments must measure one fixed system |
| 12.11. | E5 runs at home on Artem's 1080p display, not remotely. The 1440p session of 12.11. is development data | A remote session at 1440p isn't the setup the thesis describes (C-32) |
| 12.11. | During measurements, everything not needed is closed | Clean RAM, VRAM and frame figures that belong to llama.cpp and the game |
| 12.11. | RAM is logged: the system's, and current, peak and private memory of llama-server and the game (`scripts/log-gpu.ps1`, commit 7c44d19) | The exposé promises peak RAM for FF1 |
| 12.11. | **Numbers get no analysis per parameter.** FF2's "Parameter" is covered by one figure per model: the gap between identity with numbers and with numbers masked (both already computed) | The prompt gives no reference for balance (no costs, no mana), so a wide spread is expected by design and says more about the setup than about the models. One sentence in the results |

## Deviations from the exposé

For the method chapter: what changed against the exposé, and why. The exposé isn't graded, but the thesis should say where it went another way.

| Exposé | Now | Why |
|---|---|---|
| A hand-written reference program per description; distance to it as a supplementary fidelity measure | **Open (O1)**: a checklist, with or without the reference | Several valid programs per description; a single reference punishes correct alternatives |
| "Streuung numerischer Parameter" | The gap between identity with and without numbers | See "Decided", 12.11. |
| Not in the exposé: temperature 1.0 (E2), thinking (E3), hosted models (E4), two fence policies, Jaccard | Added | E2 shows how fast consistency falls apart; E3 because Qwen3.5 can think; E4 as the upper bound and the link to Drake & Dong's cloud models |

Everything else follows the exposé: each model with and without grammar, 30 descriptions in three levels, 10 repetitions with changing seeds, TTFT, latency, tokens per second, VRAM and RAM, frame time against a run without inference, validity, identity rate, TED between repetitions, temperature 0 with a fixed seed, nonparametric tests, thresholds set in advance.

## To do before the runs

- [ ] **Artem: the corpus**, 30 descriptions in three levels, separate from `data/dev/` and the few-shot examples, naming no known spell. Plus a checklist per description, and a reference program if O1 is (b).
- [ ] Decide O1–O11 and move them to "Decided".
- [ ] Checklist scoring in the harness (after O1, O2).
- [ ] Failure statistics count every issue of a program, not just the first (C-29); check what the harness counts today.
- [ ] An unattended in-game run for E5: descriptions from a file, repetitions, a pause between spells, the frame cap from the command line.
- [ ] A runner for E1–E4 that goes through the matrix, starts and stops the server per model, and writes to `experiments/runs/<experiment>/`.
- [ ] The analysis script: the tables in `plan.md`, per level and overall, including the numbers gap.
- [ ] Try the API backend against a real provider once (C-42).
- [ ] If O10 is yes: shared GPU memory in `scripts/log-gpu.ps1`.
- [ ] Freeze this plan with the tag `prereg-v1` before the first run that counts.
- [x] RAM logging (12.11.).

## Notes for the thesis text

Things that came up and belong somewhere in the text.

- **Results:** validity under constrained decoding is 97–100 % on all five models in development, so it doesn't separate them; that's why fidelity is measured (C-27).
- **Results:** the numbers gap in one sentence. **Discussion:** with a cost or mana reference, the numbers could be judged against something (future work).
- **Method:** why a checklist instead of only a reference program. Code generation research moved from comparing to one reference solution to running tests against the code, for the same reason (the Codex/HumanEval paper, Chen et al., 2021; check the citation before using it).
- **Method/limits:** the few-shot examples shape the answers (C-29); the results depend on this DSL (the threat to validity Artem raised on 07.11.); development runs shaped the DSL and are not measurements.
- **FF1 method:** with mmap, llama-server's working set includes the mapped model file; the private memory is the honest figure (O9).
