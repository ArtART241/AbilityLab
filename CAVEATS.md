# Caveats & do-not-forget

Known limitations, deferred issues and reminders for the prototype and the thesis.

**How to maintain:**
- Add an entry as soon as something comes up.
- When an entry is resolved, move it to **Resolved** with the date and how it was settled. Don't delete it: resolved entries are material for the thesis (build–evaluate cycles, limitations).

---

## Open

### C-01 – Constrained decoding does not enforce decimal ranges
*Found 30.10.2026 · Status: ignored for now (Artem, 30.10.)*

- **Cause:** llama.cpp (b11669, `common/json-schema-to-grammar.cpp`) turns `minimum`/`maximum` into grammar rules only for `"type": "integer"`. A `"type": "number"` field just becomes "any number".
- **Effect:** almost all Spell DSL ranges are decimals (metres, seconds, m/s). With constrained decoding, out-of-range values can still be generated. Only L1 (schema validation) catches them.
- **Effect on results:** constrained outputs are not 100 % L1-valid "by construction". Report this in the FF3 discussion; don't hide it.
- **Possible fix (rejected for now):** integer units such as decimetres or deciseconds. That bends the DSL to suit the tool.

### C-02 – The grammar ignores conditional schema rules (`if/then`)
*Found 30.10.2026*

Rules of the form "if X, then Y" can't be enforced by the grammar, e.g. "a zone with `duration: 0` may only use `start`". They belong in L2 (semantic validator) and are therefore also not guaranteed under constrained decoding.

### C-03 – Context length of llama-server too small for the full prompt
*Found 30.10.2026*

- `scripts/start-llama-server.ps1` starts the server with `--ctx-size 4096`.
- The static prompt prefix (instructions + vocabulary doc + few-shot examples) plus the description and the output will probably need **3–5k tokens**.
- **To do:** once the prompt builder exists, measure the real prompt size and raise the context to **8192** (or as needed).
- **FF1:** a larger context costs VRAM (KV cache) and prompt-processing time. Log the chosen size in every run's metadata, and keep it fixed across all configurations.

### C-04 – `name` length is not enforced
*Noted 30.10.2026*

The spec suggests creative names of usually 1–4 words. This is a hint in the prompt only; the schema checks just a maximum string length. Don't count deviating names as errors.

### C-05 – `set_motion` is still open but already used
*Noted 30.10.2026*

Spec §8 Q1 (`set_motion` vs. despawn/respawn) is undecided, yet the *Orbiting Blades* example uses `set_motion`. Decide before the schema generator is final.

### C-06 – Placement resolution needs checking in UE
*Noted 30.10.2026*

`at = { anchor, offset? }` resolves anchors in the context where the spell is created. For spawned sub-spells, `this` and `subject` refer to the parent's trigger (spec §4.3). Verify that the UE interpreter implements exactly this. Also check whether `forward`/`up` are enough, or whether `right` is needed (e.g. for side walls).

### C-07 – Units differ between DSL and engine
*Noted 30.10.2026*

The DSL uses metres, seconds and m/s; Unreal uses centimetres. The interpreter has to convert, in one place only.

### C-08 – AD-01 record is not in the repo
*Noted 30.10.2026*

`AD01-dsl-abstraction-level.md` lives in the claude.ai project. Its gist ("middle ground" complexity) is summarised in spec §2. If the thesis cites it as an appendix or design record, export it into the repo.

### C-09 – Old ability schema v0 is superseded
*Noted 30.10.2026*

The following still implement the old, small ability DSL (commit `b83b955`) and will be replaced in Iteration 0, step 1:
- `schema/ability.schema.json`
- `schema/examples/`
- `harness/dsl/validate.py`
- `harness/tests/`
- `harness/smoke_llm.py`

Until then they are not the Spell DSL. Their tests passing says nothing about the new spec.

### C-10 – Scope: vocabulary size vs. 4B model and UE time box
*Noted 30.10.2026*

- **Prompt and model:** every extra verb makes the prompt longer and gives small models more ways to fail. Keep the vocabulary at roughly the v0.1 size until the DSL freeze (≈ mid-November).
- **UE interpreter:** it is time-boxed (~30 h) and only needs a subset at first (projectile, zone, damage, impulse, one state; see spec §9 "After Iteration 0"). The rest is a limitation, not a failure.

---

## Resolved

*(none yet)*
