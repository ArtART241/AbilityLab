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

Spec §8 Q1 (`set_motion` vs. despawn/respawn) is undecided, yet the *Orbiting Blades* example uses `set_motion`. Decide before the DSL freeze.

*Update 30.10. (step 1):* `set_motion` and `kill` (§8 Q2, also open) are both **in** `vocab.py` provisionally, so the examples that use them (Orbiting Blades, Avada Kedavra) validate. If either gets dropped, remove it there and delete the affected fixture.

### C-06 – Placement resolution needs checking in UE
*Noted 30.10.2026*

`at = { anchor, offset? }` resolves anchors in the context where the spell is created. For spawned sub-spells, `this` and `subject` refer to the parent's trigger (spec §4.3). Verify that the UE interpreter implements exactly this. Also check whether `forward`/`up` are enough, or whether `right` is needed (e.g. for side walls).

### C-07 – Units differ between DSL and engine
*Noted 30.10.2026*

The DSL uses metres, seconds and m/s; Unreal uses centimetres. The interpreter has to convert, in one place only.

### C-08 – AD-01 record is not in the repo
*Noted 30.10.2026*

`AD01-dsl-abstraction-level.md` lives in the claude.ai project. Its gist ("middle ground" complexity) is summarised in spec §2. If the thesis cites it as an appendix or design record, export it into the repo.

### C-10 – Scope: vocabulary size vs. 4B model and UE time box
*Noted 30.10.2026*

- **Prompt and model:** every extra verb makes the prompt longer and gives small models more ways to fail. Keep the vocabulary at roughly the v0.1 size until the DSL freeze (≈ mid-November).
- **UE interpreter:** it is time-boxed (~30 h) and only needs a subset at first (projectile, zone, damage, impulse, one state; see spec §9 "After Iteration 0"). The rest is a limitation, not a failure.

### C-11 – The grammar allows long decimal spellings, and the model uses them
*Found 30.10.2026 (llama-server check of the generated schema)*

- **What happened:** with only a two-line system prompt (no vocabulary doc, no examples), Gemma 3 4B under the constraint wrote numbers like `10.000000000000000`. The grammar allows up to 16 decimal digits.
- **Cost:** one output took 772 tokens instead of ~200, i.e. 13 s instead of ~4 s.
- **Same output:** it also repeated one action until the list limit of 6 (greedy decoding, T = 0).
- **Effect:** inflates latency (FF1) and token counts, and depends on prompt quality.
- **To check in step 4:** whether few-shot examples with short numbers (`1.5`, `40`) fix it. If not, cap the decimal digits in the schema (`pattern` doesn't apply to numbers, so it would need a grammar-level fix), or document it.
- **Canonical form:** must normalise number spelling (it already does: `10.0` → `10`).

### C-12 – Constrained decoding fixes the key order
*Found 30.10.2026 (llama.cpp source, `_build_object_rule`)*

- **Rule:** under the grammar, an object's keys come out as required keys first, then optional keys, each group in schema order. `vocab.py` declares fields in exactly that order.
- **Effect:** few-shot examples and fixtures should use the same order (the fixtures in `data/fixtures/valid` do). Otherwise the free and constrained modes see examples that the grammar itself could never produce.
- **Comparison:** the canonical form sorts keys, so order never counts as a difference.

### C-14 – The entity budget check is an estimate
*Noted 01.11.2026 (step 2)*

- **What L2 does:** rule `entity_budget` computes an upper bound of the bodies a cast can create:
  - each body counts once per `count`;
  - `every` fires lifespan ÷ interval times;
  - a projectile `hit` fires 1 + pierce + bounce times;
  - every other event fires once.
- **The gap:** `enter` is counted once, although it fires for every entity that enters. A zone that spawns on `enter` can therefore exceed the budget at runtime.
- **Consequence:** the engine must enforce the budget itself (spec §5.4), and L2 only rejects programs that are certain to exceed it.

### C-15 – The spec text lags behind the step 1–2 decisions
*Noted 01.11.2026*

The decisions marked `# DECISION:` in `vocab.py` and `semantic.py` are not yet in `spell-dsl-v0-handover.md`:
- defaults for optional parameters;
- omitted instead of empty lists;
- one parameter per formation;
- teleport uses `target`;
- orb motion as a word;
- `nearest.range`;
- `max_range` default 100;
- `enter` counted once.

**To do:** fold them into the spec when Iteration 0 is finished (together with the CHANGELOG, step 6).

---

## Resolved

### C-09 – Old ability schema v0 is superseded
*Noted 30.10.2026 · Resolved 01.11.2026 (Iteration 0, step 2)*

The old ability DSL (commit `b83b955`) was replaced step by step:
- **Step 1:** the Spell DSL schema and valid fixtures were added alongside it.
- **Step 2:** the validator was rewritten for the Spell DSL. `schema/ability.schema.json`, `schema/examples/` and `harness/smoke_llm.py` were deleted. The smoke test put the whole schema into the prompt, and the new schema (~10k tokens) doesn't fit the 4096-token context; step 4 (`run.py`) replaces it.

### C-13 – Semantic (L2) rules collected for step 2
*Noted 30.10.2026 · Resolved 01.11.2026 (Iteration 0, step 2)*

All rules are implemented in `harness/dsl/semantic.py`, each with an invalid fixture:
- `nearest_range`
- `empty_object` (covers empty `offset`, `filter`, `modifiers`)
- `ring_radii`
- `formation_count`
- the spec §7.1 rules

One exception, "a projectile needs `max_range` or `lifetime`", was **dropped**: four spec examples set neither. Instead `max_range` defaults to 100 m, the schema maximum, so every projectile ends.
