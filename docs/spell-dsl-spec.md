# Spell DSL v0.3.1: specification

*Status: **frozen** on 11.11.2026, tag `dsl-v0.3.1`. The language, the prompt and the sampling settings don't change for the experiments. The development history is in `CHANGELOG.md`, the reasons for v0.3 and v0.3.1 in `docs/dsl-v0.3-draft.md` and `docs/dsl-v0.3.1-draft.md`, and the v0.2 version of this document in git (tag `iteration-2`).*

**What defines the language:** `harness/dsl/vocab.py` holds every word, number range and limit; `harness/dsl/schema_gen.py` holds the structure. Both generate the JSON Schema (`schema/spell.schema.json`), the grammar for constrained decoding (`schema/spell.gbnf`) and the language section of the prompt (`prompts/vocab_doc.md`). This document explains them; where it and the generated files disagree, the generated files are right.

Units throughout: metres, seconds, m/s, degrees.

---

## 1. Context

Players describe spells in natural language. A **local language model** translates the description into a program in this DSL, and a game (Unreal Engine 5, C++) validates and interprets the program at runtime. Running generated code is impossible on many platforms, so a constrained, interpreted DSL is the safe way to extend a game at runtime.

Research questions:
- **FF1:** the runtime cost of local inference next to a running game: latency, VRAM, frame rate.
- **FF2:** how consistent the generated programs are across repeated runs of the same description.
- **FF3:** how model size and grammar-constrained decoding affect validity and consistency.

Related work: Drake & Dong (2025), *Real-Time World Crafting*, arXiv:2510.16952, an LLM → JSON-DSL → component system pattern in a 2D game, without constrained decoding. A comparison: `docs/findings/dsl-comparison-drake-dong.md`.

## 2. Architectural decisions

**AD-01, the abstraction level: a middle ground.**
- Orthogonal, parameterised verbs: neither named canned effects (`Explosion`) nor raw primitives (vector maths, loops). "Pull an object to me" is a ray whose hit carries the target to the caster, not `{effect: "Pull"}` and not velocity maths.
- Depth lives in a systemic world (tags, states, interaction rules, §5), not in deep programs.
- A spell is one body with events; an event's actions can spawn further bodies. No loops, variables, recursion or general control flow. Conditions exist only as filters.
- One obvious way to express each thing, so that FF2 measures choices, not spellings.
- At most **2 spawn hops** (cast body → spawned → spawned again), enforced by the schema itself: it's unrolled per level, without recursive references.
- Frequent patterns are taught by few-shot examples, not added as keywords.

**The setup:**
1. **JSON with a JSON Schema as the single source of truth** for validation; the grammar for constrained decoding is generated from the same schema.
2. **Inference runs in a separate `llama-server` process** over HTTP (an OpenAI-compatible endpoint), not inside the game: one client path for local and hosted models, crash isolation, easy model swaps, streaming for the time to the first token.
3. **Prompt layout:** a static prefix (instructions, the language section, few-shot examples) that is byte-identical in every call, then the player's description. The server caches the prefix.
4. **Prompting is held fixed:** few-shot, no chain of thought, no repair loop. Thinking can be switched on for a run (`harness.run --thinking on`), but the study's setting is off.
5. **Validity levels** L0–L3 are recorded for every output (§7.1).
6. **Canonical form** before any comparison (§7.2).
7. **Two validators, one behaviour:** the Python reference (`harness/dsl/`) and a C++ port in the game read the same generated schema and implement the same rules. An automation test compares both on about 4,500 texts (`data/validator_parity.jsonl`).
8. **Engine side:** plain Unreal actors and components, data-driven; no Gameplay Ability System.

## 3. Spell structure

```
spell
├─ name     text, 1–40 characters (creative, usually 1–4 words; a hint, not enforced)
├─ style    { element, color?, vfx? }
└─ body     one of: self | projectile | ray | burst | zone | orb | barrier
             ├─ the body's fields (placement, shape, numbers, ...)
             └─ its events as fields: on_start, on_hit, on_every, ...  → a list of actions
                 action = an effect { effect, target, ... }
                        | { spawn: body }        another body, one level deeper (projectile, ray, zone, orb, barrier)
                        | { set_motion: motion } only in a projectile's events
```

Rules of the structure:
- **Events are fields of the body** they work on, so only events that can happen there can be written. Each event at most once per body.
- **Actions** of one event run in order, up to 6. Everything else is unordered.
- **Targets depend on where they're written** (§4.7): `subject` exists only in events that have one, `occupants` only in zones and bursts.
- **Spawned bodies have no name or style:** they inherit the cast spell's.
- **The depth limit:** a body at the deepest level has no `spawn` among its actions. `self` and `burst` can't be spawned.
- **One way to say "none":** leave the field out. Flags (`follows_anchor`, `stick_on_impact`, `exclude_caster`) can only be `true`. Lists are never empty. The one written-out default is a body's `direction: forward`, which the canonical form drops.
- **Key order:** the grammar writes keys in the schema's order, which is required keys first except that a trigger's `filter` comes before its `do`, and a ray's or burst's optional fields before its event. Fixtures and few-shot examples follow that order.

## 4. Vocabulary

Numbers: decimals unless "whole". A number outside its range is **capped** to the nearest limit before validation and reported (§7.1).

### 4.1 Bodies

| Body | Meaning | Required | Optional | Events |
|---|---|---|---|---|
| `self` | Acts on the caster at once; no body in the world | — | — | `on_start` (required). Targets only `caster`; no `carry`, `destroy`, `kill` |
| `projectile` | A moving object | `at`, `speed` 1–80 | `direction` forward\|up\|down, `gravity` 0–2, `max_range` 1–100, `lifetime` 0.1–180, `formation`, `motion`, `radius` 0.5–10 (how wide it hits), `bounce` whole 1–10, `pierce` whole 1–20, `stick_on_impact`, `aim_assist` weak\|strong, `look`, `light` | `on_start`, `on_hit`, `on_stop`, `on_expire`, `on_after`, `on_every`, `on_near`, `on_recast` |
| `ray` | An instant line that hits the first thing | `at`, `range` 1–40 | `direction`, `look` | `on_hit` (required) |
| `burst` | Hits everything in a shape once, right away; cast spell only | `at`, `shape` | `falloff` linear, `look` | `on_start` (required) |
| `zone` | An area that lasts | `at`, `shape`, `duration` 0.1–30 | `falloff` linear, `follows_anchor`, `look`, `light` | `on_start`, `on_enter`, `on_every`, `on_after`, `on_expire`, `on_recast` |
| `orb` | An object that stays in place or with its anchor, e.g. a light | `at`, `lifetime` 0.1–300 | `follows_anchor`, `look`, `light` | `on_start`, `on_expire`, `on_after`, `on_every`, `on_near`, `on_recast` |
| `barrier` | A solid shape that blocks things | `at`, `shape`, `lifetime` 0.5–30, `blocks` (list of projectiles\|spells\|zones\|creatures) | `follows_anchor`, `look`, `light` | `on_start`, `on_expire`, `on_recast` |

`look`, on every body but `self`, says what it looks like: sphere, ring, spear, shard, rock, bubble, string, blade, portal, beam, column, cloud. Presentation only.

### 4.2 Shapes, formations, motions, light

| Part | Kinds and fields |
|---|---|
| `shape` (zone, burst, barrier) | `sphere` {radius 0.5–10}, `disc` {radius 0.5–10}, `cone` {angle whole 10–120, length 1–15}, `box` {width, height, depth 0.2–15}, `ring` {inner 0–10, width 0.2–3}, `line` {length 1–30, width 0.2–3} |
| `formation` (projectile; several at once) | `ring` {count whole 2–8, radius 0.5–10}, `line` {count, spacing 0.2–10}, `fan` {count, angle whole 10–360}, `random` {count, radius 0.5–10} |
| `motion` (projectile) | `seek` {range 1–30, turn_rate low\|medium\|high, filter?}, `orbit` {anchor caster\|aim_point, angular_speed 0.5–10}: circles at the distance it starts at, `return` {after_distance 1–40}. Without a motion it flies straight |
| `light` | {color hex, intensity low\|medium\|high, radius 1–30} |

### 4.3 Placement and directions

- **`at`:** `{ anchor, offset? }` with the anchors `wand_tip`, `caster`, `aim_point`, and for a spawned body also `this` (where the parent is, or what it hit). Or a target found when the body appears: `{ anchor: nearest, range 1–30, filter?, offset? }`.
- **`offset`:** `{ forward?, up? }`, each −50 to 50, along the anchor's facing.
- **Where anchors are resolved:** where the body is created: for the cast spell at the caster, for a spawned body at its parent's event.
- **A body's `direction`:** `forward` (where the caster looks; the same as leaving it out), `up` or `down`.
- **An impulse's `direction`:** `view`, `toward_caster`, `away_from_caster`, `outward`, `inward`, `up`, `down`.

### 4.4 Events

| Event | Fires | Shape | `subject` |
|---|---|---|---|
| `on_start` | once, when the body appears | actions | — |
| `on_hit` | when it hits something | actions | what was hit |
| `on_stop` | when the projectile stops at one of `when` | `{ when: list of impact\|max_range, do? }` | — |
| `on_expire` | when its time or range runs out | actions | — |
| `on_after` | once, after `time` | `{ time 0.1–30, do }` | — |
| `on_every` | every `interval` | `{ interval 0.1–10, do }` | — |
| `on_near` | **once**, when the first thing comes within `range` | `{ range 1–30, filter?, do }` | what came near |
| `on_enter` | when something enters the zone | `{ filter?, do }` | what entered |
| `on_recast` | when the player casts the spell again | actions | — |

### 4.5 Effects

Every effect has `effect` and `target`.

| Effect | Fields | Meaning |
|---|---|---|
| `damage` | amount whole 1–100 | In the spell's element |
| `heal` | amount whole 1–100 | |
| `apply_state` | state, duration 0.5–30 | A world state (§5.2) |
| `remove_state` | state | |
| `impulse` | direction, strength 0–20 | A physical push |
| `carry` | to caster\|aim_point\|this, speed 1–15, lift 0–3, stop_distance 0.5–5, wobble? low\|high | Moves it there, then lets go |
| `teleport` | to aim_point\|this\|caster | |
| `modify_property` | property scale\|mass\|gravity\|speed, factor 0.25–4, duration 1–30 | |
| `destroy` | — | Breaks what can be broken and dispels attacks |
| `kill` | — | Kills creatures |

### 4.6 Other actions

- `{ spawn: body }`: creates another body (projectile, ray, zone, orb or barrier), one level deeper.
- `{ set_motion: motion }`: changes how this projectile moves. Only in a projectile's events.

### 4.7 Targets and filters

| Target | Meaning | Offered in |
|---|---|---|
| `{ select: caster }` | The one who cast | everywhere |
| `{ select: subject, filter? }` | What was hit, entered or came near | `on_hit`, `on_enter`, `on_near` |
| `{ select: occupants, filter? }` | Everything inside this zone or burst | zones, bursts |
| `{ select: area, radius 0.5–10, filter? }` | Everything around this body, or around the point it hit | projectiles, rays, orbs, barriers |
| `{ select: nearest, range 1–30, filter? }` | The closest thing in range | everywhere but `self` |

**Filter:** `{ tags?, states?, exclude_caster? }`. `tags` and `states` each mean "any of these".

**Who counts as a target:** every pawn, plus every actor with at least one tag. Untagged things (floor, walls, spell bodies) are never targets. **`area` and `occupants` include the caster** for `damage`, `heal` and `remove_state`, and leave it out for every other effect (`vocab.INCLUDES_CASTER`).

### 4.8 Style

`{ element, color?, vfx? }` with `element` neutral, fire, ice, lightning, water, arcane, light, dark, earth, poison or wind, `color` a hex colour, and `vfx` sparks, smoke, glow or swirl. **The element affects gameplay:** it's the element of every `damage` and drives the interaction rules (§5.3). Colour, vfx and `look` are presentation only.

## 5. World model and engine rules

Deterministic and part of the game, not generated by the model.

### 5.1 Tags

`Creature`, `Enemy`, `Ally`, `Movable`, `Destructible`, `Flammable`, `Conductive`, `Attack` (an enemy's attack on its way, such as a hostile projectile).

### 5.2 States

`burning` and `poisoned` (2 damage per second), `frozen`, `petrified`, `asleep` and `rooted` (it can't move), `slowed` (half walking speed), `wet`, `levitating` (gravity off, a small lift), `invisible` (hidden).

### 5.3 Interaction rules

| Situation | Result |
|---|---|
| fire damage on `wet` | `wet` is removed (steam) |
| fire damage on `frozen` | `frozen` is removed, `wet` applied |
| fire damage on `Flammable` | `burning` |
| ice damage on `wet` | `frozen` |
| lightning damage on `wet` or `Conductive` | double damage |
| an impulse of strength 12 or more on something `frozen` or `petrified` and `Destructible` | it shatters |

### 5.4 Engine rules

- **What an effect can act on:** `destroy` acts on `Destructible` and `Attack`, `kill` on `Creature`, `teleport` on the caster, `Creature` and `Movable`. Everything else is ignored, without failing the spell.
- **Live bodies:** at most 32 spell bodies per caster at once (`vocab.ENTITY_BUDGET`); a body over the limit isn't created, and the game says so.
- **`on_near`** fires once per body, on the nearest thing that passes the filter; never on the caster or the body itself. `seek` never picks the caster either.
- **Anchor `nearest`:** if nothing is in range, the body doesn't appear.
- **Following:** `follows_anchor` follows the caster (anchors `caster` and `wand_tip`); a body at `aim_point`, `this` or `nearest` stays where it appeared.
- **Projectiles:** `max_range` counts the path flown (default 100 m), so an orbiting or bouncing projectile ends too. Running out of range fires `on_expire`, unless `on_stop` lists `max_range`; a stopped projectile with a `lifetime` stays until it expires.
- **Rays:** `on_hit` happens where the ray hit; `this` and `area` mean the hit point.
- **Recast:** casting a spell again fires `on_recast` on a live body of the spell with the same name, and uses that body up.
- **No cost yet:** casting doesn't use a spell up, and there is no mana or cooldown.

## 6. Examples

The seven few-shot examples (`prompts/fewshot.json`, programs in `data/fixtures/valid/`):

| Fixture | Description given to the model | Shows |
|---|---|---|
| `bombarda` | A fire bolt that explodes where it hits: it hurts everything nearby, throws it away and breaks what can be broken. | `area` on impact, several effects |
| `accio` | Pull the object I'm looking at to me. | `ray`, `carry`, a filter |
| `protego` | A blue shield right in front of me that moves with me and blocks incoming spells for four seconds. | `barrier`, `follows_anchor` |
| `firefly_lullaby` | Three fireflies circle the spot I point at for fifteen seconds. When a creature wanders close, they dart at it and put it to sleep. | formation, `orbit`, `on_near`, `set_motion` |
| `incendio` | Breathe a short cone of fire that sets everything in front of me ablaze. | `burst`, a state, `look` |
| `spark_trap` | Throw a trap that lands and stays for ten seconds. When someone steps on it, it fires three homing sparks at enemies. | depth 2, `on_enter`, `seek` |
| `frost_sentinel` | A frost sentinel floating where I aim for twenty seconds. Every two seconds it fires a homing bolt, and wherever a bolt hits it leaves an icy patch that slows anyone who walks in. | depth 2, `on_every`, `look` |

`data/fixtures/valid/` holds 32 valid programs in all (among them Artem's 11 Elden Ring-style spells), `data/fixtures/invalid/` 18 invalid ones, each named after the level and rule it fails.

## 7. Validation and metrics

### 7.1 Validity levels

| Level | Check |
|---|---|
| **L0** | The output parses as JSON (`NaN` and `Infinity` don't). Whether one code fence around it is removed first is the **fence policy** (`reject` or `strip`), an evaluation parameter applied after generation. |
| *capping* | Numbers outside their range are set to the nearest limit, and every change is reported. |
| **L1** | Valid against the JSON Schema: structure, words, ranges, depth. |
| **L2** | `no_effect`: the cast body has no event and no light, so it does nothing (a projectile, orb or zone). The number of bodies the spell can create at most is reported with every validation, not judged. |
| **L3** | Valid after **salvage**, which always starts from the raw output: text around the first JSON object is removed, keys that don't exist there are dropped, empty optional lists and objects are dropped. An event the body doesn't have is not dropped. If it's still invalid, the spell fizzles. |

Grammar-constrained decoding guarantees the structure (L1) except decimal ranges, which capping handles; L2 remains the model's to get right.

### 7.2 Canonical form

Two programs that mean the same get the same canonical form:
- keys sorted, numbers rounded to 2 decimals (4 and 4.0 are equal);
- every list sorted except action lists, which keep their order;
- empty objects dropped; a body's `direction: forward` dropped; `follows_anchor` dropped where the anchor isn't `caster` or `wand_tip`.

### 7.3 Comparison modes and metrics

Every logged program has three canonical forms: **full**; **`strip_presentation`** (without `name`, `style.color`, `style.vfx` and every `look`), the main identity measure for FF2; and **masked** (`strip_presentation` with every number replaced: "same structure, different parameters"). `style.element` always counts.

Metrics: **exact match** and the identity rate across repetitions; **tree edit distance** (APTED) on the canonical tree, also normalised by size; **Jaccard similarity** over the vocabulary terms a program uses.

## 8. How v0.3.1 answers the questions v0.2 left open

| Question | Answer |
|---|---|
| `set_motion` or despawn and respawn | `set_motion`, on projectiles only |
| `kill` in the vocabulary | Kept; the engine applies it to creatures only (decision 5) |
| `damage` and `heal`, or one signed effect | Both, as drafted in v0.2 |
| Conditions beyond filters | None; filters on targets, `on_near` and `on_enter` |
| Cost formula | Not part of the prototype: no mana, no cooldown |
| Allies | The player is `Ally`; enemies are tagged `Enemy` |
| Teleport swap | Not in the language |
| Depth 2 or 3 | 2 (Artem, 07.11.: complicated spells are the point) |
| `orb` separate from `zone` | Yes |
| Are creatures `Movable` | Still open; a question for the world model, not the language (`CAVEATS.md` C-19) |
| Keep `burst` | Yes (Artem, 11.11.: models use it, and some spells need exactly one instant hit) |
| Barriers blocking `spells` and `zones` | Kept in the language (Artem, 11.11.); the engine doesn't do it yet (`CAVEATS.md` C-34) |

Known limitations of the prototype are tracked in `CAVEATS.md`.

## 9. Harness and logs

`python -m harness.run` sends descriptions × decoding mode × repetitions to a model and writes one JSON line per call: configuration (backend, model file and hash, quantisation, decoding mode, thinking, sampling with seed), prompt hashes (static and dynamic part), the raw output, timings (time to the first token, total, tokens per second), token counts, whether the prompt came from the cache, the validity per level with capped numbers and the potential body count, and the three canonical forms. `python -m harness.reevaluate` evaluates a log again under the current rules, without the model. Backends: `llama-server` (local) and any OpenAI-style API (`--backend api`) for hosted models as a reference.

In the game, every spell adds one line to `Saved/SpellMeasurements.csv`: the model that answered, the timings, the verdict, the frame cap and window, and the frame times while the spell was built and just before. `scripts/log-gpu.ps1` logs the GPU's memory and load, and the RAM of the system, llama-server and the game, next to it.
