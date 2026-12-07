# Spell DSL with local language models

Prototype and measurement harness for the bachelor thesis *KI-native Videospiele mittels einer domänenspezifischen Sprache und lokal ausgeführter Sprachmodelle* (IU Internationale Hochschule, 2026). A small local language model translates a player's description of a spell into a program in a JSON-based DSL; the program is validated before the game runs it.

Status: **Spell DSL v0.3.1, Iteration 4** (tag `iteration-4`, 11.11.2026). Vocabulary, schema and grammar, validator L0–L3 in Python and C++, model harness, and a playable prototype in Unreal: describe a spell at the altar, a local model builds it while the game runs, cast it, and try it on a training ground with targets that shoot back. No measurements yet: every number so far is development data.

| Document | Content |
|---|---|
| `docs/spell-dsl-spec.md` | The specification of the language (v0.3.1) |
| `docs/dsl-v0.3-draft.md`, `docs/dsl-v0.3.1-draft.md` | Why v0.3 and v0.3.1 changed the language, Artem's decisions, and the trial runs |
| `CHANGELOG.md` | What changed per iteration, and why |
| `docs/handover.md` | State of the project, and how to build and test it on the development machine |
| `CAVEATS.md` | Known limitations and open points |
| `experiments/plan.md` | What the experiments test, with which models and settings, and how often (draft) |
| `experiments/decisions.md` | What of the plan is decided, what is open, and what is left to do |
| `experiments/matrix.json`, `harness/experiment.py` | The experiments as models × modes × temperatures, and the runner that works through them unattended: `plan`, `run` (resumes after a crash), `run --smoke`, `status` |
| `experiments/corpus/` | The evaluation corpus and how to write it |
| `scripts/run-experiments.ps1` | The overnight run in one command: checks, a smoke test, then E1, E1-rerun, E2, E3; keeps Windows awake; `-Status` afterwards |
| `docs/findings/` | Observations: the first run, four models compared, our DSL against Drake & Dong (2025), Elden Ring-style spells |

## Layout

| Path | Content |
|---|---|
| `harness/dsl/vocab.py` | The Spell DSL vocabulary, the single source for schema and validator |
| `harness/dsl/schema_gen.py`, `grammar_gen.py`, `docs_gen.py` | Generate the schema, the grammar for constrained decoding (`schema/spell.gbnf`, no whitespace) and the prompt's language section; don't edit those files by hand |
| `harness/dsl/validate.py`, `cap.py`, `semantic.py` | Validator: L0 parse → numbers capped to their range → L1 schema → L2 semantic rule |
| `harness/dsl/salvage.py`, `fence.py` | L3 salvage; the fence policy in front of L0 |
| `harness/dsl/canonical.py`, `metrics.py` | Canonical form and consistency metrics |
| `harness/run.py`, `reevaluate.py` | Run a model and log every call; evaluate a log again without the model |
| `prompts/`, `data/dev/` | The fixed prompt; development descriptions (not the evaluation corpus) |
| `data/fixtures/` | Valid and invalid programs shared by all validators; invalid ones are named `<level>__<rule>__<case>.json` |
| `data/validator_parity.jsonl` | Python's verdicts on about 4500 texts, which the C++ validator must match (`harness/parity_export.py`) |
| `harness/export_game.py` | Writes schema, grammar and prompt into `AbilityLab/Content/SpellData` for the game |
| `scripts/start-llama-server.ps1` | Starts llama-server with the fixed settings |
| `scripts/package-game.ps1` | Packages the game to run without the editor |
| `scripts/log-gpu.ps1` | Logs GPU memory, load, clock and power, and the RAM of the system, llama-server and the game, to CSV files while you play (FF1) |
| `AbilityLab/` | Unreal project; validator, interpreter and the in-game flow are in `Source/AbilityLab/Spells/` |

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
.venv\Scripts\python.exe -m harness.dsl.docs_gen              # after editing vocab.py or the template: regenerate the prompt's language section
.venv\Scripts\python.exe -m harness.dsl.grammar_gen           # after editing vocab.py or schema_gen.py: regenerate the grammar
.venv\Scripts\python.exe -m harness.export_game               # after editing vocab.py or the prompt: update the game's copies
.venv\Scripts\python.exe -m harness.parity_export             # after changing validator rules: new verdicts for the C++ test
.venv\Scripts\python.exe -m harness.dsl.validate program.json # validate one program
```

### Running a model

```powershell
.\scripts\start-llama-server.ps1 -Model <file in models\>     # terminal 1: start the model server (port 8080)
.venv\Scripts\python.exe -m harness.run data/dev/descriptions.jsonl --mode both --reps 3   # terminal 2: writes runs/<run id>.jsonl
.venv\Scripts\python.exe -m harness.reevaluate runs/<run id>.jsonl                         # both fence policies, no model needed
```

`--mode`: `free`, `constrained` (our grammar, sent instead of the schema) or `both`. `--thinking on` lets the model think first; start the server with `-Reasoning on` for it (off is the study's setting, `CAVEATS.md` C-31).

A hosted model as the baseline, through any OpenAI-style API (key in an environment variable, never logged; `CAVEATS.md` C-42):

```powershell
$env:OPENAI_API_KEY = "<your key>"
.venv\Scripts\python.exe -m harness.run data/dev/descriptions.jsonl --backend api --url https://api.openai.com/v1 --api-model <model snapshot> --reps 3
```
 `--fence`: `reject` (pure JSON only) or `strip` (one enclosing code fence is removed first). `runs/` is not versioned, so keep the logs a result is based on. The start script turns hidden reasoning off, as the study design requires; each log line records `reasoning_chars`, which must be 0.

Compare logs: `python scripts/compare_runs.py "20261105*"`. Run several models: `scripts/run_models.ps1`.

### Playing the prototype

1. Start the model server: `.\scripts\start-llama-server.ps1`, or with another model `.\scripts\start-llama-server.ps1 -Model gemma-4-12b-it-qat-q4_0.gguf`. The game uses what the server has loaded and needs no change. To switch, stop the server with Ctrl+C and start it again; the game can stay open.
2. Start the game: press Play in `AbilityLab/AbilityLab.uproject`, or run the packaged `AbilityLab.exe`.
3. Walk to the purple altar in front of you, look at it, and left-click.
4. Describe a spell, press Enter (Esc cancels). The game keeps running while the bar fills.
5. Cast with keys 1–5. There are five slots; when they're full, a new spell replaces the oldest.
6. **T** takes you to the training ground and back: shooters that attack you, dummies, an ally, boxes, crates. **R** resets it. You have 100 health, shown bottom left.

Spell effects come from Epic's free Niagara Examples Pack, which is not in git: add it to `AbilityLab/Content/NiagaraExamples` through the editor's Fab panel. `spell.Fx 0` turns effects off, `spell.DebugDraw 1` shows the debug shapes.

Whether a spell was valid, repaired or fizzled, and why, is in `Saved/Logs/AbilityLab.log` (lines with `[Forge]`). Each spell also adds a row to `Saved/SpellMeasurements.csv`: which model answered, how long it took, the verdict, the frame cap and window, and the frame times while it was built and just before. For VRAM, GPU load and RAM, run `.\scripts\log-gpu.ps1` next to the game; its files are stamped in local time, so they line up with the game's. The server is expected at `http://127.0.0.1:8080`; another address: `-SpellLlmUrl=<address>`. In the editor, `Spell.Cast <fixture>` in the console still casts a fixture.

### Packaging

With the editor closed: `.\scripts\package-game.ps1`. The result is `Packaged\Windows\AbilityLab.exe` in the repository (`-Output <folder>` puts it elsewhere; `-Engine <folder>` if UE 5.8 isn't in its default place). It only needs llama-server running next to it. The editor's Package Project runs the same command, so it isn't faster.

After changing only C++ or `Content/SpellData`, `-SkipCook` reuses the last cook and saves most of the time. Problems seen on the development machine: `CAVEATS.md` C-36.

### Tests in Unreal

Editor closed; `UnrealEditor-Cmd.exe` is in the engine's `Engine\Binaries\Win64`, and results go to `AbilityLab/Saved/Logs/AbilityLab.log`.

```powershell
# validator (including parity with Python), inventory, stream parsing
UnrealEditor-Cmd.exe AbilityLab\AbilityLab.uproject "-ExecCmds=Automation RunTests AbilityLab.Spell; Quit" -unattended -nullrhi -nosound -nosplash

# all from here on: add one of -SpellSmokeTest, -SpellSmokeCorpus, -SpellTrainingTest, -SpellForgeTest (needs the server)
UnrealEditor-Cmd.exe AbilityLab\AbilityLab.uproject /Game/ThirdPerson/Lvl_ThirdPerson -game -nullrhi -nosound -unattended -nosplash -SpellForgeTest

# the player's way, in a window, with screenshots in Saved/SpellUiTest (needs the server)
UnrealEditor.exe AbilityLab\AbilityLab.uproject /Game/ThirdPerson/Lvl_ThirdPerson -game -windowed -resx=1280 -resy=720 -nosound -unattended -nosplash -SpellUiTest
```

What each test does and doesn't show: `CAVEATS.md` C-23.
