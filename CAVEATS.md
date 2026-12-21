# Caveats

Known limitations of the prototype and the study, and the problems solved on the way. The project is finished: **no caveat is open** (22.12.2026).

- **Known limitations** stay as they are. They describe what the prototype and its tests don't do.
- **Resolved** entries are kept as a record of the build–evaluate cycles. Each says how it was settled; the text below that line is the original note.
- The numbers (C-01 and so on) are stable, because code comments and documents refer to them.

---

## Known limitations

### C-40 – Play test 08.11.: the game doesn't carry out what the spells say
*Noted 08.11.2026, from Artem's 31 descriptions in the packaged game (its log, `Saved/Logs/AbilityLab.log` next to the game; not in the repository).*

**Accepted 22.12.2026:** barriers and the player's health are fixed, and `on_near` firing once per body is decided and stated in the prompt. What remains: effects ignore `look`, except for `column`.

- ~~**Barriers don't stop the shooters' attacks.**~~ *Fixed 08.11.* A barrier with `blocks: projectiles` only blocked the WorldDynamic channel, and the attack shots are PhysicsBody. All six walls and shields he built were correct spells, and none of them blocked anything. Now it blocks both, and a blocked shot shows an impact and reports "attack blocked by …". The training test checks it.
- ~~**The player has no health.**~~ *Fixed 08.11.* Shots that hit the player vanished without a message. All 61 logged hits were on training targets. Now `USpellHealthComponent` gives the player 100 health, shown in the HUD with a red flash on each hit. At 0 it refills, because the training ground has no death (DECISION). R refills it too.
- **`on_near` fires once per body** (interpreter DECISION). An orb meant to "suck in all attacks" absorbed one attack per cast, and twice the trigger went to a dummy, because the model put the `Attack` filter on the effect instead of the trigger. **Decided for the freeze (Artem, 11.11.):** it stays once per body, and the prompt now says so ("`on_near` once, when the first thing comes within `range`"). Firing for every new thing would change the meaning and need new engine code. The filter slip is addressed by v0.3.1's key order.
- **Effects ignore `look`.** Every projectile, orb and attack uses the same glowing core (`NS_Pickup_Idle`), so everything looks like an orb. Walls and zones are glowing boundary shapes in the spell's color, times 4–6. Brown rock becomes a reddish see-through wall and poison mist a shining green sphere.
- **Model slips (development data, not a measurement):** 16 of 31 matched the description, 12 partly, 2 were wrong (a wave of fire flying `up`, a rain of fire starting at the caster's feet), and 1 was rejected by the entity budget. Common partial slips were "from the sky" without `direction: down`, "then" without `on_after`, and "once enemies appear" written as `on_every` instead of `on_near`.

### C-34 – What the interpreter ignores in valid programs
*Noted 05.11.2026*

**Accepted 22.12.2026:** the gaps listed here stay. They concern what the engine shows, not whether a program is valid or fits its checklist.

The validator accepts programs the interpreter doesn't fully carry out. So far this came up only with fixtures that avoid it; a model doesn't. All of them fail silently or with a message, none crashes (318 accepted programs cast in `-SpellSmokeCorpus` with v0.2; 1941 with v0.3 on 08.11., where only barriers blocking `spells` or `zones` were reported as missing):
- ~~`after` on `self` and `ray` never fires~~ *Resolved by v0.3 (08.11.):* those bodies have no `on_after` any more.
- Barriers blocking `spells` and `zones`, rays passing through barriers (see C-22). (`set_motion` on an orb can't be written in v0.3.) **Kept in the language for the freeze (Artem, 11.11.):** models write `spells` and `zones` often, and removing the words would change the language for a gap in the engine. A limitation of the prototype, to report.
- **Only the test attacker makes things tagged `Attack`** (since 08.11.): console `Spell.Attacker` or command line `-SpellAttacker` places a turret next to the dummy that shoots at the player every 2.5 s. Without it, spells that react to attacks, such as the Elden Ring portal and dark orb, have nothing to react to. Real enemies with attacks are not part of the prototype.
- **Pierce goes through walls and the floor** as well as through things, as in v0.2. With `pierce` up to 20 since v0.3 this shows more: a piercing ring hits the floor, ramps and boxes behind each other.
- **`look` barely changes anything:** the effects use it only for `column` (C-40), and with `spell.DebugDraw 1` it's a debug shape. `invisible` only hides the actor: nothing in the level looks for the player.
- **"Away" has no destination:** `teleport` and `carry` go to the caster, the aim point or `this`. Asked to "teleport enemies away" (12.11.), Qwen3.5-9B teleported them *to* the caster. A gap in the frozen language; report it.
- **Recast goes by name:** two different spells with the same name in the inventory share their `recast` (C-22), and a model can easily reuse a name.

### C-22 – Interpretations in the UE effects
*Noted 04.11.2026*

**Accepted 22.12.2026:** the interpretations stay as they are, including the parts that were not implemented.

The spec leaves these to the engine (§5). They are first guesses, marked `DECISION` in the code; none of them changes the DSL:
- **Burning:** 2 damage per second. **Reactions** (fire on `Flammable`, ice on `wet`, ...): 5 s.
- **`frozen`, `petrified`, `asleep`:** all just stop the actor. The spec's petrified (animation off, physics on, topples) needs real creatures to try it on.
- **`slowed`:** half walking speed, characters only. **`levitating`:** gravity off and a small lift.
- **Lightning bonus:** double damage. Chaining to touching entities is left out.
- **`kill`:** the target's own death if it has one, otherwise it is removed. The combat dummy's death does nothing (the template calls it invincible).
- **`heal`:** calls the template's healing. The dummy ignores it; the player has health since 08.11. (`USpellHealthComponent`).
- **`carry`:** `wobble` is ignored. **Zones:** shapes other than sphere test only the actor's origin; flat shapes reach 2 m up and down.
- **`recast`:** uses the body up. A second cast of the same spell recasts if a body with a `recast` trigger is still alive.
- **`on_near`** (v0.2's `target_in_range`): fires once per body, on the first target found (C-40).
- **`aim_assist`:** homes in on the creature nearest the aim point, within 1 m (weak) or 3 m (strong). **`turn_rate`:** 2500 / 6000 / 15000 cm/s².
- **`on_stop`:** a stopped projectile with a `lifetime` stays where it is until it expires (Lumos Maxima); without one it disappears.
- **Barriers:** block with a box, whatever their shape. Flat shapes are 20 cm thick.
- **Lights:** `intensity` low / medium / high = 2000 / 8000 / 30000.

**Not implemented yet:**
- Barriers blocking `spells` and `zones`: only `projectiles` and `creatures` work, and the caster's own projectiles are blocked too.
- Rays pass through barriers.
- (`set_motion` on an orb can't be written since v0.3.)

### C-35 – In-game choices made for the prototype
*Noted 05.11.2026. All marked DECISION in the code; easy to change.*

**Accepted 22.12.2026:** all choices were kept.

- **The altar is spawned from code,** 5 m in front of the PlayerStart, not placed in the level. No binary level change, but it can't be moved in the editor.
- **One spell at a time.** The server has one slot (`--parallel 1`), so the altar is busy until the running spell is done. No queue.
- **A full inventory:** the new spell takes the oldest's slot; nothing else moves. **Casting doesn't use a spell up,** and there's no mana or cooldown (spec §5.4 is open).
- **Bad output:** valid → used; else salvaged → used; else it fizzles with the rule on the HUD. No second try (spec §2: no repair loop). Whatever comes back, the full report is in the log.
- **The loading bar is an estimate.** A stream doesn't know its length; the bar goes by tokens received against an expected 250, and jumps to the end when done. On long spells it slows down near 95 %.
- **No fixed seed** in the game, unlike the experiments. **Only constrained decoding** in the game.
- **The server stays a separate process (spec §2):** the game doesn't start it. Without one, the HUD says so after about 2 s and the game runs on.
- **HUD in plain Slate,** not UMG. Plain text in git, no assets; to be replaced if the HUD gets a design.
- **Descriptions are cut at 500 characters.**

### C-01 – Constrained decoding does not enforce decimal ranges
*Found 30.10.2026 · Status: ignored for now (Artem, 30.10.)*

**Accepted 22.12.2026:** numbers out of range are capped before the schema check, and every record says so.

- **Cause:** llama.cpp (b11669, `common/json-schema-to-grammar.cpp`) turns `minimum`/`maximum` into grammar rules only for `"type": "integer"`. A `"type": "number"` field just becomes "any number".
- **Effect:** almost all Spell DSL ranges are decimals (metres, seconds, m/s). With constrained decoding, out-of-range values can still be generated. Only L1 (schema validation) catches them.
- **Effect on results:** constrained outputs are not 100 % L1-valid "by construction". Report this in the FF3 discussion; don't hide it.
- **Since v0.3 (decision 6):** a number out of range is capped to its limit before L1 and reported (`capped` in every record), so it no longer fails. Report how often capping happened next to validity.
- **Possible fix (rejected for now):** integer units such as decimetres or deciseconds. That bends the DSL to suit the tool.

### C-30 – What L3 does and doesn't do
*Noted 04.11.2026 (Iteration 0, step 5)*

**Accepted 22.12.2026:** kept. Fit is scored on what the game would cast, repairs included; validity counts answers that are correct by themselves (O14, O15).

- **Deviations from spec §7.1:** "fill missing optional params" isn't a repair, because it changes no verdict (optional fields may be missing, and since v0.3 there are no defaults to fill in). Added: dropping empty optional lists and objects. Numbers out of range need no repair since v0.3: every validation caps them (C-01).
- **Not repaired on purpose:** wrong structure, unknown words, missing required fields and semantic (L2) errors. Those fizzle.
- **Results:** on Gemma 3, L3 = L2 in both modes once the fence is removed. Other models gain a little: up to 11 percentage points in free on Gemma 4 E4B (`docs/findings/iteration-0-model-comparison.md`).
- **In the game:** since 05.11. the same repairs run in C++ (`SpellValidatorSalvage.cpp`, C-33).

### C-04 – `name` length is not enforced
*Noted 30.10.2026*

**Accepted 22.12.2026:** kept. No analysis counts a deviating name as an error.

The spec suggests creative names of usually 1–4 words. This is a hint in the prompt only; the schema checks just a maximum string length. Don't count deviating names as errors.

### C-06 – Placement resolution needs checking in UE
*Noted 30.10.2026*

**Accepted 22.12.2026:** kept without `right`. All 30 reference programs of the corpus could be written with `forward` and `up`.

`at = { anchor, offset? }` resolves anchors in the context where the spell is created. For spawned sub-spells, `this` refers to the parent's trigger (spec §4.3; the `subject` anchor is gone since v0.3). The interpreter does this (`ResolvePlacement`), and all fixtures cast; the anchors `this`, `nearest` and `aim_point` aren't followed (v0.3.1). Still open: whether `forward`/`up` are enough, or whether `right` is needed (e.g. for side walls). No description so far asked for it.

### C-19 – Should creatures be pushable?
*Noted 04.11.2026*

**Accepted 22.12.2026:** creatures stay without the tag `Movable`. Spells that filter on `Movable` don't push them, spells without that filter do.

Depulso and Accio filter on `Movable`, and the test dummy is only tagged `Creature`, so both ignore it. That follows the spec (§6.2, §5.1), but it means "push an enemy away" isn't possible with these spells unless creatures also carry `Movable`. Bombarda does push the dummy, because its `impulse` has no filter. Decide when the world model gets its first real enemies (spec §8, Q10).

### C-20 – `destroy` ignores falloff
*Noted 04.11.2026*

**Accepted 22.12.2026:** kept.

With Bombarda, a `Destructible` box at the very edge of the zone gets `damage 0` and `impulse 0.0`, but is still destroyed. `destroy` has no amount that falloff could scale. Acceptable for now.

### C-18 – Spells only work in worlds prepared for them
*Noted 04.11.2026 (Artem)*

**Accepted 22.12.2026:** kept. The prototype's levels are tagged for the world model.

- **The issue:** `occupants` only contains Pawns and tagged actors (spec §4.7). A normal Unreal level is full of untagged objects, so a zone ignores them: an untagged physics crate isn't pushed by Bombarda.
- **Bigger than this rule:** filters need tags anyway. Depulso and Accio only act on `Movable` objects, whatever `occupants` means. The DSL therefore can't simply be dropped into an existing Unreal project; its levels have to be tagged for the world model first.
- **False positives:** `Actor.Tags` is a general Unreal feature. An actor tagged for some unrelated purpose counts as an occupant too. Stricter alternative: check against the 7 tags from §5.1.
- **Possible later fixes:** treat physics-simulating actors as occupants too, or a dedicated "spell target" component instead of tags.
- **Thesis relevance:** low, because the thesis is about the DSL pipeline, not about integrating into existing games. Mention it under limitations.

### C-23 – Testing limits of the smoke test
*Noted 04.11.2026*

**Accepted 22.12.2026:** the limits of these tests stay. The 30 reference programs were also tried by hand in the game (`experiments/corpus/ingame-check.md`).

`-SpellSmokeTest` casts every fixture without graphics, aimed at a tagged target, and writes to `AbilityLab/Saved/Logs/AbilityLab.log`:
```
UnrealEditor-Cmd.exe AbilityLab.uproject /Game/ThirdPerson/Lvl_ThirdPerson -game -nullrhi -nosound -unattended -nosplash -SpellSmokeTest
```
`-SpellSmokeOnly=<fixture>` tests just one, in a fresh level.

It shows crashes and which effects fired on what. It does **not** show whether something looks right, such as how far a carried box moves, whether a barrier stops a projectile, or whether a light shines. The boxes also get used up during a run, so late fixtures may have no target left. The test also tags all `Movable` boxes as `Ally` at runtime, so Healing Field has something to heal; in normal Play only the player is `Ally` and the dummy is `Enemy`.

*Found 08.11.:* aimed at the dummy, projectiles hit `SM_Ramp11`, a ramp that stands in the line of fire from where the test places the player. So "aimed at Creature" mostly tests the ramp, not the dummy, and Avada Kedavra or Arresto Momentum show "no valid target (subject, subject SM_Ramp11)". A test problem, not an interpreter one; casting by hand in front of the dummy is the check. A "no valid target" message now names what was there, which made this visible.

Further checks without anyone at the keyboard (all from 05.11., results in `AbilityLab/Saved/Logs/AbilityLab.log`; commands in `README.md`):
- **Automation tests** `AbilityLab.Spell`: fixtures, parity with the Python validator, inventory, stream parsing.
- **`-SpellSmokeCorpus`:** casts everything from `data/validator_parity.jsonl` that the game would accept, to see whether an accepted program can crash the interpreter.
- **`-SpellForgeTest`:** twelve descriptions through a running llama-server into the inventory, then all five slots are cast. Works with `-nullrhi`.
- **`-SpellUiTest`:** the player's way, in a real window: altar, click, typing, Enter, loading bar, slot, cast, Esc. Input is made up inside the game, so it doesn't prove that Windows delivers real keys and clicks. Prints `PASS`/`FAIL` and writes screenshots to `Saved/SpellUiTest`.

### C-17 – UE slice: testing limits
*Noted 04.11.2026*

**Accepted 22.12.2026:** kept. Tests need someone in the editor or one of the command-line modes in C-23.

- **MCP can't run console commands:** the toolsets have no command for it (`SearchCVars` doesn't list commands either), so someone has to cast by hand. I can only read the results from the log.
- **Test targets are template boxes:** `BP_CombatDamageableBox` has 3 HP, so `Movable` boxes also break from damage. Depends on the template's Combat variant.
- **Effects since 08.11.:** a first pass with Epic's Niagara Examples Pack (`SpellFx.cpp`); debug drawing is off by default. Debug drawing doesn't exist in Shipping builds, and the packaged game is a Development build (`package-game.ps1`).

---

## Resolved

### C-43 – Before the experiments: open points of the study design
*Noted 11.11.2026, collected from C-29, C-37 and C-38 when they were resolved*

**Resolved 22.12.2026:** every point was settled before the runs or named as a limitation, see `experiments/decisions.md`: fidelity by checklist (O1, O2), temperature as a factor (O4), five models with one size pair (O6), prompt and settings frozen (`dsl-v0.3.1`), failure counts over every issue (C-29). The mix of levels real players type wasn't measured, so results are reported per level (O11).

Not about the language, so they don't block the DSL freeze, but each has to be settled before the runs that count. **Tracked since 12.11. in `experiments/decisions.md`** (open decisions with a recommendation each, and the to-dos).
- **Fidelity:** validity is 97–100 % under constrained decoding on all five models, so it no longer tells models apart. The evaluation corpus needs reference programs or a checklist of what each spell must contain (C-27).
- **Temperature** has been 0.7 since the start and was never varied. Identity across three seeds is 33–64 % per model (11.11.), so FF2's result depends on it. Decide whether it's fixed or a factor.
- **Models for FF3:** family seems to matter at least as much as size. Five are tried: Gemma 3 4B, Gemma 4 E4B and 12B, Nemotron 3 Nano 4B, Qwen3.5-9B. A size series within one family isolates size better.
- **Freeze the prompt** (system text, language section, seven few-shot examples) together with the DSL: one changed line moved results by several points (C-29). Also the sampling settings and the token limit.
- **Which complexity level real players type** hasn't been checked; it matters for how the corpus's three levels are weighted (C-37).
- **Failure statistics** must count every issue of a program, not just the first (C-29).
- ~~**The game should log which model answered**~~ *Done 11.11.:* every spell adds a row to `Saved/SpellMeasurements.csv` (model, server build, timings, verdict, frame cap, window, frame times while building and just before), and `scripts/log-gpu.ps1` logs VRAM and load. For FF1 the frame cap is part of every measurement (C-32). ~~**Mind the "before" columns**~~ *Fixed 11.12.:* they cover the same length of time just before the spell, but never reach back past the end of the previous spell, so they always show the game without the model (shorter when spells come back to back, as in `-SpellForgeTest`). E5 waits 15 s between spells.

### C-32 – An uncapped game starves the model
*Found 05.11.2026 (first run of game and model together, Gemma 3 4B, windowed 1280×720, editor build in `-game` mode)*

**Resolved 22.12.2026:** measured in E5. The frame cap decides the time for a spell: medians of 3.0–6.2 s at 30 fps, 12.8–30.3 s at 60 fps and 27.4–62.3 s uncapped, against 1.6–3.5 s without the game (`experiments/results/report.md`). None of the three models spilled out of VRAM (O22). The game keeps its cap of 60; lowering it while a spell is built stays an idea.

Game and model share one GPU. One spell each, so these only show the direction:

| Game | Time for the spell | Tokens/s | Game fps while building |
|---|---|---|---|
| Uncapped | 76.9 s | 3 | about 80 |
| `t.MaxFPS 60` | 11.7 s | 18 | about 59 |
| `t.MaxFPS 30` | 5.9 s | 43 | about 29 |
| No rendering (`-nullrhi`), for comparison | 2.5–6.2 s | 52–60 | – |

- **The frame rate held at each cap, the model paid for it.** The longest frame while building was 166–207 ms in all three runs. Whether those spikes come from the inference is unknown: there's no baseline without it yet.
- **Now:** capped at 60 from code, in `SpellForgeSubsystem` (DECISION). An ini setting doesn't work: at startup the game applies `UGameUserSettings::FrameRateLimit` over `t.MaxFPS`, and that value is 0 and gets saved to `Saved/Config`. The numbers above were forced with `-ExecCmds`; the first packaged game, with only the ini setting, ran uncapped at about 76 fps and took 93–129 s per spell. **Open for Artem:** dropping to 30 fps only while a spell is being built would halve the wait again, at a visible cost.
- **With the cap, played by hand** (packaged game, 7 spells): 8–11 tokens/s, 27–55 s per spell. That's slower than the 18 tokens/s in the table, and the spells were longer too (up to 522 tokens). Why the speed differs isn't known; the window size is one candidate, it wasn't recorded.
- **Played by Artem on 12.11., first session with the FF1 logging** (packaged game, Qwen3.5-9B, 2560×1440 **over a remote connection**, so not the measurement setup, which will be his 1080p display at home; cap 60; 4 spells, development data): the game held 58–60 fps while spells were built (p99 frame time 18–20 ms, no frame slower than 33 ms), and the model paid for it: **2–4 tokens/s, 19–59 s per spell**, against 49 tokens/s and 2.8 s median without the game. 1440p is four times the pixels of the earlier 1280×720 runs. VRAM wasn't logged; whether the card ran out of memory and spilled into system RAM is open. Next time, run `scripts/log-gpu.ps1` alongside.
- **For FF1:** the frame cap has to be a stated part of every measurement: here it changed the time for a spell by a factor of 13. The resolution, and playing at the machine rather than remotely, belong in it too (12.11.). The FF1 design should vary it on purpose. These are development numbers from an editor build, not measurements.

### C-33 – The C++ validator came before the freeze
*Noted 05.11.2026*

**Resolved 22.12.2026:** the language is frozen, so nothing is left to carry over. The rule above still holds for anyone who changes a rule later.

The spec planned the port for after the DSL freeze; Artem asked for it now, to try the prototype. So every change to the language now has to reach C++ as well:
- **Words, ranges, structure:** come from the generated schema and grammar. After editing `vocab.py` or `schema_gen.py`, run `harness.dsl.schema_gen`, `harness.dsl.docs_gen`, `harness.dsl.grammar_gen` and `harness.export_game`.
- **L2 rules and salvage logic** (`semantic.py`, `salvage.py`): exist twice. Change `SpellValidatorSemantic.cpp` / `SpellValidatorSalvage.cpp` too.
- **After any of it:** `python -m harness.parity_export`, then the automation test `AbilityLab.Spell.Validator.Parity` (see C-23). It compares both validators on about 4500 texts (4532 on 11.11.), the potential body count included; pytest fails if the file is stale.
- **Not compared:** the message texts of issues. Rule ids and paths are.

### C-26 – Free decoding almost always wraps its answer in a code fence
*Found 04.11.2026 (first real run, Gemma 3 4B)*

**Resolved 22.12.2026:** as planned, both fence policies are computed from the same outputs. The main figures count an answer as correct only without fence stripping; stripping is reported as sensitivity (O14).

- **What happened:** 35 of 36 free outputs from Gemma 3 are fenced, although the prompt forbids it and the examples show none. It's model-specific: Gemma 4 12B 9 of 36, Gemma 4 E4B and Nemotron none.
- **Effect:** with strict L0, free decoding on Gemma 3 scores 0 %. With the fence removed: L0 94 %, L1 36 %, L2 36 % in the first run.
- **Handled by:** the fence policy (`run.py --fence reject|strip`, `harness.reevaluate`, spec §7.1). **For the thesis:** always state which policy a number uses, and report both.
- **Don't fix it in the prompt per model:** prompting is held fixed across configurations (spec §2). Other models may behave differently.

### C-27 – Validity says nothing about content
*Found 04.11.2026 (first real run, Gemma 3 4B)*

**Resolved 22.12.2026:** the corpus has a checklist and a reference program per description, and fit is the main measure of content (O1, O2). A blind hand rating of 60 answers agrees with the checklist in 80 % of the cases (O18).

Valid programs can still miss the point: asked for a wall, Gemma built a `zone` instead of a `barrier`; a lightning bolt got `gravity: 1` and `direction: toward_subject`. L0–L2 can't see that. FF3's fidelity comparison needs reference programs for the evaluation corpus (TED against a reference). Consider reviewing the few-shot examples and vocabulary doc before the freeze, since they're what the model learns from. Details: `docs/findings/iteration-0-first-run.md`.

### C-31 – Models that think first
*Found 04.11.2026*

**Resolved 22.12.2026:** all counted runs used `--reasoning off`, except E3, which measured thinking on purpose with Qwen3.5-9B. The hosted models of E4 always reason; that is named as a difference (O24).

Gemma 4 and Nemotron reason in hidden text before answering, unless told not to. With the server's default, Nemotron and Gemma 4 12B used up the 1024-token limit and returned empty answers in half to nearly all of the calls, so they looked far worse and slower than they are. **Always** start the server with `--reasoning off` (the start script does), and check that `reasoning_chars` is 0 in every log. The logs from 19:00–19:58 on 04.11. (`20261104-190043`, `-191343`, `-192424`) were made with thinking on: not comparable with the others, but useful if thinking itself ever becomes a factor.

**Since 11.11.2026 thinking is a run parameter** (`harness.run --thinking on`, `start-llama-server.ps1 -Reasoning on`). Off stays the study's setting. What to know:
- **The server decides, the request asks.** The harness sends `enable_thinking` with every call and logs `thinking` (asked) next to `reasoning_chars` (done); the summary flags a mismatch. Start the server with the matching `--reasoning`.
- **Under constrained decoding the grammar has to leave room:** it allows free text up to the model's closing tag, then the spell (`grammar_gen.with_thinking`, `--thinking-end`, default `</think>`). The tag is the template's: right for Qwen, Nemotron and DeepSeek-style models, **not tried on Gemma 4**, which uses another format.
- **The game doesn't think.** It sends the plain grammar. A server started with `--reasoning on` would make a thinking model write the spell into its thinking, and every spell would fizzle at L0.
- **First results** (Qwen3.5-9B, `docs/findings/qwen3.5-and-thinking.md`): 8 of 69 harder spells ran out of the 4096 tokens while thinking, median 12.5 s instead of 2.8 s. If thinking becomes a factor, the token limit and the context size become part of it.

### C-07 – Units differ between DSL and engine
*Noted 30.10.2026*

**Resolved 22.12.2026:** the interpreter converts in one function, `ToCm` in `SpellInterpreter.cpp`.

The DSL uses metres, seconds and m/s; Unreal uses centimetres. The interpreter has to convert, in one place only.

### C-08 – AD-01 record is not in the repo
*Noted 30.10.2026*

**Resolved 22.12.2026:** the record stays outside the repository. Its content is in `docs/spell-dsl-spec.md`, §2 (AD-01), and the thesis doesn't cite the original file.

`AD01-dsl-abstraction-level.md` lives in the claude.ai project. Its gist ("middle ground" complexity) is summarised in spec §2. If the thesis cites it as an appendix or design record, export it into the repo.

### C-12 – Constrained decoding fixes the key order
*Found 30.10.2026 (llama.cpp source, `_build_object_rule`)*

**Resolved 22.12.2026:** the key order comes from our own grammar since v0.3.1, and a test checks every fixture against it.

- **Rule (llama.cpp's own grammar from a schema):** an object's keys come out as required keys first, then optional keys, each group in schema order. Since 08.11. we send our own grammar instead (see below).
- **Effect:** few-shot examples and fixtures should use the same order (the fixtures in `data/fixtures/valid` do). Otherwise the free and constrained modes see examples that the grammar itself could never produce.
- **Comparison:** the canonical form sorts keys, so order never counts as a difference.
- **Since v0.3.1 (11.11.2026) the order is ours:** the game and the harness send our own grammar (`grammar_gen.py`), which writes keys in the schema's order. So `on_near` and `on_enter` have their `filter` before `do`, and a `ray` or `burst` its optional fields before its event. `test_constrained_decoding_can_write_every_fixture` checks every fixture against the grammar with a small matcher (`harness/tests/gbnf_match.py`). It found that `elden_sorcery6`, written with `filter` first, could never have been produced under the old order.

### C-36 – Packaging on the development machine
*Found 05.11.2026*

**Resolved 22.12.2026:** packaging works, and the package used for E5 was built this way. The two unexplained stalls were not investigated further.

- **IncrediBuild is installed without a licence.** Unreal's shader compiling hands work to it by default, and a cook stalled for 15 minutes before falling back to local workers (`No shader compile worker state change in 900 seconds`). `r.XGEController.Enabled=0` in `DefaultEngine.ini` turns that off. This is separate from `BuildConfiguration.xml`, which only covers UnrealBuildTool. Uninstalling IncrediBuild would also settle it; that's for Artem to decide.
- **The MCP toolsets switch on the GameFeatures plugin,** which logs an error without a `GameFeatureData` rule, and an error makes the cook fail. The rule is in `DefaultGame.ini`.
- **Unexplained: the process hung after a finished cook.** The cook wrote `Exiting ShaderCompilingThread` and then nothing for 42 minutes. If it happens again: the cook is done, so stop it and run `package-game.ps1 -SkipCook`.
- **Unexplained: one file took 15 minutes to compile,** with `cl.exe` almost idle (9 s of CPU in 10 minutes), against 3 minutes for 25 actions earlier that evening. Possibly the slow F: disk, not checked.
- ~~Not verified: a full cook with these fixes~~ *Verified 08.11.:* a full cook with the Niagara Examples Pack took 7 minutes in all (the editor had compiled the shaders), no stall.
- **The game target uses unity builds, the editor target didn't group the same files:** two file-local helpers with the same name in different `.cpp` files compile in the editor and fail when packaging. Give file-local helpers distinct names.
- **Also packaged:** the MCP plugins get mounted in the game too. No server shows up in the log, but this wasn't examined further.
- **On C::** the cooked packages live in Unreal's Zen store under `%LOCALAPPDATA%\UnrealEngine\Common\Zen`, about 2 GB.

### C-24 – Adaptive unity and commits
*Noted 04.11.2026*

**Resolved 22.12.2026:** a note on build times for the development machine, nothing to fix.

Adaptive unity is back on (`%APPDATA%\Unreal Engine\UnrealBuildTool\BuildConfiguration.xml`). Uncommitted files compile on their own, which is fast: 44–90 s against 540–700 s for rebuilding everything. After a commit they return to the shared unit, so the first build after a commit is slow again.

### C-42 – The API baseline is built but untried against a real provider
*Noted 11.11.2026 · Resolved 15.12.2026: tried on OpenRouter (GPT-6 Luna, then one call each to GPT-6.2 Sol and Gemini 4 Neon, all valid). Provider, model names, reasoning setting and what differs are in `experiments/decisions.md` (Decided 15.12., O24, O25); the backend changes in `CHANGELOG.md`. The key now also comes from the git-ignored `.env`. Strict mode stays untried: E4 runs free mode only.*

`harness.run --backend api --url <base> --api-model <name>` talks to any OpenAI-style chat completions API (`harness/backends/openai_api.py`). So far it has only run against llama-server's own OpenAI endpoint; no provider or key has been chosen.
- **The key** comes from an environment variable (`--api-key-env`, default `OPENAI_API_KEY`) and is never logged. Prompts hold no personal data.
- **Constrained isn't the same as locally:** APIs take no grammar, so the schema goes as structured output, `strict: false` by default. OpenAI's strict mode accepts no `oneOf` and wants every key required, so our schema would need a converted form for it; `--api-strict` asks for strict mode anyway, and a provider may reject the schema. Whatever a provider enforces, report it; the log records `constraint` per call.
- **Also differs:** the seed is best effort, prompt caching is the provider's, thinking is `reasoning_effort` and usually comes back as `reasoning_tokens` without text, and the time includes the network. FF1's VRAM and frame rate don't apply.
- **Before the runs that count:** pick providers and dated model snapshots, and note access dates.

### C-39 – The spec file still describes v0.2
*Noted 08.11.2026 · Resolved 11.11.2026: rewritten as `docs/spell-dsl-spec.md` for v0.3.1, with the old section numbers, so references such as "spec §4.3" in the code still fit.*

`spell-dsl-v0-handover.md` has a v0.3 header that says what superseded what, but its sections 3, 4 and 7 still describe v0.2. Rewrite it at the DSL freeze, so the thesis can cite one document for the language.

### C-38 – Next: the vocabulary and the structure of the DSL
*Raised by Artem, 05.11.2026 · Resolved 11.11.2026: DSL v0.3 (Iteration 3) and v0.3.1 (Iteration 4), see `CHANGELOG.md`. The temperature point moved to C-43.*

- **The vocabulary feels limited:** while playing, he had to think about which "symbols" exist and what's possible, instead of just describing a spell. So expand the repertoire.
- **Rethink how the DSL is structured.** Maybe a different structure helps a local model write correct spells more reliably. C-37 and C-29 are the starting points: `occupants_without_zone` and `subject_unavailable` are rules a model keeps breaking.
- **Both change what the experiments measure,** so they have to come before the freeze (≈ mid-November). Every change also has to reach the C++ validator (C-33).
- **Threat to validity (Artem, 07.11.):** the results depend on the DSL, so they don't by themselves say whether local models are good enough. A much better DSL could give very different numbers. Gemma 3 4B scores 98–100 % with Drake & Dong and 75 % with us, because they count syntax only. Analysis and options: `docs/findings/dsl-comparison-drake-dong.md`.
- **Elden Ring-style spells (Artem, 07.11.):** 11 of his 12 broken down in `docs/findings/elden-ring-vocabulary-breakdown.md`. They fit v0.3's architecture with new words and fields, and no new L2 rules. Biggest additions: `look`, tag `Attack`, anchor `nearest`. To be used for his remaining v0.3 decisions.
- **Artem's decisions on v0.3 (07.11.), recorded in `docs/dsl-v0.3-draft.md`:** events as fields and targets by context (watch whether this restricts us later), `area`, `burst` for now, the engine handles `required_filter`, sub-spells inherit the style, depth 2, and the additions in two steps. **Numbers are not restricted to lists:** the model picks them within v0.2's ranges, and numbers out of range are capped (see below). **Whether `area` and `occupants` include the caster depends on the effect.** Not implemented yet: only the prototype has these.
- **Step 1 of the additions, the structure with free numbers (07.11., development data):** on the dev set, constrained validity is 36, 33, 34, 36 of 36 (Gemma 3, Nemotron, E4B, 12B). Numbers caused 10 rejections in 288 constrained programs, none extreme, and all of those spells would run if capped. `entity_budget` rejects more: 12 of 144 depth-2 programs. To watch: the `offset` limit of ±10 is too low for "from the sky".
- **Step 2, the new words (07.11., development data):** the Elden Ring additions plus `invisible`, `poisoned`, `poison`, `wind` and `offset` up to ±50. Constrained validity on the dev set is 36, 31, 36, 31 of 36; on the 11 Elden Ring spells it's 33, 27, 27, 29 of 33. **32 of 33 L1 rejections are numbers, and all 32 pass when capped.** Some were now ridiculous (radius 200, 1000 s). `look` is used everywhere because the few-shot examples show it, while new structure (`nearest`, `Attack`, filter on `on_enter`, projectile `radius`) is rarely used. Gemma 4 12B hit the 1024-token limit twice. Open: how to teach new words without making the test spells dependent on the examples.
- **Few-shot bias (Artem, 07.11.):** a run without examples (`docs/dsl-v0.3-draft.md`) keeps validity about the same, but Gemma 3 and Nemotron lose depth 2 almost entirely, programs get twice as long and slower, and `look` nearly disappears while new structure is used somewhat more. The examples are a design choice with real effects, to be reported. **Decided (Artem, 08.11.): keep them, trimmed:** `look` in two of six examples. That cut `look` roughly in half without losing validity or depth. **Output length:** without examples, models indent their JSON, and whitespace is about half of what they write. **Tried 08.11.:** a grammar without whitespace (`drafts/dsl-v0.3/gbnf.py`, `try_models.py --compact`) cuts the median time per spell from 4.3 to 2.4 s (Gemma 3), from 4.2 to 2.2 s (E4B) and from 6.6 to 5.0 s (12B), with no visible loss in validity or depth. Nemotron, which already wrote compact JSON, is unchanged. **Adopted by Artem (08.11.).** For the implementation: generate the grammar with the schema, export it to the game, and have the game send it instead of the schema. Report it in the thesis as part of the setup, since it changes FF1's numbers. **Temperature (0.7 since the start) was never tested:** in 0–2 of 23 descriptions were the three attempts the same program, which matters for FF2.
- **Capping numbers (decided by Artem, 07.11.):** a number out of range is set to the nearest limit before validation, instead of rejecting the program. In the prototype: `drafts/dsl-v0.3/cap.py`. With it, step 2's constrained validity is 36, 35, 36, 36 of 36 on the dev set and 33, 32, 31, 33 of 33 on the Elden Ring spells. What's left is mostly `entity_budget` (16). **For the implementation:** both validators (C-33), before the canonical form, and the game should log it. **For the thesis:** report how often capping happened, because it hides nonsense numbers and can change what a spell does.
- **Draft v0.3 (07.11.):** `docs/dsl-v0.3-draft.md` moves 10 of the 12 L2 rules into the schema or the engine. Constrained validity on the dev set then rose to 36 of 36 on all four models with lists of numbers, largely by construction, which makes a fidelity measure essential. On 12 spells that need depth 2, the models reach it in 12 to 32 of 36 attempts, and by my reading only Gemma 4 12B mostly builds what was asked. The few-shot examples visibly shape the answers.

### C-37 – Most spells fizzle when played by hand
*Found 05.11.2026 by Artem · Resolved 08.11.2026 by DSL v0.3: every rule named here is part of the schema now or gone (`occupants_without_zone` became `area`). Constrained validity is 97–100 % on all five models since (11.11.). The open to-dos moved to C-43.*

Gemma 3 4B, 7 descriptions, **1 valid, 6 fizzled.** The dev set gave 75 % for this model, so 1 of 7 stands out, though 7 attempts are few. All six failures are L2 rules; constrained decoding can't catch those:

| Rule | Programs (of 6, one can break several) | What the model does |
|---|---|---|
| `occupants_without_zone` | 3 | A projectile's `hit` acts on `occupants`, without spawning a zone. `occupants` needs a zone |
| `subject_unavailable` | 3 | Uses `subject` on an event that has none, here `start` |
| `nearest_range` | 1 | `nearest` without its `range` |

The descriptions were: a bolt that splits on impact, a beam sticking to an enemy, a fireball raining smaller ones, a strong push, and twice a "random spell called schmock". Several resemble the dev set's level 3, where this model reaches 50 %, not the 100 % of level 1 that lifts the average.

**`occupants_without_zone` won't go away with another model.** Programs breaking it, of 36 constrained calls on the dev set (see also C-29): Gemma 3 4B 7 of 9 failed programs, Nemotron 6 of 24, Gemma 4 E4B 9 of 15, Gemma 4 12B 6 of 8. It is the top failure on three of the four and second on Nemotron.

**Gemma 4 12B next to the game** (one windowed `-SpellForgeTest`, 1280×720, 12 descriptions): **12 of 12 valid,** among them the wall and the fireball that Gemma 3 fizzled on in an earlier run. These descriptions are simpler than Artem's, so this doesn't show how 12B does on his. Speed: 5–12 tokens/s, 5–71 s per spell. Memory is at the limit: up to 11.9 of 12.3 GB VRAM, and free system RAM read as low as 11 MB, so other programs and a larger window may slow it down or push it over. It's a good choice for showing the game, not settled for anything else.

**Gemma 4 12B played by hand** (same evening, 7 of Artem's descriptions): **5 valid, 2 fizzled,** one each on `occupants_without_zone` and `formation_count`. 4–6 tokens/s, 17–90 s per spell. Artem found the result surprisingly good, especially "a spell that lets one hover over ground for a moment" and the way "shotgun" came out. Log: `runs/game-20261105-gemma-4-12b-played-by-hand.log`. Few attempts, and not the same descriptions as with Gemma 3, so no comparison.

**Two more sessions on 06.11** (15 descriptions, short ones like "explode" or "fire"): 3 valid, 1 salvaged, 11 fizzled. The game doesn't log the model. Prompt size and compact output point to Nemotron 3 Nano 4B, which is an inference. Over all 22 spells since switching away from Gemma 3, every one of the 13 fizzles was L2 only: `occupants_without_zone` 5, `required_filter` 4, `anchor_context` 3, `event_body` 2, `nearest_range` 2, and one each of `subject_unavailable`, `formation_count`, `burst_zone_events`.

**Valid doesn't mean it works.** "fart" gave a ray with no triggers: valid, and it does nothing. "push away everything around myself" gave a zone that slows. "surround myself with light" was salvaged into an orb that changes its own mass. L2 doesn't look for this, so validity alone overstates success. Comparison with Drake & Dong: `docs/findings/dsl-comparison-drake-dong.md`.

**To do:** the game should log which model answered.

**To decide later:**
- Is this a gap in the language? "Explode on impact" is what models write, and it's natural. Options: let `hit` affect its surroundings, or teach the spawned zone better in the prompt and few-shots. Belongs with C-29, before the freeze.
- Should L3 repair it? Today nothing does, and a repair that spawns a zone would change what the program means.
- The 75 % is an average over three levels, and nobody has checked yet which level real players type. Relevant for the evaluation corpus.

### C-29 – Open points from the first run
*Found 04.11.2026 · Resolved 08.–11.11.2026 by v0.3 and v0.3.1: `toward_subject` on bodies is gone (only `forward`, `up`, `down`), orbs follow with `follows_anchor`, `tags` means "any of", the few-shot examples were rewritten (seven since 11.11.), the grammar has no whitespace, and `area` replaced the zone hop. The points about the study design moved to C-43; extended salvage was not taken up.*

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

### C-21 – Camera hides the aim point
*Noted 04.11.2026 (Artem) · Resolved 08.11.2026: over-the-shoulder camera, set by `USpellLabSubsystem`.*

The player model stands in the middle of the screen, in front of the aim dot, and spells start from the character while the aim comes from the camera behind it. **To do:** move the camera slightly sideways (over-the-shoulder).

### C-10 – Scope: vocabulary size vs. 4B model and UE time box
*Noted 30.10.2026 · Superseded 07.11.2026: Artem decided to grow the vocabulary (C-38, v0.3 step 2). The prompt grew to about 3,200 tokens with no visible slowdown; the interpreter covers all of v0.3.1, with the gaps in C-34.*

- **Prompt and model:** every extra verb makes the prompt longer and gives small models more ways to fail. Keep the vocabulary at roughly the v0.1 size until the DSL freeze (≈ mid-November).
- **UE interpreter:** it is time-boxed (~30 h) and only needs a subset at first (projectile, zone, damage, impulse, one state; see spec §9 "After Iteration 0"). The rest is a limitation, not a failure.

### C-05 – `set_motion` is still open but already used
*Noted 30.10.2026 · Resolved 07.11.2026: both stay. v0.3, decided by Artem, keeps `set_motion` (projectiles only) and `kill` (on creatures only, decision 5).*

Spec §8 Q1 (`set_motion` vs. despawn/respawn) is undecided, yet the *Orbiting Blades* example uses `set_motion`. Decide before the DSL freeze.

*Update 30.10. (step 1):* `set_motion` and `kill` (§8 Q2, also open) are both **in** `vocab.py` provisionally, so the examples that use them (Orbiting Blades, Avada Kedavra) validate. If either gets dropped, remove it there and delete the affected fixture.

### C-02 – The grammar ignores conditional schema rules (`if/then`)
*Found 30.10.2026 · Resolved 08.11.2026 by v0.3: the schema has no conditional rules any more. The one from the example became its own body (`burst`), and L2 keeps only `no_effect`.*

Rules of the form "if X, then Y" can't be enforced by the grammar, e.g. "a zone with `duration: 0` may only use `start`". They belong in L2 (semantic validator) and are therefore also not guaranteed under constrained decoding.

### C-41 – Found in the review of 10.11.: two engine slips, and a proposal for small DSL fixes
*Noted 10.11.2026 · Resolved 11.11.2026: Artem decided all five items as recommended, with a more distant few-shot example; implemented as v0.3.1 (`docs/dsl-v0.3.1-draft.md`, `CHANGELOG.md`).*

- **An orbiting projectile without `lifetime` never ends.** `SpellProjectile.cpp` leaves `Tick` in the orbit case before the `max_range` check, and `max_range` is the distance from the start point, which a circle never leaves. 45 of 47 orbiting projectiles in the v0.3 trial logs have no `lifetime`.
- **A body at `aim_point` with `follows_anchor` slides along with the crosshair.** It's placed at the aim point again on every tick. "A stone wall where I'm aiming" follows in 6 of 12 attempts in the logs.
- **The proposal** covers these two, a writable `forward` direction, `filter` before `do` in the key order, the entity budget as an engine limit, and an orbit example. Development data throughout.


- **Outcome:** `max_range` counts the path flown, so an orbit ends; bodies at `aim_point` don't follow; the rest as proposed.

### C-14 – The entity budget check is an estimate
*Noted 01.11.2026 (step 2) · Resolved 11.11.2026 (v0.3.1, item 3)*

- **What L2 does:** rule `entity_budget` computes an upper bound of the bodies a cast can create:
  - each body counts once per `count`;
  - `every` fires lifespan ÷ interval times;
  - a projectile `hit` fires 1 + pierce + bounce times;
  - every other event fires once.
- **The gap:** `enter` is counted once, although it fires for every entity that enters. A zone that spawns on `enter` can therefore exceed the budget at runtime.
- **Consequence:** the engine must enforce the budget itself (spec §5.4), and L2 only rejects programs that are certain to exceed it.
- **Not done yet (05.11.):** the game now runs what a model wrote, and the interpreter has no runtime budget. In the test level there are few entities to enter a zone, so it's unlikely to matter yet.


- **Outcome:** the engine caps live bodies per caster at `vocab.ENTITY_BUDGET` (32); a body over the limit isn't created and the game says so. L2 no longer rejects; both validators report the potential body count (`bodies`) with every validation, so the thesis can say how many programs could reach the cap.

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
