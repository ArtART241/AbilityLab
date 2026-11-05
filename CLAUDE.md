# Bachelor thesis: local LLM → Spell DSL → Unreal Engine

**Read `docs/handover.md` first.** It has the current state, how to build and test on this machine, and how Artem likes to work.

- Spec of the language: `spell-dsl-v0-handover.md`
- Open points: `CAVEATS.md` (keep it current)
- Changes per iteration: `CHANGELOG.md`

After editing `harness/dsl/vocab.py`, regenerate with `python -m harness.dsl.schema_gen` and `python -m harness.dsl.docs_gen`. Tests: `python -m pytest harness/tests` with `.venv\Scripts\python.exe`.

C++ builds need the editor closed; no Live Coding. Start llama-server with `--reasoning off`.
