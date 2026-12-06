# Experiments: decisions, open points, to-dos

*The one place where the state of the study design is kept, so nothing lives only in a chat. `plan.md` describes the design; this file says what of it is decided, what is still open, and what is left to do. When something is decided, it moves from "Open" to "Decided" with the date and the reason. Last updated 06.12.2026.*

## Open decisions

Roughly in the order they block other work.

| # | Question | Options | Recommendation | Blocks |
|---|---|---|---|---|
| O3 | **Thresholds and hypotheses**, written down before the runs (`prereg-v1`). The exposé promises recommendations on "welche Modellgröße mit welchen Einstellungen vorab festgelegte Schwellen für Latenz, Bildrate und Gültigkeit einhält" | to be worded together | *Proposal 06.12.:* **Thresholds** a configuration must meet in the game (E5) to count as practical: T1 time until the spell is ready, median ≤ 5 s and 95th percentile ≤ 10 s; T2 at a frame cap of 60, while building: median ≥ 57 fps and at most 1 % of frames slower than 33 ms; T3 at most 5 % of spells fizzle (invalid after capping); T4 fit to the description ≥ 70 %; T5 no shared GPU memory for llama-server (it fits in VRAM). **Hypotheses:** H1 constrained decoding raises validity on every model; H2 it doesn't lower fit (by more than 5 points); H3 Gemma 4 12B fits better than E4B and takes longer; H4 consistency falls as temperature rises, and temperature 0 gives identical repetitions; H5 the model's speed in the game falls as the frame cap rises. Tests at α = 0.05 with Holm's correction | `prereg-v1` |

## Decided

| Date | Decision | Why |
|---|---|---|
| 11.11. | The DSL (v0.3.1), the prompt with its seven few-shot examples, the sampling settings and the token limit are frozen (tag `dsl-v0.3.1`) | One changed prompt line moved results by several points (C-29); the experiments must measure one fixed system |
| 12.11. | E5 runs at home on Artem's 1080p display, not remotely. The 1440p session of 12.11. is development data | A remote session at 1440p isn't the setup the thesis describes (C-32) |
| 12.11. | During measurements, everything not needed is closed | Clean RAM, VRAM and frame figures that belong to llama.cpp and the game |
| 12.11. | RAM is logged: the system's, and current, peak and private memory of llama-server and the game (`scripts/log-gpu.ps1`, commit 7c44d19) | The exposé promises peak RAM for FF1 |
| 06.12. | **O1, fidelity: the checklist is the measure.** A reference program per description serves as a test of the description and its checklist (it must pass the validator and meet every `must`). **TED to the reference is computed too, as a side result** (normalized, numbers masked, presentation stripped), and compared with the checklist: its rank correlation with the checklist share, how it moves with model and temperature, and the two kinds of disagreement inspected by hand: low TED but failing the checklist (like the pull-instead-of-push example) and high TED but fitting (a valid alternative). Plus a hand-rated sample of about 60 outputs, rated blind | The checklist judges meaning, TED judges form (the push-beam example). TED costs nothing extra, keeps the exposé's measure, and where the two disagree shows what each one misses |
| 06.12. | **O2, checklist format:** a few rule kinds in JSON (body, element, effect with target/state/direction, spawn, event), each allowing alternatives. Main score: **fits** (every `must` met, no `must_not`), yes or no; the share of `must` items met next to it | A script can check it the same way every time; a yes/no score suits the planned proportions with intervals and the paired comparison; the share shows how close a miss came |
| 06.12. | **O11, complexity levels:** each level is defined by the structure of the description's reference program, so the assignment can be checked. Level 1: one body, at most two effects, nothing that lasts. Level 2: several effects, a filter, a state, or a lasting body (zone, orb, barrier). Level 3: a spawn or a timed event. Every result is reported per level and overall, unweighted; the unknown mix of levels real players type (C-37) is named as a limitation | A level by judgement would be arguable; weighting by a guess would be arbitrary; per-level results say more than one overall figure |
| 06.12. | **O4, temperature:** 0.7 in E1 (all models). E2 adds 0 and 1.0 for Gemma 3 4B, Qwen3.5-9B and Gemma 4 12B. Plus a **same-seed rerun**: one model's whole E1 block (300 calls) again with the same seeds, to check that a fixed seed reproduces locally | Separates consistency that comes from the model from consistency that comes from sampling; the exposé promises the check of temperature 0 and a fixed seed, which are two separate checks |
| 06.12. | **O5, repetitions:** 10 in E1, E2 and E4; 5 in E3; 3 in E5 | 10 keeps the per-level rates usable (about ±8 points at 100 outputs instead of ±11 at 50) and gives FF2's identity rate steps of 10 %; E3's calls take 6–15 s; E5 is watched in real time and measures timings |
| 06.12. | **O6, models for E1:** all five (Gemma 3 4B, Gemma 4 E4B, Gemma 4 12B, Qwen3.5-9B, Nemotron 3 Nano 4B). FF3's size question rests mainly on Gemma 4 E4B against 12B (same family, generation and quantisation); all five show the spread between families | The cleanest size pair available; family matters as much as size (development). Limitations: different quantisation schemes (Q4_K_M, q4_0 QAT), E4B isn't an ordinary 4B model, five models aren't a sample of all small models |
| 06.12. | **E4 gets two hosted models** (Artem; not one, as recommended for time), mid-range frontier models, free mode only, 10 repetitions, run last. Which two: O7 | An upper bound with the same prompt, from two providers |
| 06.12. | **O7, hosted models: GPT-6.2 Sol (OpenAI) and Gemini 4 Neon (Google)**, the lowest reasoning setting each offers, exact model names and access date recorded. How to reach them (one router account or the providers' own endpoints) depends on Artem's accounts | The two cheapest of the three candidates (about $1–5 each for E4), two providers, and no question of a home advantage for the Claude family that helped build the DSL and the prompt |
| 06.12. | **O8, E5 setup:** borderless fullscreen at 1920×1080, set on the command line and recorded; VSync off; frame caps 30, 60 and uncapped. Started at the machine, no remote connection during the run | Realistic for how people play, and the difference to exclusive fullscreen is small on Windows 11; the caps show the trade-off between game smoothness and spell time as a curve; a remote session changes resolution and GPU load (12.11.) |
| 06.12. | **O9:** llama-server runs with `--no-mmap` in all runs (E1–E5) | Honest RAM figures (no mapped model file in the working set) and one server setup everywhere; no effect on generation, since every layer is on the GPU |
| 06.12. | **O10:** shared GPU memory is logged per process (llama-server, the game) once a second, in a background job of `log-gpu.ps1`, into a third file. The driver's CUDA system-memory fallback setting is recorded as found, not changed | When VRAM is full, Windows and the driver move memory into system RAM and everything slows down without an error; nvidia-smi doesn't show it. Gemma 4 12B next to the game is the likely case. Players have the default setting |
| 12.11. | **Numbers get no analysis per parameter.** FF2's "Parameter" is covered by one figure per model: the gap between identity with numbers and with numbers masked (both already computed) | The prompt gives no reference for balance (no costs, no mana), so a wide spread is expected by design and says more about the setup than about the models. One sentence in the results |

## Deviations from the exposé

For the method chapter: what changed against the exposé, and why. The exposé isn't graded, but the thesis should say where it went another way.

| Exposé | Now | Why |
|---|---|---|
| A hand-written reference program per description; distance to it as a supplementary fidelity measure | A checklist is the fidelity measure; the reference stays, as a test of the checklist, and TED to it is reported as a side result and compared with the checklist (O1, 06.12.) | Several valid programs per description; a single reference punishes correct alternatives and can rank a wrong spell closest |
| "Streuung numerischer Parameter" | The gap between identity with and without numbers | See "Decided", 12.11. |
| Not in the exposé: temperature 1.0 (E2), thinking (E3), hosted models (E4), two fence policies, Jaccard | Added | E2 shows how fast consistency falls apart; E3 because Qwen3.5 can think; E4 as the upper bound and the link to Drake & Dong's cloud models |

Everything else follows the exposé: each model with and without grammar, 30 descriptions in three levels, 10 repetitions with changing seeds, TTFT, latency, tokens per second, VRAM and RAM, frame time against a run without inference, validity, identity rate, TED between repetitions, temperature 0 with a fixed seed, nonparametric tests, thresholds set in advance.

## To do before the runs

- [ ] **Artem: the corpus**, 30 descriptions in three levels, separate from `data/dev/` and the few-shot examples, naming no known spell. Plus a checklist per description, and a reference program if O1 is (b).
- [ ] Decide O1–O11 and move them to "Decided".
- [ ] Checklist scoring in the harness (format: O2).
- [ ] Reference programs for the corpus: Claude drafts, Artem reviews; each must pass the validator and meet its own checklist.
- [ ] Hand-rated sample: about 60 outputs, drawn at random across models and levels, rated by Artem without seeing the checklist result.
- [ ] Failure statistics count every issue of a program, not just the first (C-29); check what the harness counts today.
- [ ] An unattended in-game run for E5: descriptions from a file, repetitions, a pause between spells, the frame cap from the command line.
- [ ] A runner for E1–E4 that goes through the matrix, starts and stops the server per model, and writes to `experiments/runs/<experiment>/`.
- [ ] The analysis script: the tables in `plan.md`, per level and overall, including the numbers gap; TED to the reference against the checklist (rank correlation, by model and temperature, the two kinds of disagreement listed for inspection); agreement between the checklist and the hand-rated sample.
- [ ] Try the API backend against a real provider once (C-42).
- [ ] **Later (Artem): API access for E4.** Two ways: (a) **OpenRouter**, one account, one prepaid top-up, one key for both models, OpenAI-style already (a small fee on top-ups; check its terms on unused credit); (b) **directly**: OpenAI (account exists, needs a top-up) plus Google's Gemini API (an API key from Google AI Studio with the Google account, billing switched on; Gemini also offers an OpenAI-compatible endpoint, to check). Recommendation: (a), fewer accounts, cost difference of cents. The key goes into an environment variable. Check prices on the providers' own pages first; E4 runs last.
- [ ] Check that the API backend can set each hosted model's reasoning to the lowest level, and that `reasoning_tokens` are logged; note each model's exact name and the access date.
- [ ] The same-seed rerun of one model's E1 block (O4), compared output by output.
- [ ] Shared GPU memory per process in `scripts/log-gpu.ps1` (O10), and note the driver's CUDA system-memory fallback setting.
- [ ] `--no-mmap` in `scripts/start-llama-server.ps1` for all runs (O9); check that every model loads with it next to the game.
- [ ] E5 command line: borderless 1920×1080, VSync off, frame cap (O8).
- [ ] Freeze this plan with the tag `prereg-v1` before the first run that counts.
- [x] RAM logging (12.11.).

## Notes for the thesis text

Things that came up and belong somewhere in the text.

- **Results:** validity under constrained decoding is 97–100 % on all five models in development, so it doesn't separate them; that's why fidelity is measured (C-27).
- **Results:** the numbers gap in one sentence. **Discussion:** with a cost or mana reference, the numbers could be judged against something (future work).
- **Method, related work on judging fit (all citations to check before use):** five families. (1) Comparison with a reference: exact match, BLEU (Papineni et al., 2002), CodeBLEU, which adds syntax-tree and data-flow matching (Ren et al., 2020), tree edit distance; punishes valid alternatives. (2) Running the output against tests: pass@k on HumanEval (Chen et al., 2021); for text-to-SQL, Spider reports exact match *and* execution accuracy side by side (Yu et al., 2018), and test-suite accuracy (Zhong et al., 2020) fixes execution's false positives. Our checklist is the counterpart of tests, since a spell can't be executed and compared automatically. (3) Checks that a script can verify: IFEval's verifiable instructions (Zhou et al., 2023); InFoBench splits each instruction into yes/no requirements and reports the share met (Qin et al., 2024), which is our share score. (4) An LLM as judge (Zheng et al., 2023), as Drake & Dong did; known biases (position, length, its own outputs). (5) Human rating, the reference point, with agreement measured (e.g. Cohen's kappa). Our design combines (2)/(3) as the measure, (1) as a side result, and (5) to check the measure. With non-deterministic outputs, all of them score each sample and report rates or averages over repeated samples, as we do.
- **Method, the push-beam example (development runs, 11.11.):** for "A beam that shoves whatever it touches away from me", 12 of 18 constrained outputs were a `ray` and 6 a `projectile`, even though the description says "beam". Against a hand-written reference (a ray pushing the subject away), the tree edit distance (numbers masked, presentation stripped) is 2 for Qwen's correct projectile, 3 for Nemotron's ray that pushes everything within 3 m, 8 for Gemma 3's ray with an extra `remove_state levitating`, and **1 for a wrong program that pulls toward the caster**. The distance to a single reference ranks the wrong spell as the closest; the checklist gives it 0. Strong argument for the checklist; also shows that even level-1 descriptions have several valid programs.
- **Method/limits:** the few-shot examples shape the answers (C-29); the results depend on this DSL (the threat to validity Artem raised on 07.11.); development runs shaped the DSL and are not measurements.
- **Method/limits, E4:** if Claude Opus is one of the hosted models, say that the DSL, prompt and few-shot examples were built with help from a Claude model; a possible home advantage is unlikely (no memory of those sessions) but has to be named. Name the access date and exact model names.
- **FF1 method:** with mmap, llama-server's working set includes the mapped model file; the private memory is the honest figure (O9).
