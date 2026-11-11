# Spell DSL v0 – Vocabulary & Handover for Claude Code

*Compiled 30.10.2026 from the thesis design discussions (AD-01 and follow-ups). Status: **v0.3, see below; the body of this file still describes v0.2**, meant to be iterated, not a frozen spec. Changes per iteration: `CHANGELOG.md`.*

**v0.1 (30.10.2026, review with Claude Code):**
- `target` is required on every effect.
- Placement moved into one `at` field on the body: anchor + optional offset. `spawn` no longer has its own `at`.
- `style.element` is gameplay-relevant.
- `formation.radius` is the only radius for orbiting projectiles.
- Projectile `lifetime` goes up to 180.
- `name` length is a hint, not a rule.

**v0.3 (07.–08.11.2026, Iteration 3): supersedes sections 3 and 4 and most of 7.1.** The structure changed (events as fields of the body, targets by context, `burst`, no explicit defaults) and the vocabulary grew. Until this file is rewritten at the DSL freeze, the language is defined by:
- `harness/dsl/vocab.py` (words, number ranges, limits) and `harness/dsl/schema_gen.py` (structure), which generate `schema/spell.schema.json` and `schema/spell.gbnf`;
- `prompts/vocab_doc.md`, the language as the model sees it;
- `docs/dsl-v0.3-draft.md`: why it changed, Artem's decisions 1–11, and the engine rules (capping, who `area` hits, what `destroy`/`kill`/`teleport` ignore).

Sections 1, 2, 5 and 8 still apply as far as they don't contradict these.

**v0.3.1 (11.11.2026):** five small fixes on top of v0.3, in `docs/dsl-v0.3.1-draft.md`: `forward` as a body direction, `filter` before `do` in the key order, the entity budget as an engine cap on live bodies instead of an L2 rule (§5.4 now holds as written), `max_range` as the path flown, bodies at `aim_point` that don't follow, and a seventh few-shot example.

Known limitations and reminders are tracked in `CAVEATS.md`.

---

## 0. How to use this file (read first, Claude Code)

- This is the starting spec for a bachelor-thesis prototype. The author (Artem) **wants to understand and be able to defend every design decision**. So:
  - Don't silently make design decisions. When the spec is ambiguous, pick the simplest option, mark it with `# DECISION:` in code or list it under "Open questions" in your summary, and explain *why* in one or two sentences.
  - Prefer small, readable code over clever abstractions.
  - Keep a `CHANGELOG.md` with one entry per iteration (what changed in the DSL and why). This feeds the thesis (Design Science build–evaluate cycles).
- Items are labelled **[DECIDED]** (recorded decision), **[RECOMMENDED]** (agreed direction, not formally recorded) or **[OPEN]** (needs Artem's decision).
- Section 9 is the concrete task for **Iteration 0**.

---

## 1. Project context

**Thesis (B.Sc. Informatik, IU, dual studies).** Players describe spells in natural language. A **local LLM** translates the description into a program in a **constrained DSL**. A game (Unreal Engine 5, C++) validates and interprets the program at runtime. Runtime code injection is impossible on many platforms, so a DSL is the safe extension mechanism.

**Research questions (summary; exact wording is in the exposé):**
- **FF1:** runtime cost of local LLM inference next to a running game: latency (TTFT, total), VRAM, frame rate.
- **FF2:** consistency of generated programs across repeated runs of the same description.
- **FF3:** effect of model size and **grammar-constrained decoding** on validity and consistency.

**Hardware:** RTX 3060 12 GB (development and evaluation). Local models via llama.cpp (`llama-server`). Frontier API models are a comparison baseline.

**Evaluation corpus (later, not part of this task):** 30 descriptions in 3 complexity levels × 10 repetitions × configurations (model × decoding mode). The **development set** used for iterating the DSL must stay **strictly separate** from this evaluation corpus.

**Timeline:** submission 24.12.2026. **DSL freeze ≈ mid-November 2026.**

**Key related work:** Drake & Dong (2025), *Real-Time World Crafting*, arXiv:2510.16952. They use an LLM → JSON-DSL → custom ECS pattern in a 2D spell game, with prompt-only grounding (no constrained decoding) and salvage-style error handling.

---

## 2. Architectural decisions

### AD-01 – Abstraction level: "middle ground" [DECIDED]
Full record: `AD01-dsl-abstraction-level.md` in the claude.ai project (not in this repo). Its gist: the DSL sits at a middle level of complexity. The points below are what it means in practice.

- The DSL offers **orthogonal, parameterised verbs**. It offers neither named canned effects (`Explosion`) nor raw primitives (vector maths, loops).
  - Example: "pull an object to me" = `Ray → carry(to: caster)`. It is not `{effect: "Pull"}`, and it is not per-tick velocity maths.
- **Depth lives in a systemic world**, not in deep programs. Objects have tags and states, and deterministic interaction rules connect them (fire + wet → steam). Puzzles check world states, not specific spells.
- **Compositional style:** a spell is a body plus unordered components plus triggers. A trigger payload can spawn a sub-spell. There are no loops, variables, recursion or general control flow. Conditions exist only as **target filters**.
- **One obvious way** to express each thing (keeps FF2 metrics honest).
- **Max nesting depth = 2** trigger→spawn hops (base → sub → sub-sub). Hogwarts-Legacy-style reference spells need ≤ 1. The bound is enforced **structurally** by unrolling the schema per level, with no recursive `$ref`.
- Frequent patterns (e.g. "explosion") are taught through **few-shot examples**, not added as keywords.

### Further directions [RECOMMENDED]
1. **Surface syntax: JSON, with a JSON Schema as the single source of truth.** The same schema drives llama.cpp constrained decoding (JSON Schema → GBNF) and API structured outputs. Cost: more tokens than a custom syntax, so keep key names short and clear. (Formal record pending as AD-03.)
2. **Inference runs as a separate `llama-server` process over HTTP** (OpenAI-compatible endpoint), not linked into UE. This gives one client path for local and API backends, crash isolation, easy model swaps, and TTFT via streaming.
3. **Prompt layout:** static prefix (instructions + DSL docs + few-shot examples) first, dynamic context (game state + player description) last. That makes prompt/KV caching effective. Report cold vs. warm runs separately.
4. **Prompting is held fixed:** few-shot, **no Chain-of-Thought**, **no repair loop**. The experimental factors are only model × decoding mode (free vs. grammar-constrained).
5. **Validity levels** (see §7): L0 parse, L1 schema, L2 semantic, L3 after salvage. Always record all of them.
6. **Canonicalisation before comparison:** sort unordered lists, normalise numbers. Needed for identity, tree edit distance (APTED, ordered trees) and Jaccard metrics.
7. **One validator implementation** (revised): for Iteration 0 there is a **Python reference validator**. UE later gets a C++ port. Both must pass the **same shared fixture suite** (`data/fixtures/valid|invalid`), so they can't drift. *Done 05.11., before the freeze, on Artem's request. Beyond the fixtures, the automation test compares both on `data/validator_parity.jsonl` (`CAVEATS.md` C-33).*
8. **Engine side (later):** plain UE Actors + ActorComponents, data-driven. No GAS (Gameplay Ability System), no Mass.

---

## 3. Spell structure (draft v0 JSON shape)

```
Spell
├─ name                 string, creative name, usually 1–4 words (hint in the prompt, not enforced)
├─ style                { element, color?, vfx? }        → element affects gameplay, color/vfx are presentation (§4.8)
├─ body                 one of: self | ray | projectile | orb | zone | barrier (+ body params, incl. `at` §4.3)
├─ properties[]         attachable extras, e.g. light       (optional)
└─ triggers[]           { on: Event, actions: Action[] }
     Action = effect   { effect: <verb>, target: Selector, ...params }
            | spawn    { spell: Spell }                     → depth + 1; placement is the sub-spell body's `at`
            | set_motion { ...Motion }                      → [OPEN] see §8
```

- Lists are **semantically unordered**, except `actions` inside one trigger. Those run in listed order within the same tick.
- Every effect needs a **target selector** (§4.7). **[DECIDED 30.10.] `target` is required**: there are no event-dependent defaults, so each target is written exactly one way.
- A body without triggers that has a lifetime is legal (e.g. a light orb).
- **[DECIDED, v0.2]** An empty list is written by leaving the field out, so there is one way to say "none" (`triggers`, `properties`, filter lists). Optional parameters with an obvious neutral value have a documented default (`direction` = `view`, `gravity` = 0, `count` = 1, `max_range` = 100, ...). The canonical form fills them in, so "left out" and "written out" compare as equal.

---

## 4. Vocabulary v0

Ranges are **provisional**. Units: metres, seconds, m/s. Out-of-range values fail L1 (schema). At L3 (salvage) they are clamped.

### 4.1 Bodies – *what exists in the world*

| Body | Meaning | Parameters |
|---|---|---|
| `self` | No physical body. Acts on/at the caster immediately. | – |
| `ray` | Instant line trace, hits the first object. | `at`, `direction`, `range` (1–40) |
| `projectile` | Moving object. | `at`, `direction`, `speed` (1–80), `gravity` (0–2), `max_range` (1–100, default 100, so a projectile that hits nothing always ends), `motion` (§4.4), `modifiers` (§4.4), `count` (1–8), `formation`, `lifetime` (0.1–180) |
| `orb` | Static or attached object (e.g. a light source). | `at`, `motion` (the plain word `stationary` \| `follow`; `follow` stays with its `at` anchor; see `CAVEATS.md` C-29), `lifetime` (0.1–300) |
| `zone` | Area that affects everything inside. `duration: 0` = instant burst (explosion). | `at`, `shape` (§4.2), `duration` (0–30), `falloff` (`none` \| `linear`) |
| `barrier` | Solid shape that blocks things. | `at`, `shape`, `follows_caster` (bool), `lifetime` (0.5–30), `blocks[]` ⊂ {`projectiles`, `spells`, `zones`, `creatures`} |

`at` is required on every body except `self` (§4.3).

`count` > 1 requires `formation`, with one parameter per kind **[DECIDED, v0.2]**: `single`; `ring` (`radius`); `line` (`spacing`); `fan` (`angle` in degrees); `random` (`radius`). The formation is laid out around the body's `at`, so it has no anchor of its own. **[DECIDED 04.11., Artem]** `formation: single` with `count` 1 is allowed and means the same as no formation; every other formation needs `count` > 1.

### 4.2 Shapes – *for zones and barriers*

| Shape | Parameters |
|---|---|
| `sphere` | `radius` (0.5–10) |
| `cone` | `angle` (10–120°), `length` (1–15) |
| `box` (wall) | `width`, `height`, `depth` (0.2–15 each) |
| `ring` | `inner`, `outer` (0–10) |
| `line` (beam) | `length` (1–30), `width` (0.2–3) |
| `disc` | `radius` (0.5–10) – flat, e.g. shield or ground circle |

### 4.3 Placement & directions

- **Placement (`at`) [DECIDED 30.10.]:** `{ anchor, offset? }`
  - **`anchor`** is the reference point: `caster`, `wand_tip`, `aim_point`, `this`, `subject`.
  - **`offset`** is an optional position relative to the anchor: `{ forward?, up? }` in metres (−10–10 each). It is measured along the anchor's facing, i.e. the caster's view or the parent body's direction of travel.
  - Example: "a shield in front of me" = `{ "anchor": "caster", "offset": { "forward": 1.5 } }`. This replaces the old `front_of_caster` + `distance`.
- **Where anchors are resolved:** in the context where the spell is *created*.
  - For the cast spell, that is the caster.
  - For a spawned sub-spell, it is the parent's trigger. There, `this` = the parent body and `subject` = the entity that caused the parent's event.
  - The sub-spell's own triggers refer to the sub-spell again.
- **Why not `spawn.at` + a relative `body.at`?** We considered putting the reference on the `spawn` action and only a relative position on the body. That fails for the cast spell itself, which has no `spawn` action: Lumos needs `wand_tip`, an ice wall needs `aim_point`. Anchor and offset therefore live together in one `at`, so a position is always written in one place.
- **Directions:** `view`, `toward_caster`, `away_from_caster`, `toward_subject`, `outward` (from body/zone centre), `inward`, `up`, `down`.

### 4.4 Motion & modifiers – *how a body moves (per-frame logic is engine-side)*

| Motion | Meaning | Parameters |
|---|---|---|
| `straight` | Default ballistic flight. | (`speed`, `gravity` from body) |
| `seek` | Homing toward a target. | `target` (selector), `turn_rate` (`low` \| `medium` \| `high`) |
| `orbit` | Circles an anchor at the distance the body starts at (set via `formation.radius` or `at.offset`). | `anchor` (`caster` \| `subject` \| `aim_point`), `angular_speed` (0.5–10 rad/s) |
| `follow` | Stays at an offset from an anchor. | `anchor`, `offset` |
| `return` | Boomerang back to the caster. | `after_distance` (1–40) |
| `stationary` | Does not move. | – |

**Projectile modifiers:** `bounce` (0–10), `pierce` (0–5), `stick_on_impact` (bool), `stop_on[]` ⊂ {`impact`, `max_range`}, `aim_assist` (`none` \| `weak` \| `strong`).

### 4.5 Events (triggers) – *when something happens*

Since `target` is required, the third column only says what the selector `subject` refers to for each event. Where it shows –, `subject` is not available; use `caster`, `this` or `occupants`.

| Event | Valid on | `subject` refers to |
|---|---|---|
| `start` | all bodies (fires once on spawn) | – |
| `hit` | `ray`, `projectile` | the hit entity |
| `stop` | `projectile` (with `stop_on`) | – |
| `expire` | bodies with `lifetime`/`duration` | – |
| `after` (`time` 0.1–30) | all | – |
| `every` (`interval` 0.1–10) | `zone`, `orb`, `projectile` | – |
| `enter` | `zone` | entering entity |
| `target_in_range` (`range` 1–30, `target` selector) | `projectile`, `orb` | the found target |
| `recast` | bodies with lifetime (player presses cast again) | – |

### 4.6 Effects (verbs) – *what happens*

| Effect | Meaning | Parameters |
|---|---|---|
| `damage` | Reduce health. | `amount` (1–100), `element`? (defaults to `style.element`) |
| `heal` | Restore health. | `amount` (1–100) |
| `apply_state` | Give a world state (§5.2). | `state`, `duration` (0.5–30) |
| `remove_state` | Remove a world state. | `state` |
| `impulse` | One-off physics kick. | `direction`, `strength` (0–20) |
| `carry` | Guided kinematic move to a destination, then released to physics. | `to` (`caster` \| `aim_point` \| `this`), `speed` (1–15), `lift` (0–3), `stop_distance` (0.5–5), `wobble` (`none` \| `low` \| `high`) |
| `teleport` | Move instantly. **[DECIDED, v0.2]** Whom it moves is the normal `target`; there is no `who`. | `to` (`this` \| `aim_point` \| `subject` \| `caster`) |
| `modify_property` | Temporary physical change. | `property` (`scale` \| `mass` \| `gravity` \| `speed`), `factor` (0.25–4), `duration` (1–30) |
| `destroy` | Break the target (engine allows it only on `Destructible`). | – |
| `kill` [OPEN] | Kill a creature. Meaning (ragdoll/dissolve) is engine-defined. | – |

Two motion verbs on purpose: `carry` is guided and ends at a destination (Accio). `impulse` is a physics kick (Depulso).

### 4.7 Selectors & filters – *to whom* (= the only form of conditions)

- **Selectors:** `subject`, `occupants` (the world's entities in a zone), `caster`, `this`, `nearest` (+ filter, within `range` 1–30, which is required **[DECIDED, v0.2]** except as the target of a `target_in_range` event, whose own range applies).
- **`occupants` [DECIDED 04.11., Artem]:** every Pawn, plus every actor with at least one tag, inside the zone. Untagged actors (floor, walls, spell bodies) are not part of the world model and are never occupants. This is only the candidate list; the `filter` narrows it down. Price: see `CAVEATS.md` C-18.
- **Filter:** `{ tags_all?: [...], tags_any?: [...], states_any?: [...], exclude_caster?: bool }`.
- Example: "if the target is Movable" → `target: { select: "subject", filter: { tags_all: ["Movable"] } }`.

### 4.8 Properties & style

- `light`: `{ color (hex), intensity (low | medium | high), radius (1–30) }`. Attachable to **any** body: a glowing orb, a glowing projectile.
- `style`: `{ element, color?, vfx? }` with
  - `element` ∈ {`neutral`, `fire`, `ice`, `lightning`, `water`, `arcane`, `light`}
  - `vfx` ∈ {`sparks`, `smoke`, `glow`, `swirl`, `none`}

  **[DECIDED 30.10.] `element` affects gameplay:** it is the default element of `damage` and feeds the interaction rules (§5.3). `color` and `vfx` are presentation only; the engine maps them to generic VFX.

---

## 5. World model (engine-side, deterministic – not generated by the LLM)

### 5.1 Tags
`Creature`, `Enemy`, `Ally`, `Movable`, `Destructible`, `Flammable`, `Conductive`. Mass is a physical property; there is no tag for it.

### 5.2 States
`burning`, `frozen`, `wet`, `petrified`, `slowed`, `levitating`, `asleep`.

The *meaning* of a state is engine-defined. Example: `petrified` = stop animation, enable physics/gravity, the creature topples. `levitating` = rise ~1.5 m and hover.

### 5.3 Interaction rules (first set, for the "spell lab")
| Situation | Result |
|---|---|
| fire damage / `burning` on `wet` | remove `wet`, steam VFX, no burning |
| fire on `frozen` | remove `frozen`, apply `wet` |
| fire on `Flammable` | apply `burning` |
| ice on `wet` | apply `frozen` |
| lightning on `wet` or `Conductive` | bonus damage, chains to touching wet/conductive entities |
| `frozen` or `petrified` + strong `impulse` (≥ 12) on `Destructible` | shatter (destroy) |
| `petrified` + `impulse` | topple |

### 5.4 Engine-enforced limits
- `carry`/`impulse` fail or weaken above a mass limit ("you can't Accio a house").
- Runtime **entity budget** (e.g. max 32 live spell bodies per cast) and a per-trigger spawn limit.
- **Cost function:** mana cost and cooldown are **calculated from the program** (damage totals, count × nested spawns, depth, kill, teleport, duration, …). The LLM never chooses them. [OPEN: exact formula]

---

## 6. Example catalogue

Use these as **fixtures** and as candidates for **few-shot examples**. Some are fully written in JSON. The rest are pseudo-notation, to be converted to JSON as part of Iteration 0.

### 6.1 JSON (draft v0)

**Bombarda** – sparky projectile; on impact a burst throws objects away, damages, and breaks destructible objects (depth 1)
```json
{
  "name": "Bombarda",
  "style": { "element": "fire", "color": "#FF7A1A", "vfx": "sparks" },
  "body": { "type": "projectile", "at": { "anchor": "wand_tip" }, "direction": "view", "speed": 40, "gravity": 0, "max_range": 50 },
  "triggers": [
    { "on": { "event": "hit" },
      "actions": [
        { "spawn": { "spell": {
          "name": "Bombarda Blast",
          "style": { "element": "fire", "vfx": "smoke" },
          "body": { "type": "zone", "at": { "anchor": "this" }, "shape": { "kind": "sphere", "radius": 3 }, "duration": 0, "falloff": "linear" },
          "triggers": [
            { "on": { "event": "start" },
              "actions": [
                { "effect": "damage", "amount": 30, "target": { "select": "occupants" } },
                { "effect": "impulse", "direction": "outward", "strength": 8, "target": { "select": "occupants" } },
                { "effect": "destroy", "target": { "select": "occupants", "filter": { "tags_all": ["Destructible"] } } }
              ] }
          ] } } }
      ] }
  ]
}
```

**Accio** – pull a movable object to the caster (depth 0)
```json
{
  "name": "Accio",
  "style": { "element": "neutral", "color": "#C8D8FF", "vfx": "glow" },
  "body": { "type": "ray", "at": { "anchor": "wand_tip" }, "direction": "view", "range": 25 },
  "triggers": [
    { "on": { "event": "hit" },
      "actions": [
        { "effect": "carry", "to": "caster", "speed": 6, "lift": 0.5, "stop_distance": 1.5, "wobble": "low",
          "target": { "select": "subject", "filter": { "tags_all": ["Movable"] } } }
      ] }
  ]
}
```

**Orbiting Blades** (Elden Ring-inspired) – blades circle the caster and home in on enemies in range (depth 0, uses `set_motion`)
```json
{
  "name": "Orbiting Blades",
  "style": { "element": "arcane", "color": "#5AA0FF", "vfx": "glow" },
  "body": { "type": "projectile", "at": { "anchor": "caster" }, "count": 5,
            "formation": { "kind": "ring", "radius": 1.5 },
            "motion": { "kind": "orbit", "anchor": "caster", "angular_speed": 2 },
            "speed": 30, "gravity": 0, "max_range": 40, "lifetime": 20 },
  "triggers": [
    { "on": { "event": "target_in_range", "range": 15,
              "target": { "select": "nearest", "filter": { "tags_all": ["Enemy"] } } },
      "actions": [ { "set_motion": { "kind": "seek", "target": { "select": "subject" }, "turn_rate": "high" } } ] },
    { "on": { "event": "hit" },
      "actions": [ { "effect": "damage", "amount": 15, "target": { "select": "subject" } } ] }
  ]
}
```

### 6.2 Pseudo-notation (to convert)

Unless written otherwise, rays and projectiles start at `at: wand_tip`, and spawned bodies at `at: this`.

*Hogwarts Legacy reference spells (described by Artem):*
- **Depulso:** `ray(25)` → hit → `impulse(away_from_caster, 12)` on subject filtered `Movable`.
- **Avada Kedavra:** `projectile(60, view, aim_assist: strong)` → hit → `kill` on subject filtered `Creature`. [depends on OPEN: kill]
- **Arresto Momentum** (Artem's variant): `projectile(40, view)` → hit → `apply_state(petrified, 8)` on subject filtered `Creature`.
- **Lumos:** `orb(at: wand_tip, lifetime: 60)` + `light(#E8F0FF, medium, 8)`.
- **Lumos Maxima:** `projectile(15, view, gravity 0, max_range 20, stop_on: [impact, max_range], lifetime 180)` + `light(#E8F0FF, high, 15)`.
- **Protego:** `barrier(disc r=1, at: caster + forward 1.5, follows_caster, lifetime 4, blocks: [projectiles, spells, zones])`, translucent blue.

*Proposed by Claude, still to be checked by Artem:*
- **Incendio:** `zone(cone 40°/6 m, at: wand_tip, duration 0)` → start → `damage(15, fire)` + `apply_state(burning, 5)` on occupants.
- **Glacius:** `projectile(35, view)` → hit → `apply_state(frozen, 6)` on subject.
- **Wingardium Leviosa:** `ray(20)` → hit → `apply_state(levitating, 10)` on subject filtered `Movable`.

*Other games (generality stress test):*
- **Teleport beacon** (Overwatch / Sombra-like): `projectile(20, stick_on_impact, lifetime 30)` → recast → `teleport(caster, to: this)`.
- **Bouncing orb** (Overwatch / Moira-like): `projectile(6, bounce 5, lifetime 7)` → every 0.25 → spawn `zone(sphere 4, duration 0)` → start → `damage(4)` on occupants filtered `Enemy`.
- **Ice wall** (Overwatch / Mei-like): `barrier(box 8×3×1, at: aim_point, lifetime 4, blocks: [projectiles, creatures])`, element ice.
- **Black hole** (depth 2): `projectile(15, max_range 20, stop_on: [impact, max_range])` → stop → spawn `zone(sphere 6, duration 3)` with: every 0.1 → `impulse(inward, 2)` on occupants; expire → spawn `zone(sphere 6, duration 0)` → start → `damage(40)` + `impulse(outward, 10)` on occupants.
- **Healing field:** `projectile(20, gravity 1)` → hit → spawn `zone(sphere 4, duration 0)` → start → `heal(30)` on occupants filtered `Ally`, `damage(30)` on occupants filtered `Enemy`.

---

## 7. Validation & metrics

### 7.1 Validity levels (record every level for every output)
| Level | Check |
|---|---|
| **L0** | Output parses as JSON. Whether one code fence around the output is removed first is the **fence policy** (see below). |
| **L1** | Valid against the JSON Schema (structure, enums, ranges, depth ≤ 2). Note: constrained decoding does not enforce decimal ranges (see `CAVEATS.md`). |
| **L2** | Semantically valid. Rules below. |
| **L3** | Valid after **salvage**: strip text around the JSON, clamp out-of-range numbers, drop unknown keys, drop empty optional lists and objects. If still invalid → "fizzle". Always starts from the raw output. (Filling missing optional params changes no verdict, so it isn't a repair; see `CAVEATS.md` C-30.) |

**Fence policy [DECIDED 04.11., Artem]:** an evaluation parameter next to the decoding mode. `reject`: the output must be pure JSON. `strip`: one code fence around the whole output is removed deterministically before L0; text around it or several fences stay failures (that's L3). It applies after generation, so the raw output is always logged and one run can be evaluated under both policies without calling the model (`python -m harness.reevaluate`). Reason: 35 of 36 free outputs in the first run were fenced, so rejecting alone measures a chat habit rather than the model's ability to write the DSL (`docs/findings/iteration-0-first-run.md`).

**L2 rules (initial set):**
- Event must be valid for the body type (§4.5): `hit` only on ray/projectile; `enter`/`every` occupants only on zone; `recast` needs a lifetime.
- `set_motion` only on projectile/orb.
- `count` > 1 requires `formation`.
- A `zone` with `duration: 0` may only use `start`.
- Total potential spawned bodies (count × nested spawns, incl. `every` over the duration) ≤ entity budget. `enter` counts once, although it fires per entity, so the engine must also enforce the budget at runtime (`CAVEATS.md` C-14).
- `teleport` of anything but the caster needs a filter with `Creature` or `Movable`.
- `destroy` only with the `Destructible` filter; `kill` only with the `Creature` filter.

### 7.2 Canonical form
- Sort unordered lists (`triggers`, `properties`) by a stable key (e.g. event type, then the JSON string).
- Keep `actions` in order.
- Round floats (e.g. 2 decimals).
- Sort object keys.

### 7.3 Metrics (stubs are enough in Iteration 0)

**Comparison modes [DECIDED 04.11., Artem]:** every run logs three canonical forms: **full**; **`strip_presentation`** (without `name`, `style.color`, `style.vfx`, because they don't affect gameplay); and **masked** (`strip_presentation` plus every number replaced by `#`: "same structure, different parameters"). **`strip_presentation` is the main identity measure for H2.** `style.element` always counts, because it affects gameplay.

- **Exact match** of canonical forms (FF2 identity rate).
- **Tree edit distance** via APTED (Python package `apted`) on the canonical tree, also normalised by tree size.
- **Jaccard similarity** over the set of used vocabulary terms (body type, effects, events, states, …).

---

## 8. Open questions (for Artem)

1. **`set_motion` vs. "despawn and respawn"** for redirecting/homing on trigger. The current draft uses `set_motion`.
2. **`kill` in the vocabulary?** Balance and game-ideology question. The alternative is `damage` only.
3. **`damage` + `heal` vs. one signed `change_health`.** Draft: keep both, because they're clearer for small models.
4. **Conditions beyond target filters** (e.g. "if caster health < 30 %")? Draft: not in v0.
5. **Exact cost formula** (engine-side).
6. **Allies** in a single-player game: companions, summoned things? For now the player is `Ally` and the test dummy is `Enemy` (04.11.).
7. **Teleport swap** (caster ↔ subject)?
8. **Max depth 2 vs. 3**: revisit after the dev-set coverage test.
9. Do `orb` and `zone` need separate body types, or should `orb` become a zone with a light? Draft: keep them separate.
10. **Are creatures `Movable`?** Depulso and Accio filter on `Movable`, so they ignore anything tagged only `Creature`.

---

## 9. Iteration 0 – task for Claude Code

**Goal:** iterate the DSL **without Unreal**. A text → program pipeline against `llama-server`, with validation and logging. Python ≥ 3.11.

**Status 04.11.2026: done.** Built in the existing repo layout rather than a `spell-dsl/` folder: `harness/dsl/` (vocab, schema generator, docs generator, validator, salvage, canonical, metrics), `harness/` (`prompt.py`, `run.py`, `backends/`), `prompts/`, `data/`, `schema/`. Run it with `python -m harness.run`. Later decisions and deviations: `CHANGELOG.md`.

### Suggested layout
```
spell-dsl/
  schema/generate_schema.py      # builds spell.schema.json from vocab definitions; depth param (default 2), unrolled, no recursive $ref
  schema/spell.schema.json       # generated, committed
  dsl/vocab.py                   # single Python source of the vocabulary (enums, ranges) → used by schema gen, docs gen, validator
  dsl/validator.py               # L0–L3, returns a structured report per level
  dsl/salvage.py                 # L3 repairs
  dsl/canonical.py               # canonical form
  dsl/metrics.py                 # exact match, APTED TED, Jaccard
  prompts/system.md              # instructions (static)
  prompts/vocab_doc.md           # generated from vocab.py (static)
  prompts/fewshot/*.json         # few-shot examples (static)
  harness/backends/llama_server.py   # OpenAI-compatible chat endpoint, streaming, optional JSON-schema constraint
  harness/backends/api_stub.py       # placeholder for frontier APIs (later)
  harness/run.py                 # CLI: descriptions file × backend × decoding mode × repetitions → JSONL log
  data/dev/descriptions.jsonl    # DEV set only (never the evaluation corpus)
  data/fixtures/valid/*.json     # all §6 examples
  data/fixtures/invalid/*.json   # each with the expected failing level + rule
  tests/                         # pytest: fixtures, schema depth, canonical determinism
  runs/                          # JSONL outputs (gitignored)
  CHANGELOG.md
```

### Requirements
- **One vocabulary source** (`vocab.py`). Schema, prompt docs and validator are derived from it. No hand-maintained duplicates.
- **Schema:** unrolled to depth 2. Check that it can be passed to llama-server as a JSON-schema constraint.
  - *Checked 30.10. for b11669:* `response_format: {type: "json_schema", json_schema: {schema}}` works.
  - The converter ignores `if/then` and decimal `minimum`/`maximum`; see `CAVEATS.md`.
- **Prompt builder:** static prefix (system + vocab doc + few-shot) **byte-identical across calls**, dynamic part last (game-state JSON + player description). Enable prompt caching on llama-server.
- **Harness logs per call** (JSONL): run id, timestamp, backend, model file name + hash, quantisation, decoding mode (free/constrained), sampling params + seed, prompt hash (static/dynamic separately), raw output, TTFT, total latency, prompt/output token counts, tokens/s, validity report (L0–L3), canonical output, cold/warm flag.
- **Decoding modes:** `free` (no constraint) and `constrained` (JSON schema → grammar).
- No CoT, no repair loop, no fine-tuning.

### Acceptance criteria
- All `fixtures/valid` pass L0–L2. Every `fixtures/invalid` fails at its declared level and rule.
- The generated schema contains no recursive references, and depth-3 programs fail L1.
- Canonical form is deterministic (same input → same bytes) and order-insensitive for unordered lists.
- `python harness/run.py --backend llama --mode constrained --reps 3 data/dev/descriptions.jsonl` produces a complete JSONL log against a local llama-server.
- A short README explains how to start llama-server and run the harness.
- `CHANGELOG.md` has an "Iteration 0" entry.

### Non-goals for Iteration 0
Unreal Engine code, the C++ validator port, frontier API backends (stub only), the evaluation corpus, statistics/plots.

### After Iteration 0 (preview)
- **Iteration 1:** UE5 "spell lab" with hand-written programs: interpreter for projectile + zone + damage + impulse + one state.
- **Iteration 2:** connect llama-server for live casting. *Done 05.11.2026, see `CHANGELOG.md`.*
- **Iterations 3+:** coverage test. A frontier model generates ~100 diverse ability descriptions from many games; translate them; collect what the DSL can't express; extend the vocabulary.
- **DSL freeze ≈ mid-November.**
