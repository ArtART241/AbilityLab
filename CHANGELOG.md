# Changelog

What changed in the DSL and the prototype per iteration, and why. Feeds the thesis (Design Science build–evaluate cycles). Open points: `CAVEATS.md`. Spec: `spell-dsl-v0-handover.md`.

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
- **Packaging needed two fixes for this machine:** IncrediBuild and a `GameFeatureData` rule (`CAVEATS.md` C-36).
- **`FJsonObject` keys are case-insensitive,** so it can't check a program: `{"Name": ...}` would pass as `name`. Hence the validator's own small JSON tree.
- **Running what models write shows gaps** between what L2 allows and what the interpreter does (`CAVEATS.md` C-34).
