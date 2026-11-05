# Spell DSL with local language models

Prototype and measurement harness for the bachelor thesis *KI-native Videospiele mittels einer domänenspezifischen Sprache und lokal ausgeführter Sprachmodelle* (IU Internationale Hochschule, 2026). A small local language model translates a player's description of a spell into a program in a JSON-based DSL; the program is validated before the game runs it.

Status: **Spell DSL v0.2**, Iteration 0 done: vocabulary, schema, validator L0–L3, model harness, and a first spell lab in Unreal. No measurements yet.

| Document | Content |
|---|---|
| `spell-dsl-v0-handover.md` | The spec of the language |
| `CHANGELOG.md` | What changed per iteration, and why |
| `docs/handover.md` | State of the project, working on this machine |
| `CAVEATS.md` | Known limitations and open points |
| `docs/findings/` | Observations from model runs: the first run, and a first comparison of four models |

## Layout

| Path | Content |
|---|---|
| `harness/dsl/vocab.py` | The Spell DSL vocabulary, the single source for schema and validator |
| `harness/dsl/schema_gen.py` | Generates `schema/spell.schema.json` (do not edit that file by hand) |
| `harness/dsl/validate.py`, `semantic.py` | Validator: L0 parse → L1 schema → L2 semantic rules |
| `harness/dsl/salvage.py`, `fence.py` | L3 salvage; the fence policy in front of L0 |
| `harness/dsl/canonical.py`, `metrics.py` | Canonical form and consistency metrics |
| `harness/run.py`, `reevaluate.py` | Run a model and log every call; evaluate a log again without the model |
| `prompts/`, `data/dev/` | The fixed prompt; development descriptions (not the evaluation corpus) |
| `data/fixtures/` | Valid and invalid programs shared by all validators; invalid ones are named `<level>__<rule>__<case>.json` |
| `scripts/start-llama-server.ps1` | Starts llama-server with the fixed settings |
| `AbilityLab/` | Unreal project; the interpreter is in `Source/AbilityLab/Spells/` |

## Setup (Windows, NVIDIA GPU)

Not versioned, placed locally:

- **llama.cpp** v0.7.0 (build b11669, commit 620d2225c), `llama-b11669-bin-win-cuda-13.4-x64.zip` + `cudart-llama-bin-win-cuda-13.4-x64.zip` from the [ggml-org releases](https://github.com/ggml-org/llama.cpp/releases/tag/b11669), extracted to `third_party/llama.cpp/b11669/`
- **Gemma 3 4B IT, Q4_K_M** (`gemma-3-4b-it-Q4_K_M.gguf`, SHA-256 `882e8d2d…a0863`) from [ggml-org/gemma-3-4b-it-GGUF](https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF) at revision `d0976223`, placed in `models/`. Licence: Gemma Terms of Use.
- **Further models** for comparison: see the table in `docs/handover.md`. Each has its own licence terms.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
```

## Usage

```powershell
.venv\Scripts\python.exe -m pytest harness/tests              # tests
.venv\Scripts\python.exe -m harness.dsl.schema_gen            # after editing vocab.py: regenerate the schema
.venv\Scripts\python.exe -m harness.dsl.docs_gen              # after editing vocab.py: regenerate the prompt's vocabulary doc
.venv\Scripts\python.exe -m harness.dsl.validate program.json # validate one program
```

### Running a model

```powershell
.\scripts\start-llama-server.ps1 -Model <file in models\>     # terminal 1: start the model server (port 8080)
.venv\Scripts\python.exe -m harness.run data/dev/descriptions.jsonl --mode both --reps 3   # terminal 2: writes runs/<run id>.jsonl
.venv\Scripts\python.exe -m harness.reevaluate runs/<run id>.jsonl                         # both fence policies, no model needed
```

`--mode`: `free`, `constrained` or `both`. `--fence`: `reject` (pure JSON only) or `strip` (one enclosing code fence is removed first). `runs/` is not versioned, so keep the logs a result is based on. The start script turns hidden reasoning off, as the study design requires; each log line records `reasoning_chars`, which must be 0.

Compare logs: `python scripts/compare_runs.py "20261105*"`. Run several models: `scripts/run_models.ps1`.

### Spell lab in Unreal

Open `AbilityLab/AbilityLab.uproject`, press Play, and cast with the keys (they are listed on screen) or with the console command `Spell.Cast <fixture>`. Headless check of all fixtures: see `CAVEATS.md` C-23.
