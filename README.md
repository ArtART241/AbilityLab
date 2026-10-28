# Ability DSL with local language models

Prototype and measurement harness for the bachelor thesis *KI-native Videospiele mittels einer domänenspezifischen Sprache und lokal ausgeführter Sprachmodelle* (IU Internationale Hochschule, 2026). A small local language model translates a player's description of an ability into a program in a JSON-based DSL; the program is validated before the game runs it.

Status: **DSL v0 (draft)**, validator v1, smoke test. No measurements yet.

## Layout

| Path | Content |
|---|---|
| `schema/ability.schema.json` | DSL v0 as JSON Schema (single source of truth) |
| `schema/examples/` | Valid and invalid example programs; invalid ones are named `<layer>__<case>.json` |
| `harness/dsl/` | Validator (parse → schema → semantic) and canonical form |
| `harness/smoke_llm.py` | End-to-end check: model → program → validator |
| `scripts/start-llama-server.ps1` | Starts llama-server with the fixed settings |

## Setup (Windows, NVIDIA GPU)

Not versioned, placed locally:

- **llama.cpp** v0.7.0 (build b11669, commit 620d2225c), `llama-b11669-bin-win-cuda-13.4-x64.zip` + `cudart-llama-bin-win-cuda-13.4-x64.zip` from the [ggml-org releases](https://github.com/ggml-org/llama.cpp/releases/tag/b11669), extracted to `third_party/llama.cpp/b11669/`
- **Gemma 3 4B IT, Q4_K_M** (`gemma-3-4b-it-Q4_K_M.gguf`, SHA-256 `882e8d2d…a0863`) from [ggml-org/gemma-3-4b-it-GGUF](https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF) at revision `d0976223`, placed in `models/`. Licence: Gemma Terms of Use.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install --no-cache-dir -r requirements.txt
```

## Usage

```powershell
.venv\Scripts\python.exe -m pytest harness/tests              # validator tests
.venv\Scripts\python.exe -m harness.dsl.validate program.json # validate one program
.\scripts\start-llama-server.ps1                              # start the model server (port 8080)
.venv\Scripts\python.exe -m harness.smoke_llm                 # end-to-end smoke test
```
