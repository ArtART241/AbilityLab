# Bachelor thesis: local LLM → Spell DSL → Unreal Engine

**Read `docs/handover.md` first.** It has the current state, how to build and test on the development machine, and how Artem likes to work.

- Spec of the language: `spell-dsl-v0-handover.md`
- Open points: `CAVEATS.md` (keep it current)
- Changes per iteration: `CHANGELOG.md`

After editing `harness/dsl/vocab.py` or `prompts/vocab_doc.template.md`, regenerate with `python -m harness.dsl.schema_gen`, `python -m harness.dsl.docs_gen`, `python -m harness.dsl.grammar_gen` and `python -m harness.export_game`. Tests: `python -m pytest harness/tests` with `.venv\Scripts\python.exe`.

The validator exists twice, in Python and C++. After changing any rule, change both, run `python -m harness.parity_export`, and run the automation test `AbilityLab.Spell.Validator.Parity` (`CAVEATS.md` C-33).

C++ builds need the editor closed; no Live Coding. Start llama-server with `--reasoning off`.
