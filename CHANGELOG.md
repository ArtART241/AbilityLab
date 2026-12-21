# Changelog

What changed in the DSL and the prototype per iteration, and why. Feeds the thesis (Design Science build–evaluate cycles). Open points: `CAVEATS.md`. Spec: `docs/spell-dsl-spec.md`.

## Iteration 0: text to program, without Unreal (until 04.11.2026)

**Goal:** iterate on the DSL with a text → program pipeline against `llama-server`, with validation and logging.

### Built
- `vocab.py` as the single source of the language; the JSON Schema (unrolled to depth 2, no recursive references) and the prompt's vocabulary doc are generated from it.
- Validator with levels L0 parse, L1 schema, L2 semantic (12 rules), L3 salvage; 17 valid and 28 invalid fixtures.
- Canonical form and metrics: exact match, identity rate, tree edit distance, Jaccard.
- Fixed prompt (system rules, vocabulary doc, 4 few-shot examples) and `run.py`, which logs one JSONL line per call. `reevaluate.py` evaluates a log again without the model.

### Changes to the DSL, and why
| Change | Why |
|---|---|
| `target` required on every effect | One way to say it instead of event-dependent defaults |
| Placement is one `at` on the body (anchor + offset); `spawn` has none | A reference on `spawn` can't work for the cast spell, which has no `spawn` |
| `style.element` affects gameplay | It's the default damage element and feeds the interaction rules |
| Projectile `lifetime` up to 180 | Lumos Maxima needs it |
| `name` length is a hint | Can't be enforced by the grammar, and the examples are one word |
| Formation has one parameter per kind; `orbit` has no radius | A shared "spacing/radius" was vague; `formation.radius` is the clearer name |
| `teleport` uses `target` instead of `who` | `who` was just a target; filters then work as everywhere else |
| `nearest` has a `range` | The spec named a range but had no field for it |
| Optional parameters have defaults; empty lists are left out | One way to say "none"; "left out" and "written out" compare as equal |
| `max_range` defaults to 100 | Four examples set neither `max_range` nor `lifetime` |
| `occupants` = Pawns plus actors with at least one tag | Written by Artem: the overlap query also found the floor and the spell's own projectile |
| `formation: single` allowed with `count` 1 | Harmless, and models write it (found in the first run) |

### Decisions about the evaluation
- **Comparison modes:** every run logs full, `strip_presentation` and masked forms; `strip_presentation` is the main identity measure for H2.
- **Fence policy:** `reject` or `strip`, a parameter next to the decoding mode, applied after generation. 35 of 36 free outputs were fenced.
- **L3:** "fill missing optional parameters" isn't a repair because it changes no verdict; dropping empty optional lists was added.

### Learned from the first run (Gemma 3 4B, development data)
Details: `docs/findings/iteration-0-first-run.md`.
- Constrained reaches L0 100 %, L1 97 %, L2 69 %. Free with the fence stripped reaches 94 %, 36 %, 36 %. Latency is about the same.
- The same seed gives the same program in both modes while free stays valid.
- Salvage gains nothing beyond removing the fence.
- Few-shot examples ended the long decimal numbers. Composition (`spawn`) and large parts of the vocabulary hardly get used.

### First comparison of four models (05.11.2026, development data)
Details: `docs/findings/iteration-0-model-comparison.md`.
- Constrained L2: Gemma 3 4B 75 %, Nemotron 3 Nano 4B 33 %, Gemma 4 E4B 58 %, Gemma 4 12B 78 %. The constraint improved validity on every model.
- Several first-run conclusions turned out to be Gemma 3 habits: the fence, no latency cost for the grammar, identical programs for the same seed, salvage gaining nothing.
- Hidden reasoning must be off (`--reasoning off`), and it's now logged.

## Alongside: UE spell lab (ahead of the original plan)
Interprets all 17 fixtures in Unreal with debug drawing, with keys and a headless smoke test. Interpretations of what the spec leaves to the engine: `CAVEATS.md` C-22.

## Iteration 2: from words to a spell, inside the game (05.11.2026)

**Goal:** try the whole idea next to a running game, also outside the editor: walk to an altar, click it, describe a spell, keep playing while the model builds it, cast it from one of five slots.

### Built
- **Validator L0–L3 in C++** (`SpellJson`, `SpellValidator*`), a port of `harness/dsl` that reads the generated schema. Same rule ids and paths as Python, checked on 2060 texts: every raw output in `runs/`, seeded damage to the fixtures, JSON edge cases.
- **`harness.export_game`** writes the schema, prompt and sampling into `Content/SpellData`, staged as loose files, so the game asks the model what the experiments ask. The prompt hash is the same, and so is the token count (2881 for `dev_heal`).
- **`SpellLlmClient`** (asynchronous HTTP, streaming, constrained decoding), **`SpellInventory`** (five slots, the oldest is replaced), **`SpellAltar`**, **`SSpellHud`**, and **`SpellForgeSubsystem`**, which connects them.
- **Keys:** 1–5 cast the slots. The 17 fixture keys are gone; `Spell.Cast <fixture>` remains in the editor.
- **Packaging:** `scripts/package-game.ps1`.

Choices made for the prototype: `CAVEATS.md` C-35.

### Changes to the validator, and why
| Change | Why |
|---|---|
| `NaN`, `Infinity` and `-Infinity` fail L0 in Python too | Python's JSON parser accepts them and they pass every range check. They aren't JSON and shouldn't reach physics. No logged output contained one, so no result changes |

### Learned
- **The game's frame rate decides how long a spell takes:** 77 s uncapped, 12 s at 60 fps, 6 s at 30 fps, in one run each, while the frame rate held. That's why the game is now capped at 60, from code, because an ini setting gets overwritten at startup (`CAVEATS.md` C-32). Worth measuring on purpose for FF1.
- **Played by hand, Gemma 3 4B fizzled on 6 of 7 spells,** against 75 % valid on the dev set. Gemma 4 12B made 12 of 12 simpler descriptions valid, at the limit of VRAM (`CAVEATS.md` C-37).
- **Packaging needed two fixes on the development machine:** IncrediBuild and a `GameFeatureData` rule (`CAVEATS.md` C-36).
- **`FJsonObject` keys are case-insensitive,** so it can't check a program: `{"Name": ...}` would pass as `name`. Hence the validator's own small JSON tree.
- **Running what models write shows gaps** between what L2 allows and what the interpreter does (`CAVEATS.md` C-34).

## Iteration 3: DSL v0.3, in the harness and the game (07.–08.11.2026)

**Goal:** a DSL structure that makes most mistakes impossible to write, a larger vocabulary, and the whole of it working in the game. Design, decisions and trials: `docs/dsl-v0.3-draft.md`. Background: `docs/findings/dsl-comparison-drake-dong.md`, `docs/findings/elden-ring-vocabulary-breakdown.md`.

### Changes to the DSL, and why
| Change | Why |
|---|---|
| Events are fields of the body (`on_hit`, `on_every {interval, do}`, ...), one of each per body | Only the events that can fire on a body can be written there |
| Targets depend on where they're written; `area` next to `occupants` | `subject` only where there is one, `occupants` only on zones and bursts: 10 of 12 v0.2 L2 rules move into the schema or the engine, so constrained decoding guarantees them |
| `burst` is its own body; `self`, `ray` have their event required | One instant hit in a shape; nothing that can do nothing |
| Spawned bodies have no name or style | No program gave a sub-spell its own element (decision 7) |
| No explicit defaults; `tags`/`states` mean "any of"; `light` on the body; projectile fields on the body | One way to say each thing; models read `tags_all` as "any of" |
| Numbers are free within ranges, **capped** to the limits instead of rejected | Artem (decision 6); capping is reported, since it hides nonsense numbers |
| `area`/`occupants` include the caster only for `damage`, `heal`, `remove_state` | Artem (decision 8): explosions hurt you, pushes and states spare you |
| `destroy`, `kill`, `teleport` ignore what doesn't fit | The engine's job instead of a required filter (decision 5) |
| New words: `look`, tag `Attack`, anchor `nearest`, projectile `radius`, zones that follow, filter on `on_enter`, `pierce` to 20, `offset` to ±50, elements `dark`, `earth`, `poison`, `wind`, states `rooted`, `invisible`, `poisoned` | Artem's Elden Ring-style spells and what people typed |
| Depth stays 2 | Artem: complicated spells are the point; if small models fail at it, that's a result |

### Changes to how models are asked
- **A grammar without whitespace** (`grammar_gen.py`, sent instead of the schema): a third to half less time per spell on the models that indent (decision 11).
- **Six few-shot examples, `look` in two of them** (decision 10). Without examples, small models lose depth 2 and programs get twice as long; with `look` in all six, models copied it into almost every spell.

### Built
- Harness: `vocab.py` holds words and numbers only; `schema_gen.py` the structure; the prompt's language section is a template filled from `vocab.py`; validator with capping and two L2 rules (`no_effect`, `entity_budget`); 19 invalid fixtures; 30 valid ones including Artem's 11 Elden Ring-style spells. Byte-identical to the prototype's schema, grammar and prompt.
- C++: validator port (4474 parity texts, 0 differences), the game sends the grammar, the interpreter speaks v0.3, the new words, and `Spell.Attacker`, a turret whose shots are tagged `Attack`.

### Learned (development data)
- **Constrained validity on the dev set rose from 75 % (Gemma 3 4B, v0.2) to 36 of 36 on all four models,** largely by construction. Validity stops telling models apart; fidelity has to.
- **Few-shot examples decide which words get used.** New structure that appears only in the prompt text is rarely used.
- **12B in the packaged game: 12 of 12 valid, 1.9–3.3 s per spell** (forge test, no graphics).
- **Played by Artem (08.11.):** spells work, but are hard to read with debug drawing and no enemy that attacks in the base level. Next: a training ground, then real effects.

## Iteration 4: training ground, effects and DSL v0.3.1 (08.–11.11.2026)

Closed 11.11. with DSL v0.3.1 (next section), tested headless and played by Artem. Tag `iteration-4`.

### Built
- Training ground (T to go there and back, R to reset), with shooters that attack the player, dummies, an ally, boxes, crates and a pillar. Over-the-shoulder camera.
- First pass of effects from Epic's Niagara Examples Pack (`SpellFx.cpp`).
- After the play test: barriers block the enemies' attack shots, and the player has health, a health bar and a hit flash.

### Learned (development data)
- **Play test 08.11. (Artem, 31 descriptions, Gemma 4 12B):** by my reading, 16 matched the description, 12 partly, 2 were wrong, and 1 was rejected by the entity budget. The disappointment came mostly from the engine, not the model. Correct wall spells didn't block attacks (wrong collision channel), the player couldn't be hit, and every body looked like the same orb because effects ignore `look`. Details: `CAVEATS.md` C-40.

### DSL v0.3.1: five small fixes before the freeze (11.11.2026)

**Goal:** remove places where the language or the engine pushed a model into a wrong spell, without adding concepts. Found in a review of the v0.3 trial logs and the play tests; proposal, Artem's decisions and results: `docs/dsl-v0.3.1-draft.md`.

#### Changes to the DSL and the engine, and why
| Change | Why |
|---|---|
| `forward` can be written as a body's `direction`; the canonical form drops it | Under the grammar, a model that started writing `direction` could only finish with `up` or `down`: 27 of 34 directions in the trial logs were `up` |
| `on_near` and `on_enter` write `filter` before `do`; rays and bursts their optional fields before their event | Our grammar writes keys in the schema's order. Models wrote the actions first and then put the filter on an effect, so the trigger fired for anything |
| `entity_budget` is no longer an L2 rule: the engine caps live bodies per caster at 32, and both validators report the potential body count | The rule counted every body ever created, against a limit meant for live bodies: 35 of 37 rejections in the trial logs, and both fizzles of the 08.11. play test |
| A projectile's `max_range` counts the path flown | An orbiting projectile without `lifetime` never ended, because a circle never leaves its start |
| Bodies at `aim_point` don't follow it; `follows_anchor` means "moves with the caster", and the canonical form drops it where it does nothing | A wall "where I'm aiming" slid along with the crosshair in 6 of 12 attempts |
| A seventh few-shot example, `firefly_lullaby` | Orbiting spells never came out right. Artem's condition: as far from the test spells as possible, so they test composing rather than recall. It circles the aim point, reacts to creatures and puts them to sleep |

#### Built
- Tests: a small GBNF matcher checks that the grammar can write every fixture, key order included. It showed that `elden_sorcery6` could never have been produced under the old order.
- The game logs the potential body count with every accepted spell, and a capped body with the reason.
- `-SpellSmokeCorpus` clears leftover bodies at half the budget, so later programs still get created.

#### Learned (development data)
- **First run through `harness.run`** (four models, constrained, 3 seeds, 35 descriptions): 97–100 % valid, 1.3–4.8 s median per spell. In the engine, all 2063 accepted parity programs cast without a crash, and the cap fired 14 times.
- **On the depth-2 set, where only v0.3.1 differs:** Gemma 3 4B wrote `up` 13 times before and never now; triggers with their own filter rose from 17 to 48 across the four models; filters stranded on an effect fell from 12 to 1. Validity and time didn't change.
- **The distant example transfers only partly:** Gemma 4 E4B and 12B now build the orbiting daggers as intended (3 of 3 each, before 0), with `Enemy` and `damage` instead of the example's creatures and sleep. No model uses the pattern on the swords or the Elden Ring orbit spells, and the small models don't use it at all.

## After Iteration 4: a fifth model, thinking, and the API baseline (11.11.2026)

### Built
- **Thinking as a run parameter:** `harness.run --thinking on` with `start-llama-server.ps1 -Reasoning on`. Every record logs what was asked, what the model did and its thinking. Under constrained decoding, the grammar allows free text up to the closing tag (`</think>` by default), then the spell.
- **The API baseline:** `harness.run --backend api` talks to any OpenAI-style chat completions API, with the key from an environment variable. Constrained sends the schema as structured output; APIs take no grammar. Tried only against llama-server's own endpoint so far (`CAVEATS.md` C-42).
- **Qwen3.5-9B** (Q4_K_M from unsloth) as a fifth model.

### Learned (development data)
Details: `docs/findings/qwen3.5-and-thinking.md`.
- **Qwen3.5-9B without thinking** is among the best of the five: 104 of 105 valid, the most triggers with their own filter, the orbiting daggers as intended, 2.8 s median, 6.4 GB of VRAM.
- **With thinking it got worse:** 8 of 69 harder spells were still thinking when the 4096-token limit ended the call, and the median rose to 12.5 s (longest 84 s).
- **A grammar that starts at the first token leaves no room for thinking:** the model wrote the spell inside its thinking. The grammar now allows the thinking first.

## DSL freeze (11.11.2026, tag `dsl-v0.3.1`)

The language, the prompt (seven few-shot examples) and the sampling settings are fixed for the experiments. Last changes before the freeze, decided by Artem: the prompt says that `on_near` fires once; `burst` stays; barriers keep `blocks: spells` and `zones` as a reported limitation. The spec was rewritten for v0.3.1 as `docs/spell-dsl-spec.md`. For FF1, the game now logs the model, timings and frame times per spell (`Saved/SpellMeasurements.csv`), and `scripts/log-gpu.ps1` logs the GPU.

## After the freeze: measurement tooling (12.11.2026)

Nothing here touches the language or the prompt.
- **Experiment plan** `experiments/plan.md`, a draft for Artem to decide.
- **`scripts/log-gpu.ps1` logs RAM too**, for FF1 as the exposé promises it: the system's RAM in use, and the working set, peak working set and private memory of llama-server and the game, in `<base>-ram.csv` next to `<base>-gpu.csv`. `-DurationSeconds` ends it without Ctrl+C. nvidia-smi's output now goes through a pipe, because its own file output lost the buffered lines when it was stopped.

## E5 in the game: the unattended run (11.12.2026)

No change to the language. For experiment E5 (FF1, `experiments/plan.md`):
- The game runs E5 by itself: `-SpellE5Out`, `-SpellE5Label`, `-SpellE5=<descriptions>`, repetitions, a pause, a warm-up and an idle baseline mode (`SpellForgeSubsystem`). Every frame's time goes to a file, one row per spell with its seed and timings to another, the settings the run really got to a third. Spells are built, not cast.
- The frame cap and the window come from the command line: `-SpellMaxFPS=`, `-SpellBorderless` (borderless fullscreen, VSync off; O8).
- The game's request can carry a seed (42 + repetition, as the harness).
- The "just before" frame figures never reach back past the previous spell's end (they showed the previous build when spells came back to back).
- `scripts/run-e5.ps1` runs it all, with baselines, a warm-up call to the server and `log-gpu.ps1`, which now also logs shared GPU memory per process (O10); `start-llama-server.ps1` loads without mmap (O9). `harness/e5.py` drew the 10 descriptions and checks a run's files.
- 12.12.: the run itself (270 spells, nothing failed) and its analysis: `harness/e5.py` reads a run (`load_run`), `harness/analysis.py` reports times per model, frame cap and level against E1, the speed and the frames while building, the baselines, the memory on the card, the thresholds T1, T2, T3 and T5 (practical judged at cap 60, O23) and hypothesis H5 within Holm's family; `experiments/results/e5.csv`.

## The API baseline against a real provider (15.12.2026)

No change to the language or the prompt. For experiment E4 (`experiments/decisions.md`, Decided 15.12.):
- `harness/backends/openai_api.py` takes the key from the git-ignored `.env` at the top when the environment variable isn't set; never logged.
- Extra request fields (`--api-request` in `harness.run`, `request` per hosted model in `matrix.json`) go into every request as they are: on OpenRouter the reasoning effort and the provider. The log records them as `api_request`.
- Each record gets `api`: the provider that served the call, the model name it reports, the generation id, the cost in US dollars, and how often it waited.
- A 429 or 5xx before the answer starts is waited out (10, 30, 60, 120, 180 s), so a rate limit doesn't use up the runner's retries in seconds; the measured time starts with the attempt that answered.
- E4 in `experiments/matrix.json` filled in: OpenRouter, the dated model names, the key `OPENROUTER_E4`, reasoning `low`, one provider each, and `max_tokens` 4096 per hosted model (O24; `Cell.sampling` reads it).
- Tried 15.12. on OpenRouter: the stream (comment lines, reasoning summaries in `delta.reasoning`, usage in the last chunk) fits the parser as it was. Learned: GPT-6.2 Sol takes no temperature or top_p; both E4 models always reason (`low` is the lowest); Google AI Studio was rate-limited and Vertex wasn't; with the schema as structured output, OpenAI counts about 10,500 more prompt tokens.

## E4 run and its analysis (16.12.2026)

No change to the language or the prompt.
- The run: 600 calls through OpenRouter, none failed (`experiments/decisions.md`, To do). OpenRouter's record of every call is kept in `experiments/runs/E4/openrouter/`, a subfolder, because the analysis reads every `E*/*.jsonl` in a run folder as answers.
- `harness/analysis.py`: the hosted models' names; their fit per level as the reference for T4; T4 per local model and level (E1 constrained against 80 % of both hosted models' fit together, compared exactly with fractions, the stricter reading against the better one next to it); T4 in the "practical?" verdict, which now says "practical" instead of "practical so far". `experiments/results/` regenerated: the E4 cells are new, nothing else changed.

## Overlap check of the corpus (17.12.2026)

No change to the language or the prompt.
- `harness/overlap.py` (`python -m harness.overlap`): every corpus description against the few-shot examples, the dev set and the depth-2 set, by content-word overlap and letter trigrams; writes `experiments/results/overlap.md`. The verdict on the close pairs is read by hand and recorded in `experiments/decisions.md` (17.12.).
- Found on the way: at L1 the validator reports one issue per `oneOf`, so the failure counts are a lower bound (`decisions.md`, failure statistics).
- `harness/every_issue.py`: every L1 issue of a program, once per rule and place, without touching the frozen validator (Artem's option b); the analysis's failure counts use it. Only those counts changed in `experiments/results/report.md`.

## The measurement runs in the repository (19.12.2026)

No change to the language or the prompt.
- `experiments/runs/` is versioned: the raw logs of E1–E5, the runner's log and status, and the GPU and memory logs. The analysis can now be redone from a fresh clone.
- Left out: the smoke tests and E5's dry run. They aren't measurements, and the dry run's hardware snapshot lists local processes.

## Cleanup before publication (22.12.2026)

No change to the language, the prompt, the corpus, the runs or the results.
- **Epic's assets are no longer in the repository** (Third Person template and mannequins). `README.md` says how to add them from Unreal.
- `README.md` rewritten for readers from outside, with setup, results, layout and the use of AI.
- Removed: `docs/handover.md`, the notes for development sessions (what is still needed is in `README.md`), and `docs/findings/vfx-sources.md`, a list of effect packs.
- `CAVEATS.md`: every open point is closed, either as resolved or as a known limitation.
