# Project handover (state of 11.11.2026)

Everything a new session needs that isn't obvious from the code. Keep it current.

## The project

Bachelor thesis (B.Sc. Informatik, IU, dual studies) by Artem. A local LLM translates a player's natural-language spell description into a program in a JSON DSL, which the game validates and interprets at runtime. Research questions: FF1 runtime cost next to a running game, FF2 consistency across repeated runs, FF3 effect of model size and grammar-constrained decoding.

- **Deadlines:** submit by Thu 24.12.2026 (hard); target Fri 18.12.2026. DSL freeze ≈ mid-November.
- **Full context, outside the repo:** Artem's thesis context document (exposé, research questions, IU rules) and a roadmap kept for reference, not to be executed wholesale. Neither is in the repository.

## Where to read what

| Document | Content |
|---|---|
| `docs/spell-dsl-spec.md` | Specification of the language, v0.3.1 (rewritten for the freeze on 11.11.; the v0.2 version is under the tag `iteration-2`) |
| `CHANGELOG.md` | What changed per iteration, and why |
| `CAVEATS.md` | Open points and limitations; resolved ones at the end. **C-43 lists what the experiments still need** |
| `docs/findings/iteration-0-first-run.md` | Everything noticed in the first run (Gemma 3 only) |
| `docs/findings/iteration-0-model-comparison.md` | Four models compared; corrects several first-run conclusions |
| `docs/findings/dsl-comparison-drake-dong.md` | Our DSL against Drake & Dong (2025), the threat to validity, options for refining it |
| `docs/dsl-v0.3-draft.md` | Why v0.3 changed the language, Artem's decisions of 07.11., the trial runs and the engine rules; implemented in Iteration 3. The prototype in `drafts/dsl-v0.3/` is kept as a record |
| `docs/dsl-v0.3.1-draft.md` | Five small fixes of 10.–11.11., Artem's decisions and the check run; implemented in Iteration 4 |
| `docs/findings/qwen3.5-and-thinking.md` | Qwen3.5-9B as a fifth model, and the first runs with thinking on (11.11.) |
| `docs/findings/elden-ring-vocabulary-breakdown.md` | Artem's Elden Ring-style spells broken into vocabulary, and whether v0.3 holds |
| `experiments/plan.md` | The experiment plan: E1–E5, the corpus, the measures (frozen with `prereg-v1`, 10.12.) |
| `experiments/system.md` | The test system of all counted runs: hardware, driver, settings, versions (for the method chapter) |
| `experiments/matrix.json`, `harness/experiment.py` | The experiment runner (07.12.): starts and stops llama-server per model, writes `experiments/runs/<experiment>/<cell>.jsonl`, resumes where it stopped, monitoring in `experiments/runs/status.json` and `runner.log`. `python -m harness.experiment plan|run|status [E1 E2 …] [--smoke]` |
| `scripts/run-experiments.ps1` | How Artem starts the overnight run: from its own PowerShell window, then close Claude Desktop. Checks, smoke test, real run, keeps Windows awake; started again, it continues where it stopped |
| `experiments/decisions.md` | **The state of the study design:** open decisions, what was decided and why, the deviations from the exposé, the to-dos before the runs, notes for the thesis text. Keep it current |
| `README.md` | Setup and commands |

## State

- **Iteration 0 is done:** vocabulary, generated schema and prompt doc, validator L0–L3, canonical form, metrics, prompt builder, `run.py`, `reevaluate.py`. 444 tests pass (10.12.).
- **UE spell lab works:** all 32 valid fixtures can be cast from JSON files with `Spell.Cast <fixture>` in the editor's console; since 10.12. also the corpus references (`Spell.Cast c3_swift_dash`), from `experiments/corpus/references/` (Artem's first C++ change).
- **The in-game flow works (Iteration 2):** altar → text box → model builds while the game runs → loading bar → five slots on keys 1–5, also in a packaged build. See below. Artem played it on 05.11.: with Gemma 3 4B, 6 of 7 of his spells fizzled, half of them on `occupants_without_zone` (C-37, to look at after he has shown it to friends). With Gemma 4 12B, 5 of 7 were valid, and he was happy with the result. That led to v0.3 (C-38).
- **DSL v0.3.1 is the current language (11.11.):** v0.3 was implemented in Iteration 3 (tag `iteration-3`); v0.3.1 adds five small fixes decided by Artem on 11.11. (`docs/dsl-v0.3.1-draft.md`): `forward` as a direction, `filter` before `do`, the entity budget as an engine cap instead of an L2 rule, a range that counts the path flown, bodies at `aim_point` that don't follow, and a seventh few-shot example (`firefly_lullaby`). **Frozen on 11.11.2026** (tag `dsl-v0.3.1`, spec `docs/spell-dsl-spec.md`): language, prompt and sampling don't change any more. **Then (06.–10.12.):** all study decisions O1–O13 settled (`experiments/decisions.md`); the corpus written by Artem (30 descriptions, `experiments/corpus/`), with checklists and reference programs drafted by Claude, reviewed by Artem and tried in the game; checklist scoring in `harness/checklist.py`. **Frozen with the tag `prereg-v1` on 10.12.2026**: plan, corpus, checklists, references. The first counted run (E1, E1-rerun, E2, E3) was started by Artem the night of 10.12.
- **Packaged game:** a full cook works since 08.11. (C-36). The latest package holds the frozen v0.3.1 with the FF1 logging (11.11., `-SkipCook`; spell data checked against the repository; training test with 0 failures in the package). Not played yet. `package-game.ps1` writes to `Packaged/` in the repository since 11.11.; earlier packages went to a folder outside it.
- **Git:** everything on `main`. Remote `origin` is `github.com/ArtART241/AbilityLab`, pushed up to v0.3.1 (11.11.). Each finished, working iteration or DSL version gets a tag; so far `iteration-2`, `iteration-3`, `iteration-4` and the freeze `dsl-v0.3.1`, all pushed.
- **Not started:**
  - LaTeX thesis repo (the supervisor's template isn't cloned yet; it's meant to go in a private GitHub repo).
  - Thesis text, and an AI usage log (`ai-usage-log.md`, planned "from day 1" in the roadmap, doesn't exist yet).
  - E4 (hosted models; API access is Artem's to-do). E5 ran on 12.12. (00:12–04:19, 270 spells, nothing failed; first look in `experiments/decisions.md`, thesis notes; T5 read by its aim, O22). The analysis script (`python -m harness.analysis`) covers E1–E3 and E5 (H5, T1, T2, T3, T5; practical judged at cap 60, O23 open); E4 rows and T4 are still to add.
  - Artem's literature from Praxisprojekt V/VI (he'll share it).

## Iteration 3: v0.3 in the game

Started 08.11.2026 (Artem): implement v0.3 end-to-end and try it in the game. Tag `iteration-3` once it works when played. One reviewable step at a time, each with its own commit. The source for every step is `docs/dsl-v0.3-draft.md` and the prototype in `drafts/dsl-v0.3/`.

| # | Step | Where | Done when |
|---|---|---|---|
| 1 | Language core: `vocab.py` to v0.3, generators for schema, prompt doc and compact grammar, prompt and trimmed few-shot examples, `export_game` also writes the grammar | `harness/dsl/`, `prompts/` | Generated files match the prototype's; a short model run gives the prototype's results |
| 2 | Python validator: capping, L2 down to `no_effect` and `entity_budget`, canonical form, salvage, fixtures converted (valid ones from `examples.json`, invalid ones rewritten for the new rules), tests | `harness/dsl/`, `data/fixtures/`, `harness/tests/` | `pytest` passes |
| 3 | C++ validator: the same rules (mostly deleting), capping, parity file | `SpellValidator*.cpp` | `AbilityLab.Spell.Validator.Parity` passes |
| 4 | Game sends the grammar instead of the schema | `SpellLlmClient.cpp` | A spell is built in the game with compact output |
| 5 | Interpreter, structure: events as fields, targets by context, `area`, `burst`, inherited style, spawned bodies | `SpellInterpreter.cpp`, `SpellBody.cpp`, `SpellProjectile.cpp` | All fixtures can be cast with `Spell.Cast` |
| 6 | Interpreter, engine rules: caster in `area`/`occupants` by effect, `destroy`/`kill`/`teleport` only on what they fit | same | Checked on fixtures written for it |
| 7 | Interpreter, new words: anchor `nearest`, projectile `radius`, zones that follow, filter on `on_enter`, `look` as debug shapes, `rooted`, `invisible`, `poisoned`, new elements | same, `SpellComponents.cpp` | Artem's Elden Ring spells can be cast |
| 8 | Something that attacks the player, tagged `Attack`, for `sorcery6` and `sorcery8` | new actor | The portal and the dark orb can be tried |
| 9 | Package, play, CHANGELOG and spec, tag | | Artem has played it |

**Progress:** steps 1–8 done (08.11.). The harness builds the same schema, grammar and prompt as the prototype, byte for byte; its validator gives the same verdict as the prototype's on the trial outputs (318 Python tests pass); the C++ validator matches it on all 4474 parity texts, capping included. The game sends the grammar without whitespace and interprets all of v0.3. The 11 Elden Ring-style spells are fixtures (`elden_*`); all fixtures cast in `-SpellSmokeTest`, and all 1996 accepted parity programs cast in `-SpellSmokeCorpus` without a crash. `Spell.Attacker` (console) or `-SpellAttacker` places a turret whose shots are tagged `Attack`; with it, the portal and the dark orb work. **Step 9 started (08.11.):** packaged with `-SkipCook` (23 minutes, nearly all compiling); its spell data matches the repository. Forge test with Gemma 4 12B, game without graphics: 12 of 12 valid, compact output, 1.9–3.3 s per spell with the prompt cached. Artem played it on 08.11. and called Iteration 3 a success; CHANGELOG, spec header and the tag `iteration-3` followed. 

## Iteration 4: training ground, effects and DSL v0.3.1 (08.–11.11.2026, tag `iteration-4`)

- **Training ground (done):** `USpellTrainingSubsystem` builds a 40 × 40 m platform 40 m above the PlayerStart, from code. **T** takes the player there and back, **R** resets it (targets return, spell leftovers and the player's states are cleared); neither works while typing at the altar. Targets (`ASpellTrainingTarget`, colored blocks with their health shown): 2 shooters that fire an `Attack` shot at the player every 2 s and vanish at 0 health, 2 dummies, a hurt ally, movable boxes, destructible and flammable crates, a metal pillar. Not built in the other headless tests; `-SpellTrainingTest` checks it (0 failures on 08.11.). The player has 100 health (`USpellHealthComponent`, added by `USpellLabSubsystem`; HUD bar bottom left, red flash on hits; refills at 0 and on R).
- **Camera (done):** over the shoulder (spring arm socket offset 0/70/50), set at runtime by `USpellLabSubsystem`; not in the smoke tests.
- **Effects (first pass done 08.11.):** `SpellFx.cpp` picks systems from Epic's free Niagara Examples Pack (`Content/NiagaraExamples`, added by Artem through the editor's Fab panel; **not in git**, see `.gitignore`) by element, body type and shape, and sets their colors and sizes; `look` only matters for `column` so far (C-40). Hooked into projectiles, hits, `area`, rays, bursts, zones, barriers, orbs, states, heal, teleport and vanishing targets. Debug drawing is off by default: `spell.DebugDraw 1`; `spell.Fx 0` turns effects off. The pack's effect folders are listed for cooking in `DefaultGame.ini`; packaged with a full cook on 08.11. (7 minutes), the training test passes in the package. **Not looked at yet:** headless tests only show that nothing crashes and every system loads.

- **Play test 08.11. (C-40):** barriers didn't block attack shots and the player had no health, both fixed the same day; the training test now checks that shots hurt the player and that a wall stops them. Still open, in this order: `on_near` fires once per body (change it only after asking Artem); effects ignore `look`, so everything looks like an orb, and walls and zones are glowing outlines; then prompt work for the model's slips.
- **Build time:** changing `SpellComponents.h` recompiled most of the module, 30 minutes on 08.11.; changing `SpellBody.h` took 31 minutes on 11.11., `SpellValidator.h` 6 minutes. Avoid header changes where a .cpp will do.

Good pieces for Artem to write himself (C++, small): step 4, step 8, and one of the new states in step 7.

## The in-game flow

Player's text → local LLM → validator → inventory → interpreter. Choices made for it: `CAVEATS.md` C-35.

**On the UE side** (`AbilityLab/Source/AbilityLab/Spells/`):
- `SpellForgeSubsystem` connects everything: altar, HUD, keys 1–5, the frame cap, and the test modes `-SpellForgeTest` and `-SpellUiTest`. For FF1 it writes one row per spell to `Saved/SpellMeasurements.csv` (model, timings, verdict, frame cap, frame times from `SpellFrameStats`); `scripts/log-gpu.ps1` logs the GPU and the RAM next to it.
- `SpellLlmClient`: asynchronous HTTP to llama-server, streaming, constrained decoding. Address: `-SpellLlmUrl=`, default `http://127.0.0.1:8080`.
- `SpellValidator*`, `SpellJson`: L0–L3 in C++, a port of `harness/dsl` that reads the generated schema. **Any rule change has to go into both** (C-33). `SpellJson` exists because `FJsonObject` keys are case-insensitive.
- `SpellInventory`: five slots; a new spell takes the oldest's slot. `SpellAltar`, `SSpellHud` (plain Slate).
- `SpellInterpreter`: `CastNamed` runs a program that has passed the validator, `CastFixture` loads one from `data/fixtures/valid/`. It walks the JSON directly because the language can still change. It doesn't do everything a valid program can say (C-34).
- `SpellProjectile`, `SpellBody` (with `USpellTriggerComponent`, which also counts live bodies for the cap), `SpellComponents` (states, carry, health), `SpellLabSubsystem` (aim dot, camera, `-SpellSmokeTest`, `-SpellSmokeCorpus`), `SpellTraining` (training ground, `-SpellTrainingTest`), `SpellAttacker`, `SpellFx`.
- `Content/SpellData/` holds schema, prompt and sampling, written by `harness.export_game` and staged as loose files. Don't edit them by hand.
- Effects from the Niagara Examples Pack; debug drawing with `spell.DebugDraw 1`.

**On the model side:**
- Prompt: `harness/prompt.py` builds it; the game reads the same messages from `runtime.json`. System message = `prompts/system.md` + `prompts/vocab_doc.md`; then each entry of `prompts/fewshot.json` as a user message with its fixture as compact JSON in an assistant message; the player's text comes last. The prefix must stay byte-identical for the prompt cache.
- Request: `harness/backends/llama_server.py`: `POST /v1/chat/completions`, `stream: true`, `cache_prompt: true`, `chat_template_kwargs: {enable_thinking: false}`, and for constrained decoding `grammar: <schema/spell.gbnf>`, our grammar without whitespace (the game sends the same). The schema is only for validation. Hosted models go through `harness/backends/openai_api.py` (C-42).
- Server settings: `--n-gpu-layers 99 --ctx-size 8192 --parallel 1 --jinja --reasoning off --host 127.0.0.1 --port 8080`. **`--reasoning off` is essential** unless a run asks for thinking on purpose (C-31). The prompt is about 3,150–3,300 tokens, depending on the model's tokenizer.
- Constrained validity with v0.3.1 (11.11., 105 calls per model): 97–100 % on all five models, 1.8–4.0 s median per spell without the game; details in `docs/dsl-v0.3.1-draft.md` and `docs/findings/qwen3.5-and-thinking.md`. Validity no longer tells models apart (C-43). With v0.2 it was 33–78 % (comparison document).
- VRAM: the editor uses about 3 GB; Gemma 3 about 3 GB, Qwen3.5-9B about 6.4 GB, Gemma 4 12B about 7.5 GB, on a 12 GB card. The GPU also has to render the game: 12B next to the packaged game in 1280×720 peaked at 11.9 of 12.3 GB, with system RAM exhausted too (C-37).
- The game doesn't care which model is loaded. Switch with `start-llama-server.ps1 -Model <file>`.

## The development machine

**Hardware:** GTX 1060 6 GB since 12.12. (the borrowed RTX 3060 12 GB, on which every counted run ran, went back that day; the test system is in `experiments/system.md`), 16 GB RAM, Ryzen 5 3600, Windows 11. Gemma 4 12B doesn't fit on the 1060 next to the game, and no time or frame figure measured on it is comparable with the study's; the GPU-bound measurements are finished. The project sits on a slow, old HDD; the system SSD has little room, so models, caches and builds go on the project drive.

**Building C++:** the editor must be closed. Don't use Live Coding (Artem rejected it after a 12-minute stall).
```powershell
# from the repository root; the engine path is the Epic Games Launcher's default
& "C:\Program Files\Epic Games\UE_5.8\Engine\Build\BatchFiles\Build.bat" AbilityLabEditor Win64 Development "-Project=$PWD\AbilityLab\AbilityLab.uproject" -WaitMutex
```
- Takes 15–90 s for changed files, up to about 11 minutes for the whole module. The first build after a commit is slower (C-24). Run it in the background.
- "Unable to build while Live Coding is active" means the editor or `LiveCodingConsole` is still running.
- If Unreal hangs at "0% Initializing", orphaned `cl`/IncrediBuild processes may hold the build lock in `%TEMP%`.

**Packaging:** `scripts/package-game.ps1`, editor closed. `-SkipCook` when only C++ or `Content/SpellData` changed: about 1.5 minutes plus any compiling. Stalls, hangs and their fixes: C-36.

**Build settings outside the repo:**
- `%APPDATA%\Unreal Engine\UnrealBuildTool\BuildConfiguration.xml`: XGE off, at most 4 parallel actions, memory limit per action, the UBA cache on the project drive. Without this, builds exhaust the RAM and the pagefile fills up the system drive.
- The user environment variable `UE-LocalDataCachePath` puts the derived data cache on the project drive too.
- Still open for Artem: capping or moving the pagefile, a system setting.

**Testing without the editor:** commands in `README.md`, what each test shows in C-23. Results go to `AbilityLab/Saved/Logs/AbilityLab.log`, in a packaged build to `AbilityLab/Saved/Logs/` next to the exe; `-log=<name>` didn't produce a separate file here. To read the test results with `PASS`/`FAIL`, close the game first: the log is rewritten on every start.

**Unreal MCP** (`.mcp.json`, port 8022, auto-start in the editor preferences):
- Only available if the editor is already open when the session starts; otherwise a session restart is needed.
- It can read and change actors and assets, start and stop Play, and read logs. **It can't run console commands.**
- Save with `AssetTools.save_assets([])`; `SceneTools.save_actor` failed on external actors. Set Blueprint defaults on the `Default__..._C` object.
- Avoid `CaptureViewport`: it returns a large base64 image.
- Skills: `unreal-engine-skills-for-claude-code:unreal-mcp`.

**llama-server:** where PowerShell scripts can't run (execution policy), start `third_party\llama.cpp\b11669\llama-server.exe` directly with the settings above.

**Models** (`models/`, not in git; `download-models.ps1` and `model-hashes.tsv` are there too):

| File | Source |
|---|---|
| `gemma-3-4b-it-Q4_K_M.gguf` | `ggml-org/gemma-3-4b-it-GGUF` |
| `NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf` | `nvidia/NVIDIA-Nemotron-3-Nano-4B-GGUF` |
| `gemma-4-E4B_q4_0-it.gguf` | `google/gemma-4-E4B-it-qat-q4_0-gguf` |
| `gemma-4-12b-it-qat-q4_0.gguf` | `google/gemma-4-12B-it-qat-q4_0-gguf` |
| `Qwen3.5-9B-Q4_K_M.gguf` | `unsloth/Qwen3.5-9B-GGUF`, revision `3885219b` (added 11.11.; Qwen publishes no GGUF of its own) |

**Run logs:** `runs/` is not in git, but the findings documents' numbers come from it, so don't delete it. `20261104-19*` are logs with thinking on and aren't comparable (C-31); `*-thinking.jsonl` are runs with thinking on purpose; `*.partial.jsonl` is an aborted run.
- `python -m harness.reevaluate runs/<log>`: re-evaluates a log with the current rules, no model needed.
- `python scripts/compare_runs.py "20261105*"`, `scripts/compare_runs_details.py`: comparisons.
- `scripts/run_models.ps1`: runs the dev set on several models.

**The test level** (`/Game/ThirdPerson/Lvl_ThirdPerson`): combat dummy (`Creature`, `Enemy`), boxes (`Movable`, `Destructible`), player (`Ally`, on the character Blueprint).

## Working with Artem

- **Small, reviewable steps**, one at a time. He wants to understand and be able to defend every decision, so explain what and why as you go.
- **No silent design decisions.** Pick the simplest option, mark it `DECISION` in code, and report it.
- **He wants to learn the UE code.** Offer small pieces for him to write, with you as teacher and reviewer (he did the `occupants` fix that way). He knows OOP well; his C++ is about 1.5 years old.
- **Keep `CAVEATS.md` current:** new limitations go in, resolved ones move to "Resolved" with date and outcome.
- **Be honest about data.** Development runs aren't measurements. Say what wasn't tested, and check numbers against the data before stating them. Several of my predictions turned out wrong, and the findings documents record that.
- **Protect C:** large files and caches go on F:.
- **Git:** commit when he asks or has said to commit regularly for a task; push only when Artem asks; the remote is `origin` on GitHub.
