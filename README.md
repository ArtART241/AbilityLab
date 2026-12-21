# AbilityLab

**Describe a spell in your own words, and a language model on your own machine builds it while the game runs.**

AbilityLab is the prototype and measurement harness of the bachelor thesis *KI-native Videospiele mittels einer domänenspezifischen Sprache und lokal ausgeführter Sprachmodelle* (IU Internationale Hochschule, 2026). A small local language model translates a player's description into a program in a JSON-based language, the Spell DSL. The program is validated, then an Unreal Engine game interprets it. No generated code is ever executed.

The project is complete as of December 2026: DSL v0.3.1 is frozen, and all five experiments (E1–E5) have been run and analysed.

## How it works

```
player's text → local LLM (llama.cpp) → JSON program → validator → inventory → interpreter in Unreal
                     ↑ grammar allows only valid Spell DSL
```

"Breathe a short cone of fire that sets everything in front of me ablaze." becomes:

```json
{
  "name": "Incendio",
  "style": { "element": "fire", "vfx": "sparks" },
  "body": {
    "type": "burst",
    "at": { "anchor": "wand_tip" },
    "shape": { "kind": "cone", "angle": 40, "length": 6 },
    "look": "cloud",
    "on_start": [
      { "effect": "damage", "target": { "select": "occupants" }, "amount": 15 },
      { "effect": "apply_state", "target": { "select": "occupants" }, "state": "burning", "duration": 5 }
    ]
  }
}
```

The full language is described in the [specification](docs/spell-dsl-spec.md).

## Results in short

Five local models with 4 to 12 billion parameters, 30 spell descriptions in three complexity levels, 10 repetitions each:

- **The grammar makes every program valid.** In the main experiment, 100 % of the programs were valid with constrained decoding, against 10–50 % without it.
- **Valid doesn't mean fitting.** With constrained decoding, 38–70 % of the programs did what the description asked for. Two hosted models reached 94 % and 96 %.
- **The frame cap decides the waiting time.** On an RTX 3060 shared with the game, a spell took a median of 3–6 s at a cap of 30 fps, and 13–30 s at 60 fps.

Every table and test is in the [report](experiments/results/report.md), and the raw logs are in [`experiments/runs/`](experiments/runs).

## Getting started

### Requirements

- Windows 10 or 11 with an NVIDIA GPU. The measurements ran on 12 GB of VRAM; the smallest model needs about 3 GB next to the game.
- Python 3.11
- Unreal Engine 5.8 and Visual Studio with the C++ workload, only for the game

The analysis needs only Python: no GPU, no model and no Unreal.

### Python

```powershell
git clone https://github.com/ArtART241/AbilityLab.git
cd AbilityLab
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest harness/tests
```

### Model server

1. Download [llama.cpp build b11669](https://github.com/ggml-org/llama.cpp/releases/tag/b11669) (`llama-b11669-bin-win-cuda-13.4-x64.zip` and `cudart-llama-bin-win-cuda-13.4-x64.zip`) and extract both to `third_party/llama.cpp/b11669/`.
2. Put at least one model into `models/`. Each has its own licence terms.

   | File | Source on Hugging Face |
   |---|---|
   | `gemma-3-4b-it-Q4_K_M.gguf` | `ggml-org/gemma-3-4b-it-GGUF`, revision `d0976223` |
   | `NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf` | `nvidia/NVIDIA-Nemotron-3-Nano-4B-GGUF` |
   | `gemma-4-E4B_q4_0-it.gguf` | `google/gemma-4-E4B-it-qat-q4_0-gguf` |
   | `gemma-4-12b-it-qat-q4_0.gguf` | `google/gemma-4-12B-it-qat-q4_0-gguf` |
   | `Qwen3.5-9B-Q4_K_M.gguf` | `unsloth/Qwen3.5-9B-GGUF`, revision `3885219b` |

   The SHA-256 of the file used is in every record of the runs E1–E3 (`model_sha256`).
3. Start the server:

   ```powershell
   .\scripts\start-llama-server.ps1 -Model gemma-3-4b-it-Q4_K_M.gguf
   ```

### Game

Epic's assets are not part of this repository, so the game needs three things added once:

1. **Template content:** in Unreal 5.8, create a new C++ project from the *Third Person* template. Copy everything in its `Content` folder into `AbilityLab/Content/`.
2. **Tag the player:** in `BP_ThirdPersonCharacter`, add the actor tag `Ally`, which healing spells look for.
3. **Effects (optional):** add Epic's free [Niagara Examples Pack](https://www.fab.com/listings/0e188eca-4e54-4fb2-a9ed-d8b8a565e600) through the editor's Fab panel, so that it ends up in `AbilityLab/Content/NiagaraExamples`.

Then open `AbilityLab/AbilityLab.uproject` and let it compile. The development level also held a dummy and a few boxes next to the start. They aren't needed, since the training ground is built from code.

To build the C++ from the command line, with the editor closed:

```powershell
& "C:\Program Files\Epic Games\UE_5.8\Engine\Build\BatchFiles\Build.bat" AbilityLabEditor Win64 Development "-Project=$PWD\AbilityLab\AbilityLab.uproject" -WaitMutex
```

## Usage

### Play

1. Start the model server (see above), then press Play in the editor.
2. Walk to the purple altar in front of you, look at it and left-click.
3. Describe a spell and press Enter (Esc cancels). The game keeps running while the bar fills.
4. Cast with keys **1–5**. When all five slots are full, a new spell replaces the oldest.
5. **T** takes you to the training ground and back: shooters, dummies, an ally, boxes and crates. **R** resets it.

The game uses whichever model the server has loaded. It expects the server at `http://127.0.0.1:8080`; use `-SpellLlmUrl=<address>` for another one. Useful console commands: `spell.Fx 0` turns effects off, `spell.DebugDraw 1` shows shapes, and `Spell.Cast <fixture>` casts a program from `data/fixtures/valid/`.

`.\scripts\package-game.ps1` packages the game into `Packaged/`, to run without the editor.

### Run a model without the game

```powershell
.venv\Scripts\python.exe -m harness.run data/dev/descriptions.jsonl --mode both --reps 3
.venv\Scripts\python.exe -m harness.dsl.validate program.json
```

`--mode` is `free`, `constrained` or `both`. Logs go to `runs/`, which is not versioned. Hosted models work through any OpenAI-style API with `--backend api`; see `harness.run --help`.

### Reproduce the analysis

```powershell
.venv\Scripts\python.exe -m harness.analysis
```

This reads the raw logs in `experiments/runs/` and rewrites `experiments/results/`. It takes about 10 minutes.

### Repeat the experiments

```powershell
.venv\Scripts\python.exe -m harness.experiment plan
.\scripts\run-experiments.ps1
.\scripts\run-e5.ps1
```

The first command lists what would run. The second runs E1, its rerun, E2 and E3. The third runs E5 in the packaged game. E4 uses hosted models and needs an API key in `.env`; the settings are in `experiments/matrix.json`.

## Repository layout

| Path | Content |
|---|---|
| `AbilityLab/` | Unreal project. The spell code is in `Source/AbilityLab/Spells/`, the rest of `Source/` is Epic's template |
| `harness/` | Python: the DSL and its validator (`dsl/`), model backends, experiment runner, analysis, tests |
| `schema/`, `prompts/` | Generated JSON Schema and grammar; the fixed prompt with its few-shot examples |
| `data/` | Development descriptions, valid and invalid example programs, texts that compare both validators |
| `experiments/` | Plan, decisions, corpus with checklists and reference programs, raw runs, results |
| `scripts/` | PowerShell scripts for the server, packaging, logging and the experiment runs |
| `docs/` | Language specification, reasons behind its versions, findings during development |
| `drafts/` | The prototype of DSL v0.3, kept as a record |

## Documentation

| Document | Content |
|---|---|
| [Language specification](docs/spell-dsl-spec.md) | The Spell DSL v0.3.1 |
| [Experiment plan](experiments/plan.md) | What was tested and how, frozen with the tag `prereg-v1` before the first counted run |
| [Decisions](experiments/decisions.md) | Every study decision with its date and reason, including those made after the runs |
| [Results](experiments/results/report.md) | All tables and hypothesis tests |
| [Test system](experiments/system.md) | Hardware, drivers and settings of the measurements |
| [Corpus](experiments/corpus/README.md) | How the 30 descriptions were written and checked |
| [Changelog](CHANGELOG.md) | What changed per iteration, and why |
| [Known limitations](CAVEATS.md) | What the prototype and the study don't cover |

## Development

`harness/dsl/vocab.py` is the single source of the language. The schema, the grammar, the prompt's language section and the game's copies are generated from it, so don't edit those by hand:

```powershell
.venv\Scripts\python.exe -m harness.dsl.schema_gen
.venv\Scripts\python.exe -m harness.dsl.docs_gen
.venv\Scripts\python.exe -m harness.dsl.grammar_gen
.venv\Scripts\python.exe -m harness.export_game
```

The validator exists in Python and in C++. After changing a rule, change both, run `python -m harness.parity_export`, and run the automation tests in Unreal:

```powershell
UnrealEditor-Cmd.exe AbilityLab\AbilityLab.uproject "-ExecCmds=Automation RunTests AbilityLab.Spell; Quit" -unattended -nullrhi -nosound -nosplash
```

The other test modes, and what each one does and doesn't show, are in `CAVEATS.md`, C-23.

## Use of AI

A major part of the development was assisted by Claude Opus 5.5 (Anthropic), including the checklists and the reference programs of the corpus. Artem wrote the 30 descriptions and reviewed every checklist and reference program before the experiments. The documents name who decided what.

## Third-party content

- **Epic Games:** the C++ files outside `Source/AbilityLab/Spells/` come from the Unreal Engine Third Person template and carry Epic's copyright notice. Epic's assets are not included.
- **llama.cpp and the models** are not included and have their own licences.

This repository has no open-source licence. It is public so that the thesis can be checked.
