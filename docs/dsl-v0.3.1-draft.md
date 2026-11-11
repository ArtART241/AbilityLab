# Spell DSL v0.3.1: small fixes before the freeze (draft for review)

*10.11.2026. **Decided by Artem on 11.11.: all five as recommended, with one change to item 4b** (see "Decisions" at the end). Compared to: v0.3 as on `main` (tag `iteration-3`).*

The aim is to remove a few places where the language or the engine pushes a model into a wrong spell, without adding concepts. Only item 1 adds a word. Items 3, 4a and 5 change what the engine does, not what can be written.

## Where the evidence comes from

- **696 constrained outputs** from the v0.3 trial logs: `runs/draft-v03-step2-dev-*`, `draft-v03-trimmed-depth2-*` and `draft-v03-compact-depth2-*`, four models. Checked again with today's validator: 659 valid, 35 `entity_budget`, 2 `no_effect`. The trimmed and compact runs use the same descriptions and seeds, so they aren't independent of each other. **Development data, not a measurement.**
- **The play logs** of 08.11. and 09.11. in the packaged game (`F:\AbilityLabPackaged\...\Saved\Logs`).
- **Reading the code.** No model was run for this draft, so every "this should help" below is untested.

## Overview

| # | Change | Language | Engine | My recommendation |
|---|---|---|---|---|
| 1 | `forward` can be written as a `direction` | One word | 2 lines | Yes |
| 2 | Conditions come before actions in the key order | Order only | None | Yes |
| 3 | The entity budget becomes an engine limit; L2 only reports the number | One rule less | A cap on live bodies | Yes |
| 4 | Orbiting: a projectile's range counts the path flown; one more few-shot example | None | A few lines | Yes to both |
| 5 | `follows_anchor` only follows the caster | None | 1 line | Yes |

## 1. `forward` as a direction

**Problem.** A body's `direction` is `up`, `down` or left out. Under the grammar, a model that has started writing `"direction":` can only finish with `up` or `down`, even if it meant "forward".

**Evidence.** 34 of the 696 programs have a `direction`, and 27 of those say `up`:

| Description | `up` | `down` | Fits? |
|---|---|---|---|
| "create a ring that flies forward a pushes everything away…" | 8 | 0 | No |
| "Fire an ice spear. When it hits…" | 5 | 0 | No |
| "throw a magic bomb in an arc" | 5 | 0 | Arguably |
| "…strike a magic bolt from behind into the enemy" | 2 | 3 | Unclear |
| Storm, thorns, meteor (spawned bodies) | 5 | 3 | Mixed |
| Others | 2 | 1 | – |

In play: "wave of fire moving forward" flew `up`. It's 5 % of the programs, but each one is a spell that goes into the sky.

**Proposal.** `BODY_DIRECTIONS = ("forward", "up", "down")`. `forward` means exactly what leaving the field out means, and the canonical form drops `"direction": "forward"`, so both count as the same program for FF2.

**This goes against "no explicit defaults"** (v0.3 draft, "Other simplifications"), for this one field. The reason: under a grammar, a word list without its default is a trap, and the canonical form already makes the two spellings equal.

**The word.** `forward` matches `offset.forward` and what players type. `impulse` uses `view` for the same idea. I'd take `forward`.

**Where.**
- `vocab.py`: one line. `prompts/vocab_doc.template.md`: "(default: forward, where the caster looks)".
- `canonical.py`: drop `direction: forward`, with a test.
- `SpellInterpreter.cpp`, `BodyDirection`: treat `forward` like `view`. Without this, an unknown name falls through to the parent's facing.
- Regenerate, `parity_export`. The C++ validator reads the schema and needs no code. The game has no canonical form.

**Check.** Run the ring and the ice spear on all four models and count `up`.

## 2. Conditions before actions

**Problem.** The grammar writes required keys first, then optional ones. So `on_near` is `{ range, do, filter? }`: the model must write every action before it can say what the trigger reacts to. By then it has usually put the filter on an effect instead, and the trigger fires for anything.

**Evidence.** Of 223 `on_near` and `on_enter` triggers in the logs:

| | Count |
|---|---|
| Filter on the trigger | 37 |
| Filter only on an effect that targets `subject` | 25 |
| Spawns something, with no filter on the trigger | 46 |

In play, both "orb that sucks in enemy attacks" spells put `Attack` on the effect, and the trigger went off on a dummy (C-40).

**Why it's ours to change.** C-12 gave llama.cpp's converter as the reason for "required first". Since 08.11. the grammar comes from `grammar_gen.py`, so the order is our choice.

**Proposal.**
- `on_near: { range, filter?, do }` and `on_enter: { filter?, do }`.
- **Also, as a separate yes or no:** on `ray` and `burst`, the optional fields before the required event, so a body says what it is before what it does: `ray: { at, range, direction?, look?, on_hit }`, `burst: { at, shape, falloff?, look?, on_start }`.

**Where.**
- `schema_gen.py`: `obj()` gets a way to state the key order, about 5 lines.
- `grammar_gen.py`, `object()`: write keys in the schema's order. Optional keys before the first required key carry a comma after them, all others a comma before them. About 15 lines.
- Fixtures: `spark_trap` (a few-shot example), `elden_sorcery8` and `orbiting_blades` get `filter` before `do`. With the second part, also `incendio`, `elden_sorcery4`, `elden_incantation3`.
- A new test: every valid fixture has a key order the grammar can write. There is none today, and `elden_sorcery6` already has `filter` before `do`, which the current grammar couldn't produce.
- The validators ignore key order. The game gets the grammar through `export_game`. Update C-12.

**What I can't promise.** Models did write the trailing filter 37 times, so today's order makes it less likely, not impossible. How much this helps needs a run.

**Risk.** The grammar is hand-built. Check as on 08.11.: Nemotron as the control, and every output still goes through the schema.

## 3. The entity budget becomes an engine limit

**Problem.** Three things don't fit together:
- Spec §5.4 says "max 32 **live** spell bodies per cast".
- L2 counts every body a spell **ever** creates, and rejects above 32.
- The interpreter has no limit at all (C-14: "the engine must enforce the budget itself").

So a storm that drops one bolt a second for 20 seconds is rejected at 61 bodies, though only a handful exist at once, while nothing stops a spell that slips past the estimate.

**Evidence.** `entity_budget` is 35 of the 37 rejections in the logs:

| Description | Rejected |
|---|---|
| Storm cloud that drops a bolt every second | 16 |
| Healing spring that sends out a bubble every two seconds | 8 |
| Mines, thorns, many strings (3 each) | 9 |
| Swords, splitting fireball | 2 |

In play on 08.11., both fizzles were this rule: "defensive fireorbs circling around the player" (61) and "orbiting lightning" (62).

**Proposal.**
- **Engine:** before a body is created, count the caster's live spell bodies. At 32, the new body isn't created and the game reports it. `runtime.json` already carries the number.
  - **DECISION to make:** skip the new body, or remove the oldest? Skipping is simpler.
  - **DECISION to make:** per caster or per cast? Per caster needs no cast id carried through spawns, and there is one caster.
- **L2:** `entity_budget` no longer rejects. The validator still computes the number and returns it (`potential_bodies`), so the logs and the thesis can say how many programs could exceed the limit.

**Alternatives.** Keep the rule and estimate live bodies instead: more rule code, twice, and still an estimate. Or leave it as it is.

**What it means for the numbers.** L2 keeps one rule, `no_effect`. On these logs constrained validity would be 694 of 696. That was nearly true already, and it makes the fidelity measure even more necessary. In the thesis: the budget moved from a rule of the language to a limit of the engine, and how often it would have applied is reported.

**Where.**
- `semantic.py`, `validate.py` (the number in the result), tests. The invalid fixture `L2__entity_budget__too_many_pulses.json` becomes a valid one or goes.
- `SpellValidatorSemantic.cpp`: the same. Then `parity_export` and the parity test: 35 and more verdicts change.
- `SpellInterpreter.cpp`, `CreateBody`: the count. As far as I read, every projectile and lasting body registers its trigger component in `USpellTriggerComponent::LiveComponents`, so this is a loop over that list, about 10 lines.

## 4. Orbiting spells

**Problem.** "Things that circle me and attack what comes near" is one of the spells players ask for most, and it never comes out right.

**Evidence.**
- `dev_daggers`: 0 of 12 attempts use the intended `on_near` → `set_motion`, though it exists as the fixture `orbiting_blades`.
- Play, four attempts: two hit the budget, one switched to `seek` every 0.1 s and so never orbited, one did its damage once at the start.
- 45 of the 47 orbiting projectiles in the logs have no `lifetime`.

### 4a. An orbiting projectile without `lifetime` never ends (engine)

`SpellProjectile.cpp` leaves `Tick` in the orbit case before it checks `max_range`, and it measures `max_range` as the distance from the start point, which a circle never leaves. The body stays until the level resets. L2's estimate assumes `max_range / speed` seconds.

**Proposal.** `max_range` counts the **path flown**, in every motion. Then an orbit ends too, and "when its time or range runs out" holds for every projectile. Straight flight is unchanged. A bouncing projectile ends a little earlier than today, and a returning one can run out on its way back if `max_range` is less than twice its `after_distance`.

**Alternative.** A fixed default lifetime for orbiting projectiles, such as 20 s. Two lines, but one more special case to explain.

### 4b. A seventh few-shot example

`orbiting_blades`, with a description like: *"Five glowing blades circle around me for twenty seconds. When an enemy comes close, the blades fly at it and cut it."*

- **Cost:** about 180 tokens; the prompt goes from about 2,920 to about 3,100. The prompt hash changes.
- **What it does to the dev set:** `dev_daggers` then tests whether a model recalls an example, not whether it composes. Say so wherever it's reported, or take it out of the dev set. For the evaluation corpus: no description should paraphrase a few-shot example.
- **Alternative:** replace an example instead of adding one. I'd add.

### 4c. One line in the prompt

For `orbit`: "`speed` is how fast it flies once it leaves the orbit". In play, "5 orbiting lightning orbs" got `speed: 0`.

## 5. `follows_anchor` only follows the caster

**Problem.** A body at `aim_point` with `follows_anchor` is placed at the aim point again on every tick (`SpellBody.cpp`, `Tick`). A wall "where I'm aiming" then slides along with the crosshair.

**Evidence.** `follows_anchor` by anchor, in the logs:

| Anchor | Barrier | Zone | Orb |
|---|---|---|---|
| `caster`, `wand_tip` | 5 of 12 | 9 of 27 | 18 of 68 |
| `aim_point` | **6 of 14** | **16 of 34** | 0 of 44 |
| `this` (already ignored) | 5 of 28 | 14 of 172 | 7 of 84 |

"A stone wall where I'm aiming" follows in 6 of 12 attempts.

**What this doesn't fix.** In play, "rock wall, stopping enemy attacks" and the "wall that absorbs enemy attacks" also followed, but both were placed at `wand_tip`. A wall at the caster that follows is a legitimate spell (Protego), so no engine rule can tell those apart. That part is a model slip, possibly copied from the Protego example.

**Proposal.** An engine rule, next to the one that exists for `this` and `nearest`: `aim_point` is where the caster aimed when the body appeared, and isn't followed. One line. In the prompt: "`follows_anchor`: it moves with the caster".

**Also, as a separate yes or no:** the canonical form drops `follows_anchor` where the anchor isn't `caster` or `wand_tip`, so a flag that does nothing doesn't count as a difference in FF2. Python only.

**What gets lost.** A body steered by the aim, like a spotlight. The Elden Ring stream uses the `caster` anchor and isn't affected. No fixture uses `aim_point` with `follows_anchor`.

**Not proposed: letting flags say `false`.** The logs can't show whether models would write it, and the engine rule removes the visible damage without touching the language.

## Left out on purpose

| Idea | Why not now |
|---|---|
| "Then": a `wait` action, or `on_after` on `burst` | "Lift, then slam" can be said today as a zone with `on_start` and `on_after`; models pick `burst`. A `wait` would be a second way to say `on_after`, and the interpreter's contexts only live while a trigger runs. A limitation to report |
| A body that ends itself: a mine stays after `on_near`, a split fireball flies on | The cheapest form is an action like `{ "end": true }`. But new structure taught only in the prompt text is rarely used (step 2), and there's no room for another example. **The first candidate if you want one more word** |
| Fewer `blocks` words | 9 different combinations in 54 barriers, and blocking `spells` and `zones` isn't implemented. Changing it touches fixtures and the interpreter. Report it as noise in FF2 |
| `orb` with `area` against `zone` with `occupants` | Two ways to build an aura. Too deep to change now; a limitation |
| A stricter number grammar (no exponent, no minus) | Capping already handles it; no verdict changes |

Two engine notes that aren't language questions, for `CAVEATS.md` when they matter: `nearest` can pick the caster, and `on_enter` doesn't fire again for something that leaves and comes back.

## Order, if you say yes

Each its own commit, C++ with the editor closed:

1. Item 5 (one line, C++).
2. Item 1 (`forward`).
3. Item 3 (budget): Python, C++ validator, parity, interpreter.
4. Item 4a (range as path flown).
5. Item 2 (key order): generators, fixtures, the new test.
6. Items 4b and 4c (example and prompt line).
7. One run of the dev set and the depth-2 set on all four models, **through `harness.run`**. So far every v0.3 number comes from the prototype script `try_models.py`; this would be the first log from the pipeline the experiments will use.
8. Freeze: tag, rewrite the spec file (C-39).

None of the C++ changes touches `SpellComponents.h`, so the builds should be the short kind.

**Pieces you could write yourself**, with me reviewing: item 5 (one condition), item 4a (adding up the path), and the count in item 3.

## Decisions

| # | Question | My recommendation | Artem |
|---|---|---|---|
| 1 | `forward` as a writable direction, dropped by the canonical form? | Yes, with the word `forward` | Yes |
| 2a | `filter` before `do` on `on_near` and `on_enter`? | Yes | Yes |
| 2b | Optional fields before the event on `ray` and `burst`? | Yes | Yes |
| 3a | A cap on live bodies in the engine? Skip the new body or remove the oldest? Per caster or per cast? | Yes; skip; per caster | Yes; skip; per caster |
| 3b | `entity_budget` stops rejecting and is reported as a number? | Yes | Yes |
| 4a | `max_range` counts the path flown, or a default lifetime for orbits? | Path flown | Path flown |
| 4b | `orbiting_blades` as a seventh example? What happens to `dev_daggers`? | Add; keep `dev_daggers` and say what it tests | **A seventh example, but not `orbiting_blades`:** one as distant as possible from the test spells, so `dev_daggers` tests composing, not recalling. See below |
| 4c | The prompt line about `speed` in an orbit? | Yes | Yes |
| 5a | Bodies at `aim_point` don't follow? | Yes | Yes |
| 5b | The canonical form drops a `follows_anchor` that does nothing? | Yes | Yes |
| 6 | One more word for a body that ends itself? | Leave it out | Left out |

### The seventh example (decision 4b)

Artem, 11.11.: add an example, but as distant as possible from the spells it should help with, so that a model has to compose rather than recall. The fixture is `firefly_lullaby`:

> *"Three fireflies circle the spot I point at for fifteen seconds. When a creature wanders close, they dart at it and put it to sleep."*

It teaches the same structure as `orbiting_blades`: a `ring` formation, an `orbit` motion with a `lifetime`, `on_near` with its `filter` before `do`, and `set_motion` to `seek`. Everything around that structure is chosen to differ from the test spells:

| | `firefly_lullaby` | The spells it should help with |
|---|---|---|
| Circles | The aim point | The caster (`dev_daggers`, `d2_swords`, `elden_sorcery6`, `elden_incantation4`, "defensive fireorbs" in play) |
| Reacts to | Any `Creature` | `Enemy` |
| Does | `apply_state` `asleep` | `damage` |
| Things | Fireflies, element `light`, no `look` | Daggers, swords, blades, orbs, strings |

**What remains:** the structure itself is what these spells need, so a model that copies the structure still benefits from the example. That's the point of an example. What the run can now tell apart is whether a model moves the orbit to the caster, switches to `Enemy` and `damage` on its own, which is composing.
