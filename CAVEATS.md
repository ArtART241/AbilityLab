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

### C-26 – Free decoding almost always wraps its answer in a code fence
*Found 04.11.2026 (first real run, Gemma 3 4B)*

- **What happened:** 35 of 36 free outputs from Gemma 3 are fenced, although the prompt forbids it and the examples show none. It's model-specific: Gemma 4 12B 9 of 36, Gemma 4 E4B and Nemotron none.
- **Effect:** with strict L0, free decoding on Gemma 3 scores 0 %. With the fence removed: L0 94 %, L1 36 %, L2 36 % in the first run.
- **Handled by:** the fence policy (`run.py --fence reject|strip`, `harness.reevaluate`, spec §7.1). **For the thesis:** always state which policy a number uses, and report both.
- **Don't fix it in the prompt per model:** prompting is held fixed across configurations (spec §2). Other models may behave differently.

### C-27 – Validity says nothing about content
*Found 04.11.2026 (first real run, Gemma 3 4B)*

Valid programs can still miss the point: asked for a wall, Gemma built a `zone` instead of a `barrier`; a lightning bolt got `gravity: 1` and `direction: toward_subject`. L0–L2 can't see that. FF3's fidelity comparison needs reference programs for the evaluation corpus (TED against a reference). Consider reviewing the few-shot examples and vocabulary doc before the freeze, since they're what the model learns from. Details: `docs/findings/iteration-0-first-run.md`.

### C-31 – Models that think first
*Found 04.11.2026*

Gemma 4 and Nemotron reason in hidden text before answering, unless told not to. With the server's default, Nemotron and Gemma 4 12B used up the 1024-token limit and returned empty answers in half to nearly all of the calls, so they looked far worse and slower than they are. **Always** start the server with `--reasoning off` (the start script does), and check that `reasoning_chars` is 0 in every log. The logs from 19:00–19:58 on 04.11. (`20261104-190043`, `-191343`, `-192424`) were made with thinking on: not comparable with the others, but useful if thinking itself ever becomes a factor.

### C-30 – What L3 does and doesn't do
*Noted 04.11.2026 (Iteration 0, step 5)*

- **Deviations from spec §7.1:** "fill missing optional params" isn't a repair, because it changes no verdict (optional fields may be missing, the canonical form fills them in, and required ones have no default). Added: dropping empty optional lists and objects.
- **Not repaired on purpose:** wrong structure, unknown words, missing required fields and semantic (L2) errors. Those fizzle.
- **Results:** on Gemma 3, L3 = L2 in both modes once the fence is removed. Other models gain a little: up to 11 percentage points in free on Gemma 4 E4B (`docs/findings/iteration-0-model-comparison.md`).
- **In the game:** the UE interpreter doesn't salvage anything yet. It needs the same repairs when it goes live (with the C++ validator, after the freeze).

### C-29 – Open points from the first run
*Found 04.11.2026; details in `docs/findings/iteration-0-first-run.md`*

Decide before the DSL freeze:
- **L2 gap:** `direction: toward_subject` on a cast body means nothing (no subject yet) but passes. 6 programs had it. Add a rule?
- **Orb's `motion` is a plain word, projectile's an object.** Models trip over it (8 issues in free). Make both objects?
- **`tags_all`** seems to be read as "any of these", which produces filters nothing can match.
- **Few-shot examples:** consider one with `every` and one with `spawn` as a split. `barrier`, `set_motion`, `every` and `light` were hardly used, even when asked for. Their pseudo-Latin names also carry over into every output.
- **Pretty-printed output** costs 1.85× the characters. A grammar without optional whitespace could be a cheap latency win for FF1.
- **Failure statistics** must look at all issues of a program, not just the first.
- **`occupants_without_zone`** is the top or near-top semantic failure on all four models: they want "explode on impact" as a projectile's `hit` acting on `occupants`, without spawning a zone. Is that a model weakness or a gap in the language? Options: leave it and teach it better, or give `hit` a way to affect the surroundings.
- **FF3 design:** family seems to matter at least as much as size (Gemma 4 E4B scores below the smaller Gemma 3 4B). A size series from one family would isolate size better.
- **The prompt is sensitive:** one changed rule line moved Gemma 3 from 69 % to 75 % constrained L2. Freeze the prompt before the runs that count.
- **Extended salvage?** Unwrapping nested effects and word-style `motion` would be mechanical, but it would make free look better for reasons unrelated to the model (findings, point 29).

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

### C-19 – Should creatures be pushable?
*Noted 04.11.2026*

Depulso and Accio filter on `Movable`, and the test dummy is only tagged `Creature`, so both ignore it. That follows the spec (§6.2, §5.1), but it means "push an enemy away" isn't possible with these spells unless creatures also carry `Movable`. Bombarda does push the dummy, because its `impulse` has no filter. Decide when the world model gets its first real enemies (spec §8, Q10).

### C-20 – `destroy` ignores falloff
*Noted 04.11.2026*

With Bombarda, a `Destructible` box at the very edge of the zone gets `damage 0` and `impulse 0.0`, but is still destroyed. `destroy` has no amount that falloff could scale. Acceptable for now.

### C-21 – Camera hides the aim point
*Noted 04.11.2026 (Artem)*

The player model stands in the middle of the screen, in front of the aim dot, and spells start from the character while the aim comes from the camera behind it. **To do:** move the camera slightly sideways (over-the-shoulder).

### C-22 – Interpretations in the UE effects
*Noted 04.11.2026*

The spec leaves these to the engine (§5). They are first guesses, marked `DECISION` in the code; none of them changes the DSL:
- **Burning:** 2 damage per second. **Reactions** (fire on `Flammable`, ice on `wet`, ...): 5 s.
- **`frozen`, `petrified`, `asleep`:** all just stop the actor. The spec's petrified (animation off, physics on, topples) needs real creatures to try it on.
- **`slowed`:** half walking speed, characters only. **`levitating`:** gravity off and a small lift.
- **Lightning bonus:** double damage. Chaining to touching entities is left out.
- **`kill`:** the target's own death if it has one, otherwise it is removed. The combat dummy's death does nothing (the template calls it invincible).
- **`heal`:** calls the template's healing. The dummy ignores it and the player has no health yet, so only the log shows it.
- **`carry`:** `wobble` is ignored. **Zones:** shapes other than sphere test only the actor's origin; flat shapes reach 2 m up and down.
- **`recast`:** uses the body up. A second cast of the same spell recasts if a body with a `recast` trigger is still alive.
- **`target_in_range`:** fires once per body, on the first target found.
- **`aim_assist`:** homes in on the creature nearest the aim point, within 1 m (weak) or 3 m (strong). **`turn_rate`:** 2500 / 6000 / 15000 cm/s².
- **`stop_on`:** a stopped projectile with a `lifetime` stays where it is until it expires (Lumos Maxima); without one it disappears.
- **Barriers:** block with a box, whatever their shape. Flat shapes are 20 cm thick.
- **Lights:** `intensity` low / medium / high = 2000 / 8000 / 30000.

**Not implemented yet:**
- Barriers blocking `spells` and `zones`: only `projectiles` and `creatures` work, and the caster's own projectiles are blocked too.
- `set_motion` on an orb: only projectiles support it.
- Rays pass through barriers.

### C-23 – Testing limits of the smoke test
*Noted 04.11.2026*

`-SpellSmokeTest` casts every fixture without graphics, aimed at a tagged target, and writes to `AbilityLab/Saved/Logs/SpellSmoke.log`:
```
UnrealEditor-Cmd.exe AbilityLab.uproject /Game/ThirdPerson/Lvl_ThirdPerson -game -nullrhi -nosound -unattended -nosplash -SpellSmokeTest -log=SpellSmoke.log
```
`-SpellSmokeOnly=<fixture>` tests just one, in a fresh level.

It shows crashes and which effects fired on what. It does **not** show whether something looks right, such as how far a carried box moves, whether a barrier stops a projectile, or whether a light shines. The boxes also get used up during a run, so late fixtures may have no target left. The test also tags all `Movable` boxes as `Ally` at runtime, so Healing Field has something to heal; in normal Play only the player is `Ally` and the dummy is `Enemy`.

### C-24 – Adaptive unity and commits
*Noted 04.11.2026*

Adaptive unity is back on (`%APPDATA%\Unreal Engine\UnrealBuildTool\BuildConfiguration.xml`). Uncommitted files compile on their own, which is fast: 44–90 s against 540–700 s for rebuilding everything. After a commit they return to the shared unit, so the first build after a commit is slow again.

### C-18 – Spells only work in worlds prepared for them
*Noted 04.11.2026 (Artem)*

- **The issue:** `occupants` only contains Pawns and tagged actors (spec §4.7). A normal Unreal level is full of untagged objects, so a zone ignores them: an untagged physics crate isn't pushed by Bombarda.
- **Bigger than this rule:** filters need tags anyway. Depulso and Accio only act on `Movable` objects, whatever `occupants` means. The DSL therefore can't simply be dropped into an existing Unreal project; its levels have to be tagged for the world model first.
- **False positives:** `Actor.Tags` is a general Unreal feature. An actor tagged for some unrelated purpose counts as an occupant too. Stricter alternative: check against the 7 tags from §5.1.
- **Possible later fixes:** treat physics-simulating actors as occupants too, or a dedicated "spell target" component instead of tags.
- **Thesis relevance:** low, because the thesis is about the DSL pipeline, not about integrating into existing games. Mention it under limitations.

### C-17 – UE slice: testing limits
*Noted 04.11.2026*

- **MCP can't run console commands:** the toolsets have no command for it (`SearchCVars` doesn't list commands either), so someone has to cast by hand. I can only read the results from the log.
- **Test targets are template boxes:** `BP_CombatDamageableBox` has 3 HP, so `Movable` boxes also break from damage. Depends on the template's Combat variant.
- **Only debug drawing:** no real effects yet. Debug drawing also doesn't exist in Shipping builds, which matters for the packaged builds of the FF1 measurements.

---

## Resolved

### C-15 – The spec text lags behind the step 1–2 decisions
*Noted 01.11.2026 · Resolved 04.11.2026 (Iteration 0, step 6)*

Folded into the spec as v0.2: defaults for optional parameters, omitted instead of empty lists, one parameter per formation, teleport with `target`, orb motion as a word, `nearest.range`, `max_range` default 100, `enter` counted once. Changes per iteration are in `CHANGELOG.md` from now on.

### C-28 – Is `formation: single` with `count` 1 an error?
*Found 04.11.2026 · Decided 04.11.2026 (Artem)*

Gemma often writes `"count": 1, "formation": {"kind": "single"}`, and L2 rejected that because of a rule from step 2. It's now allowed and equals no formation in the canonical form; every other formation still needs `count` > 1. Constrained L2 only rose from 67 % to 69 %, not to the 83 % I had predicted: most of those programs also break another rule.

### C-03 – Context length of llama-server too small for the full prompt
*Found 30.10.2026 · Resolved 04.11.2026 (Iteration 0, step 4)*

The full static prompt measures **2885 tokens** with Gemma 3 4B; the longest output in the first run took 852. A 4096 context would leave barely enough room, so `scripts/start-llama-server.ps1` now defaults to **8192**. Every run logs the context size. **For FF1:** keep it fixed across all configurations, and note that token counts differ per model.

### C-11 – The grammar allows long decimal spellings, and the model uses them
*Found 30.10.2026 · Resolved 04.11.2026 for Gemma 3 4B (Iteration 0, step 4)*

- **Problem:** with only a two-line prompt, Gemma under the constraint wrote numbers like `10.000000000000000`: one output took 772 tokens and 13 s, and repeated one action up to the list limit.
- **Result:** with few-shot examples using short numbers, 0 of 24 outputs have long decimals, and the median output is 264 tokens.
- **Still to check:** this is a prompt effect, not a guarantee. Look at it again for each new model.

### C-25 – Which comparison counts for FF2?
*Noted 04.11.2026 · Decided 04.11.2026 (Artem)*

`canonical` and every metric can compare in three ways:
- **Full:** everything, including `name`, `color` and `vfx`.
- **`strip_presentation`:** ignores those three, keeps `style.element` because it affects gameplay.
- **`mask_numbers`** (with `strip_presentation`): also ignores all numbers: "same structure, different parameters".

**Decision:** every run logs all three, and `strip_presentation` is the main identity measure for H2. Recorded in spec §7.3. *Correction from the first run:* names turned out quite stable for Gemma (the same name in every run for 6 of 12 descriptions); `strip_presentation` changed the identity count for 2 of 12. The reason for the decision stands: a name doesn't affect gameplay.

Other choices in `canonical.py`: 2 decimals, so `35.001` equals `35`; an absent `modifiers`, `filter`, `offset` or `motion` equals its written-out defaults.

### C-16 – UE slice: zones affect things they shouldn't
*Found 04.11.2026 · Resolved 04.11.2026 (Artem, pair-programming exercise)*

- **Problem:** `occupants` was everything overlapping the sphere, including the spell's own projectile (`damage 30 -> SpellProjectile0`) and the floor (`damage 0 -> Floor`).
- **Dead ends:** mobility can't separate them (the floor's mobility is `Movable`, and the projectile moves too), and neither can the query's object types (floor, projectile and template boxes are all `WorldDynamic`).
- **Fix:** in `CreateZone`, an actor only becomes an occupant if `Actor->IsA<APawn>() || !Actor->Tags.IsEmpty()`. That rule is now the definition in spec §4.7; its price is C-18.
- **Checked:** both lines are gone from the log of the next Bombarda cast.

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
