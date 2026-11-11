# Spell DSL v0.3: draft for review

*07.11.2026. **Artem decided the open questions on 07.11., see "Decisions" below.** Implemented in Iteration 3 (tag `iteration-3`); the fixes that followed are in `docs/dsl-v0.3.1-draft.md`. Compared to: the v0.2 spec (tag `iteration-2`, then `spell-dsl-v0-handover.md`).*

Prototype in `drafts/dsl-v0.3/`: `schema_prototype.py` (the schema), `examples.json` (all 17 fixtures converted), `system.md` (the prompt), `try_models.py` (the trial below). Background: `docs/findings/dsl-comparison-drake-dong.md`.

## The idea

**What the schema says, constrained decoding guarantees. What only L2 says, the model has to remember.** So every rule that can move into the schema does. Hand-written L2 goes from 12 rules to 2, and because both validators read the generated schema, those rules need no validator code of their own. **The exception is decimal numbers:** the grammar only makes sure they're numbers, and L1 checks their range afterwards (decision 6, C-01).

The schema is already unrolled by depth. The draft also unrolls it by body and event, so each place in a program only offers what works there.

This covers the **structure**. New vocabulary is a separate next step (below), so the effect of the structure stays visible.

## Structure

```
Spell
├─ name
├─ style     { element, color?, vfx? }
└─ body      one of the bodies below, with its events as fields
```

The trigger list is gone: `{"on":{"event":"hit"},"actions":[...]}` becomes `"on_hit":[...]`, and only bodies where it can fire have that field.

| Body | Required | Events |
|---|---|---|
| `self` | `on_start` | none other; can only target `caster` |
| `ray` | `at`, `range`, `on_hit` | none other |
| `projectile` | `at`, `speed` | `on_start`, `on_hit`, `on_stop`, `on_expire`, `on_after`, `on_every`, `on_near`, `on_recast` |
| `burst` | `at`, `shape`, `on_start` | none other; cast spell only |
| `zone` | `at`, `shape`, `duration` (≥ 0.1) | `on_start`, `on_enter`, `on_every`, `on_after`, `on_expire`, `on_recast` |
| `orb` | `at`, `lifetime` | `on_start`, `on_expire`, `on_after`, `on_every`, `on_near`, `on_recast` |
| `barrier` | `at`, `shape`, `lifetime`, `blocks` | `on_start`, `on_expire`, `on_recast` |

Targets depend on where they're written:

| Target | Meaning | Offered in |
|---|---|---|
| `caster` | The one who cast | everywhere |
| `subject` | What was hit, entered or came near | `on_hit`, `on_enter`, `on_near` |
| `occupants` | Everything inside this zone or burst | `zone`, `burst` |
| `area` + `radius` | Everything around this body, or around what it hit | `projectile`, `ray`, `orb`, `barrier` |
| `nearest` + `range` | The closest thing in range | everywhere but `self` |

## Bombarda, both ways

```jsonc
// v0.2
{"name":"Bombarda","style":{"element":"fire","color":"#FF7A1A","vfx":"sparks"},
 "body":{"type":"projectile","at":{"anchor":"wand_tip"},"speed":40,"max_range":50},
 "triggers":[{"on":{"event":"hit"},"actions":[{"spawn":{"spell":{"name":"Bombarda Blast","style":{"element":"fire","vfx":"smoke"},
   "body":{"type":"zone","at":{"anchor":"this"},"shape":{"kind":"sphere","radius":3},"duration":0,"falloff":"linear"},
   "triggers":[{"on":{"event":"start"},"actions":[
     {"effect":"damage","amount":30,"target":{"select":"occupants"}},
     {"effect":"impulse","direction":"outward","strength":8,"target":{"select":"occupants"}},
     {"effect":"destroy","target":{"select":"occupants","filter":{"tags_all":["Destructible"]}}}]}]}}}]}]}

// v0.3
{"name":"Bombarda","style":{"element":"fire","color":"#FF7A1A","vfx":"sparks"},
 "body":{"type":"projectile","at":{"anchor":"wand_tip"},"speed":40,"max_range":50,
   "on_hit":[
     {"effect":"damage","target":{"select":"area","radius":3},"amount":30},
     {"effect":"impulse","target":{"select":"area","radius":3},"direction":"outward","strength":8},
     {"effect":"destroy","target":{"select":"area","radius":3}}]}}
```

## Where the 12 L2 rules go

| v0.2 rule | In v0.3 |
|---|---|
| `event_body` | Events are fields of the bodies they work on |
| `burst_zone_events` | `burst` is its own body; a `zone`'s duration starts at 0.1, checked in L1 |
| `subject_unavailable` | `subject` is only offered where it exists |
| `occupants_without_zone` | `occupants` only on `zone` and `burst`; `area` everywhere else |
| `anchor_context` | The cast spell's anchors don't include `this`; the `subject` anchor is gone (no fixture or valid dev program used it) |
| `nearest_range` | `nearest` always has a required `range` |
| `formation_count` | `count` lives inside the formation; `single` is gone |
| `ring_radii` | A ring is `inner` + `width`, so it can't be inside out |
| `set_motion_body` | `set_motion` is only offered on projectiles |
| `required_filter` | **The engine's job instead:** `destroy` ignores anything not `Destructible`, `kill` anything not `Creature`, `teleport` anything but the caster, `Creature` or `Movable`. The interpreter has to do this reliably |
| `empty_object` | `{}` counts as left out, in the canonical form |
| `entity_budget` | **Stays in L2:** it's arithmetic across the whole program |

**New in L2:** `no_effect`, for a `projectile`, `orb` or `zone` with no event and no light. It does nothing, and v0.2 let that through as valid. `ray` and `self` can't have this problem any more, since their event is required.

## Depth stays at 2

**Decided 07.11. (Artem).** Low use so far (6 of 155 programs) reflects a lack of opportunity more than a lack of need: larger vocabulary and players' imagination should bring more of it. Complicated spells are also the point. If small models fail at depth 2 and large API models manage it, that is a result of the thesis, not a reason to take depth 2 away. Two few-shot examples now teach it (`spark_trap`, `frost_sentinel`), and `depth2_descriptions.jsonl` holds spells that need it.

## Other simplifications

All follow "one obvious way", and most come from counting what's used: 17 fixtures and the 138 dev programs that passed L1.

| Change | Why |
|---|---|
| Spawned bodies have no `name` or `style`, and inherit | No program gave a sub-spell a different element |
| `this` is no longer a target | Unused in fixtures; models wrote it 17 times, as in "heal this", which means nothing. It stays as an anchor and in `to` |
| `damage.element` is gone | `style.element` already says it. Models repeated it 38 times |
| No explicit defaults | No `direction: view`, `pierce: 0` or `vfx: none`. Leaving it out is the only way, which should help FF2. `gravity: 0` can be written again since decision 6 |
| Body `direction` is only `up`, `down` or left out | `toward_subject` and `outward` on a body meant nothing, and 16 programs had them (C-29) |
| `tags` replaces `tags_all` and `tags_any`, and means "any of" | Models read `tags_all` as "any of" (C-29) |
| `properties` list → `light` field | It only ever had one kind |
| `modifiers` moved onto the projectile | One less level |
| `orb.motion` word → `follows_anchor`, also on barriers | Replaces two spellings (C-29) |
| One of each event per body | Two programs had two `expire` triggers; that was the only repeat |
| Motion is only `seek`, `orbit`, `return` | `straight` is the default; `stationary` and `follow` meant nothing on a projectile |
| ~~All numbers are enforced~~ | **Rejected by Artem, 07.11.:** the model picks the number. Types and ranges are v0.2's again (decision 6) |

## What gets lost

- **Falloff on explosions on impact:** `area` has none. Bombarda loses its `falloff`.
- **Sub-spells with their own look or element:** a fire bolt that releases an ice burst can't be said.
- **Two different `every` on one body,** and spawning `burst` at all.
- **Effects on the spell's own body,** such as a projectile changing its own speed. `set_motion` covers part of that.
- **Free mode gets stricter:** it can now fail on things that used to be fine.

## Step 2: the new words

Current state of the prototype (07.11.). On top of step 1: the Elden Ring additions (`look`, `Attack`, anchor `nearest`, projectile `radius`, `pierce` up to 20, zones that follow, filter on `on_enter`, `dark`, `earth`, `rooted`), plus `invisible`, `poisoned`, `poison`, `wind`, and `offset` up to ±50. The prompt teaches them in one line each, and the few-shot examples now show `look` and the new shape of `on_enter`. Copies of step 1's prompt and examples: `system_step1.md`, `examples_step1.json`. Same descriptions and settings, plus Artem's 11 Elden Ring spells (not the sword), each model once. **Development data, not a measurement.** Logs: `runs/draft-v03-step2-*.jsonl`.

Constrained valid, step 1 → step 2:

| Model | Dev (of 36) | Dev, free | Depth-2 spells (of 36) | Reached depth 2 | Elden Ring spells (of 33) |
|---|---|---|---|---|---|
| Gemma 3 4B | 36 → 36 | 19 → 17 | 36 → 36 | 10 → 11 | 33 |
| Nemotron 3 Nano 4B | 33 → 31 | 7 → 12 | 28 → 27 | 18 → 16 | 27 |
| Gemma 4 E4B | 34 → 36 | 20 → 20 | 30 → 29 | 23 → 25 | 27 |
| Gemma 4 12B | 36 → 31 | 24 → 21 | 32 → 29 | 31 → 26 | 29 |

**Why programs were rejected (constrained, 420 programs):**
- **32 for numbers.** Capped to their limits, all 32 pass. This time some were ridiculous, all by Nemotron: a light with `radius` 200, a state lasting 1000 s, radii of 50 and 80. Gemma 4 12B lost its whole torch (3 of 3) to `duration: 60` on a state limited to 30.
- **13 for `entity_budget`**, mostly the storm again.
- **2 cut off at 1024 tokens:** Gemma 4 12B's swords. New, and the reason 12B's median time on depth-2 spells rose from 6.1 to 10.1 s: `look` makes programs longer.
- **1 duplicate in `when`** and **1 `no_effect`**.

**Did the models use the new words?** Counted in programs:
- **What the few-shot examples show gets used:** `look` is in 309 of 420 programs. New elements and states appear often enough (`dark` 37, `earth` 37, `wind` 19, `poison` 17, `rooted` 12, `poisoned` 10, `invisible` 10).
- **New structure, taught only in the prompt text, rarely gets used:** zones that follow 20, anchor `nearest` 14, projectile `radius` 8, filter on `on_enter` 7, `Attack` 6, `pierce` above 5 twice, `offset` above 10 twice.

The key word for each Elden Ring spell, in how many of 3 attempts (my choice of key word, so a rough measure):

| Spell | Key word | Gemma 3 | Nemotron | E4B | 12B |
|---|---|---|---|---|---|
| `sorcery2` | anchor `nearest` | 0 | 0 | 2 | 3 |
| `sorcery4` | anchor `nearest` and `rooted` | 0 | 3 | 3 | 3 |
| `sorcery5` | `gravity` | 0 | 0 | 1 | 3 |
| `sorcery6` | `Attack` and filter on `on_enter` | 0 | 0 | 0 | 1 |
| `sorcery7` | zone that follows | 0 | 0 | 0 | 0 |
| `sorcery8` | `Attack` with an inward pull | 0 | 0 | 0 | 0 |
| `incantation1` | projectile `radius` | 0 | 2 | 0 | 0 |
| `incantation2` | motion `return` | 1 | 2 | 1 | 3 |
| `incantation3` | look `beam` or `column` | 2 | 0 | 1 | 1 |
| `incantation4` | `seek` with a formation | 3 | 1 | 2 | 2 |
| `sorcery3` | `on_after`, then `seek` | 0 | 0 | 0 | 0 |

**My reading:**
- **The words fit, but models mostly don't find them without an example.** Gemma 3 uses only `look` and the new elements. Gemma 4 picks up `nearest` and `rooted` where they're obvious. Hardly any model built the portal, the stream or the dark orb as intended. The dark orb from 12B destroyed attacks that came near instead of drawing them in, which is a reasonable reading.
- **A new kind of nonsense:** 12B turned "spirit orbs" into a `self` spell that makes the caster `invisible` for 0.1 s, six times over, in all 3 attempts. A new word can also mislead.
- **Few-shot examples decide a lot.** That matches step 1. Adding examples for `nearest` or `Attack` would probably raise their use, but if the examples resemble the Elden Ring spells, the test set stops being independent.
- **Capping numbers now has evidence:** it would have rescued all 32 rejections, and the ridiculous numbers have appeared. *Decided since, see below.*

**With capping** (`recheck.py` on the same logs; no new model calls), constrained valid:

| Model | Dev (of 36) | Depth-2 spells (of 36) | Elden Ring spells (of 33) | Programs capped (of 105) |
|---|---|---|---|---|
| Gemma 3 4B | 36 | 36 | 33 | 0 |
| Nemotron 3 Nano 4B | 35 | 30 | 32 | 12 |
| Gemma 4 E4B | 36 | 31 | 31 | 9 |
| Gemma 4 12B | 36 | 31 | 33 | 11 |

What's left: `entity_budget` 16, cut off at 1024 tokens 2, `no_effect` 1, duplicate in `when` 1. Three capped programs then failed `entity_budget` instead, because they had only been rejected for a number before. Capping hardly matters in free mode (2 programs): there, the errors are structure and broken JSON. On step 1's logs, capping rescues 11 programs (10 constrained, 1 free).

## Without few-shot examples

Artem's question (07.11.): how much do the examples bias the answers? Same prompt as step 2 without the six examples, on the 12 depth-2 spells and the 11 Elden Ring spells, constrained, with capping, each model once. **Development data, not a measurement.** Logs: `runs/draft-v03-step2-noexamples-*.jsonl` (`try_models.py --no-examples`).

With examples → without:

| Model | Valid (of 69) | Reached depth 2 (of 36) | Elden key word (of 33) | Median output tokens | Median s |
|---|---|---|---|---|---|
| Gemma 3 4B | 69 → 62 | 11 → **0** | 6 → 9 | 358 → 589 | 4.8 → 8.2 |
| Nemotron 3 Nano 4B | 62 → 65 | 17 → **4** | 8 → 6 | 163 → 475 | 2.1 → 5.5 |
| Gemma 4 E4B | 62 → 58 | 28 → 34 | 10 → 15 | 245 → 402 | 4.3 → 6.5 |
| Gemma 4 12B | 64 → 64 | 27 → 29 | 16 → 21 | 251 → 504 | 7.6 → 14.6 |

**What this shows:**
- **Validity hardly depends on the examples.** Constrained decoding and the schema carry it. What fails without examples is mostly `entity_budget`.
- **The bias is real and goes both ways.** `look` drops from 58–59 programs per model to 0–21, so it came from the examples. New structure rises without them, for example anchor `nearest` from 0–6 to 3–12 programs, and the Gemma 4 models hit more Elden key words. Projectile `radius` jumps (12B: 0 → 41 programs, mostly a default-looking `1` or `2`), so without examples models also fill in fields they don't need.
- **The small models need the examples for depth:** without them, Gemma 3 never reaches depth 2 and Nemotron does 4 times. The Gemma 4 models get there on their own.
- **Without examples, programs get about twice as long and slower,** despite a prompt shorter by about 1000 tokens. Next to the game that matters (FF1): 12B's median doubles to 14.6 s here.
- **Repeatability is near zero either way:** in 0–2 of 23 descriptions per model were all three attempts the same program, without name and style. That's temperature 0.7, not the examples.

**Why without examples is slower (checked 08.11.):** not speed per token, which stayed the same (12B 34.8 vs. 35.1 tokens/s), and not the prompt, which comes from the cache after the first call in both cases. The models write about twice as much: every model indents its JSON without examples, about half the characters are whitespace, and the content without whitespace is also 25–65 % longer. Gemma 3 indents even with examples. Forbidding whitespace would be a cheap speed gain for FF1, not tried yet.

### Trimmed examples

Decided by Artem (08.11.): keep the examples, but trim them. `look` now appears in two of the six (Incendio's `cloud`, the sentinel's `spear`), instead of in all six. Nothing else changed. Same set and settings, with capping. Logs: `runs/draft-v03-trimmed-*.jsonl`.

Full → trimmed:

| Model | Valid (of 69) | Reached depth 2 (of 36) | Programs with `look` (of 69) | Elden key word (of 33) | Median s |
|---|---|---|---|---|---|
| Gemma 3 4B | 69 → 69 | 11 → 11 | 59 → 24 | 6 → 2 | 4.8 → 4.3 |
| Nemotron 3 Nano 4B | 62 → 65 | 17 → 18 | 59 → 29 | 8 → 9 | 2.1 → 2.0 |
| Gemma 4 E4B | 62 → 61 | 28 → 24 | 59 → 26 | 10 → 11 | 4.3 → 4.2 |
| Gemma 4 12B | 64 → 64 | 27 → 30 | 58 → 41 | 16 → 14 | 7.6 → 6.6 |

**Trimming did what it should and cost nothing visible:** `look` is no longer in nearly every program, while validity and depth stay where they were. It doesn't bring the new structure into use: `nearest`, `Attack` and the filter on `on_enter` appear as rarely as before, since no example shows them either way. The changes in key words (±4) are within what three attempts per spell can show.

### No whitespace in the output

Tried 08.11. on Artem's request, and **adopted by him the same day** (decision 11). `try_models.py` now uses it by default. llama.cpp's grammar, built from the schema, allows spaces and line breaks between JSON tokens, and most models indent. `drafts/dsl-v0.3/gbnf.py` builds the grammar from the schema itself, with an empty whitespace rule, and `try_models.py --compact` sends it in place of the schema. The only possible output is then compact JSON on one line. Same as the trimmed run otherwise. Logs: `runs/draft-v03-compact-*.jsonl`.

Trimmed → compact grammar:

| Model | Valid (of 69) | Reached depth 2 (of 36) | Median output tokens | Median s (longest) | Total s for 69 spells |
|---|---|---|---|---|---|
| Gemma 3 4B | 69 → 67 | 11 → 20 | 319 → 162 | 4.3 → **2.4** (9.7 → 5.6) | 314 → 175 |
| Nemotron 3 Nano 4B | 65 → 64 | 18 → 17 | 156 → 156 | 2.0 → 2.0 (4.7 → 6.7) | 150 → 149 |
| Gemma 4 E4B | 61 → 61 | 24 → 25 | 264 → 145 | 4.2 → **2.2** (11.0 → 11.2) | 322 → 177 |
| Gemma 4 12B | 64 → 65 | 30 → 31 | 216 → 162 | 6.6 → **5.0** (25.4 → 14.9) | 542 → 368 |

**What this shows:**
- **A third to almost half of the time disappears** for the three models that indent. Speed per token stays the same: they just write less.
- **Nemotron is the control:** it already wrote compact JSON, and nothing changes for it, not even the output tokens. So the hand-built grammar costs no time, and it accepts the same programs as llama.cpp's.
- **The spells don't get worse** by these measures: validity, depth, word use and Elden Ring key words stay within the usual spread. Gemma 3 even reached depth 2 more often (11 → 20), which may be chance.
- **For the game:** the game sends the schema today (`response_format`). It would send the grammar instead, which `export_game` could write next to the schema. The validators don't change: they still check against the schema.
- **Not covered:** a converter of my own instead of llama.cpp's. Outputs are always validated against the schema, so a mistake in it could only make the grammar too strict, not let wrong programs through. Nemotron's identical results suggest it isn't too strict either.

## Step 1: the structure with free numbers

Current state of the prototype (07.11.), with decisions 6 and 8 and without the new words. Same descriptions, seeds and settings as the runs below, each model once. **Development data, not a measurement.** Logs: `runs/draft-v03-step1-*.jsonl`.

"Lists → free" compares against the trial below, where numbers came from lists.

| Model | Dev, constrained valid (of 36) | Dev, free valid | Depth-2 spells, valid (of 36) | Reached depth 2 |
|---|---|---|---|---|
| Gemma 3 4B | 36 → 36 | 23 → 19 | 35 → 36 | 12 → 10 |
| Nemotron 3 Nano 4B | 36 → 33 | 7 → 7 | 31 → 28 | 18 → 18 |
| Gemma 4 E4B | 36 → 34 | 15 → 20 | 30 → 30 | 27 → 23 |
| Gemma 4 12B | 36 → 36 | 23 → 24 | 33 → 32 | 32 → 31 |

E4B's dev figure counts one program as valid that the run itself rejected: I had set the lower limit of `ring.inner` to 0.5, against v0.2's 0. Fixed afterwards, and that program now passes.

**What this shows:**
- **Free numbers cost little here.** Numbers caused 10 rejections in 288 constrained programs, and models still wrote mostly the same numbers as before: 94 % whole, and only 13 values for `radius`, `interval` or `factor` fell outside the old lists. With so few runs, the differences between the two tables can be noise, especially in free mode.
- **The numbers weren't ridiculous.** Nothing as extreme as `lifetime: 1000`. The 10 rejected programs, some with more than one bad value:

| Value | Limit | Reading |
|---|---|---|
| `offset.up` 20 and 50, in meteors | ±10 | Sensible: the limit is too low for "from the sky" |
| `speed` 0, for a mine | 1 | Sensible, though a mine shouldn't be a moving projectile |
| `duration` 60 on a zone, 300 on an effect | 30 | Long, not absurd |
| cone `length` 50 | 15 | Far too big for what it's meant to be |
| `range` 0.5, twice | 1 | Just below |
| `factor` 5 with `duration` 0.5 | 4 and 1 | Just outside |
| `lifetime` 0 | 0.1 | A body that vanishes at once |

So every one of these spells would run if the number were capped, which supports your idea. Raising the `offset` limit would also help. Whether a capped spell still does what was asked isn't checked here.
- **`entity_budget` still rejects more than numbers do:** 12 of the 144 depth-2 programs, against 6 for numbers.
- **`burst` was used this time:** as the main body in 14 of 288 programs, but 11 of them by Nemotron, and Gemma 4 12B never used it. Weak evidence for decision 4 either way.
- **Decision 8 isn't tested yet.** `exclude_caster` appeared in 6 of 288 programs. Whether models understand the rule needs a look at the programs and a description written for it, and playing it needs the interpreter.
- **Time and prompt:** no slowdown (median 1.2–3.0 s on the dev set, 2.2–6.1 s on depth-2 spells). The prompt is about 2750 tokens, slightly shorter than with the lists.

## Trial with depth 2 and the new few-shot examples

With numbers from lists, as the draft was before decision 6. 12 descriptions that need depth 2 (`drafts/dsl-v0.3/depth2_descriptions.jsonl`: one of Artem's, 11 of mine) × 3 seeds, constrained, no game running. **Development data, not a measurement.** Logs: `runs/draft-v03-depth2schema-*.jsonl`.

| Model | Reached depth 2 (of 36) | Valid | Rejected | Median s (longest) | Median tokens |
|---|---|---|---|---|---|
| Gemma 3 4B | 12 | 35 | 1 schema | 4.9 (6.8) | 364 |
| Nemotron 3 Nano 4B | 18 | 31 | 5 budget | 2.2 (3.8) | 176 |
| Gemma 4 E4B | 27 | 30 | 6 budget | 5.5 (8.7) | 344 |
| Gemma 4 12B | 32 | 33 | 3 budget | 6.2 (23.8) | 200 |

**Depth follows model size and family here, and Gemma 3 gets left behind.** My reading of one seed per description, with no reference programs:
- **Gemma 4 12B** mostly builds what was asked. Your raining fireball comes out as projectile → 5 falling projectiles → burning zone, and the mines, chain, cluster bomb and thorns also work as chains. Weaker: the meteor's rocks leave fire at launch rather than on landing, the swords spawn two bodies by hand, and the black sphere stays at depth 1 and misses the pull.
- **Gemma 3 4B** gets only the chain right. Otherwise it often stays shallow or adds unrelated effects: it starts the raining fireball as a `burst`, and the ice spear has no wall at all.

**What else this shows:**
- **The vocabulary gap is visible:** "poisons" became `petrified`, since there's no poison state.
- **The few-shot examples shape the answers:** 12B built the storm cloud and the healing spring as `orb` → projectile → zone, the exact shape of `frost_sentinel`, instead of a zone. So these models partly copy rather than compose, and my spells are not independent of my examples.
- **`entity_budget` is now the only rule that rejects much:** 14 of 144 programs, 8 of them the storm. A reasonable spell can fail: an orb lasting 30 s that spawns every second makes more than 32 bodies. The budget or the lifetimes may need rethinking; the engine could also just stop spawning at the limit (C-14).
- **`uniqueItems` isn't enforced:** the one schema failure was `when: ["max_range","max_range"]`. A small fix: make `when` one word out of `impact`, `max_range`, `both`.
- **Time next to the game is untested.** Played by hand, 12B ran at 4–6 tokens/s next to the game, against 34 here, so its longest spell here could take minutes. That's an estimate.

Dev set with this state, against the table below, 36 calls per mode:

| Model | Constrained valid | Free valid | Programs with `spawn` (depth 1 draft → now) | Median s |
|---|---|---|---|---|
| Gemma 3 4B | 36 | 23 | 0 → 6 | 2.7 |
| Nemotron 3 Nano 4B | 36 | 7 | 0 → 10 | 1.3 |
| Gemma 4 E4B | 36 | 15 | 10 → 10 | 2.1 |
| Gemma 4 12B | 36 | 23 | 7 → 7 | 2.9 |

The two new examples brought `spawn` back on the small models and raised free validity. At 50 KB the schema causes no visible slowdown. The prompt is now about 2800 tokens, about 3 % shorter than v0.2.

## First trial on the dev set, with depth 1

Same design as the first model comparison: 12 descriptions × 3 seeds, same sampling and server settings, `strip` fence policy. Each model ran once. **Development data, not a measurement.** Logs: `runs/draft-v03-*.jsonl`.

| Model | Constrained valid, v0.2 → v0.3 | Free valid, v0.2 → v0.3 | Median s, constrained | Median characters |
|---|---|---|---|---|
| Gemma 3 4B | 27 → **36** of 36 | 11 → 15 | 3.4 → 3.3 | 672 → 607 |
| Nemotron 3 Nano 4B | 12 → **34** | 6 → 6 | 1.5 → 1.2 | 408 → 304 |
| Gemma 4 E4B | 21 → **36** | 9 → 14 | 2.3 → 2.2 | 517 → 403 |
| Gemma 4 12B | 28 → **36** | 17 → 21 | 6.7 → 3.5 | 623 → 333 |

"Valid" for v0.3 means the draft schema plus `no_effect`; `entity_budget` wasn't checked in this first trial. The grammar compiles and runs at the same speed despite twice the schema size (41 KB vs. 19 KB compact). The prompt was about 18 % shorter then, before the two longer few-shot examples.

### What this does and doesn't show

- **It shows the responsibility moved, as intended.** Under constrained decoding almost nothing can fail any more. In free mode the errors are now L1 or missing brackets.
- **It does not show that spells got better.** Validity went up largely by construction, so this table can't support the claim that the language is better. No fidelity was measured.
- **Valid nonsense is now the real problem.** On reading one seed per description, Gemma 4 12B looks mostly right (it even builds the mine and the split). Gemma 3 4B is not: its "fireball that splits" doesn't split and carries the caster to the caster, and its wall appears at the caster instead of the aim point. That's my reading, with no reference programs.
- **Side effect: Gemma 3 and Nemotron stopped using `spawn` altogether** (3 → 0 and 7 → 0 programs; E4B 8 → 10, 12B 12 → 7). The likely cause is the prompt: Bombarda was the only few-shot example with `spawn`, and it no longer needs one. *Fixed since: two few-shot examples with `spawn` went in, see above.*
- **`burst` was never used** (0 of 144), though Incendio teaches it. The dev set has no plain "cone of fire" description, so this is weak evidence, but `burst` might not earn its place.
- **Repeatability hardly moved:** identical programs across seeds, without presentation, 2 → 2, 0 → 0, 0 → 0, 0 → 3 of 12. The freedom left is in the choices themselves, not in the spelling.
- **Don't overread the prompt:** I wrote it for the draft, and C-29 already notes how sensitive results are to a single line.

## What this means for the thesis

- **FF3 changes:** the gap between constrained and free partly reflects how much the schema now enforces. That's a legitimate result, but it has to be described that way.
- **Validity stops telling models apart under constrained decoding.** The difference moves to fidelity, so reference programs and a fidelity measure become essential, not optional. Otherwise the thesis reports 100 % and says nothing.
- **Running v0.2 and v0.3 on the same descriptions** shows the DSL's share in the results, which is your concern from before. The table above is a first impression of that.
- **The comparison with Drake & Dong gets simpler:** our L1 is now closer to what they measure as validity, and we add a guarantee they don't have.

## What it would cost

Everything downstream of the language: `vocab.py` and the generators (schema, prompt doc, game export, and the compact grammar for the game, which the game then sends instead of the schema), L2, salvage and the canonical form in Python, the C++ validator (mostly deleting) and its parity file, the 17 valid and 28 invalid fixtures, the few-shot examples, and the interpreter in C++ (events as fields, `area`, `burst`, inherited style, engine-side tag checks). v0.2 run logs stay as they are, tied to the tag `iteration-2`. Not estimated in hours, but the interpreter is the largest part, and C++ builds are slow here.

## Decisions

All by Artem, 07.11.2026.

| # | Question | Decision |
|---|---|---|
| 1 | Events as fields and targets by context, the core of the draft? | **Yes.** Keep an eye on whether it restricts us later |
| 2 | Depth 1 instead of 2? | **Depth 2 stays** |
| 3 | `area` next to `occupants`? | **Yes** |
| 4 | Keep `burst`, or use `zone` with a short `duration`? | **Keep for now.** He generally wants symbols to be real building blocks where that's viable, so `burst` remains a candidate for removal. **Kept for the freeze (11.11.):** models used it for 56 of 1,402 bodies in the v0.3 trials, and two Elden Ring spells need exactly one instant hit in a shape |
| 5 | `required_filter` becomes the engine's job? | **Yes:** `destroy` implies that it only covers destructibles |
| 6 | All numbers from allowed lists and whole numbers? | **No: the model picks the number.** After step 2 showed ridiculous numbers: **numbers out of range are capped, not rejected** |
| 7 | Sub-spells always inherit the style? | **Yes for now.** He has no reasonable spell that needs otherwise |
| 8 | Do `area` and `occupants` include the caster? | **Decided by effect,** see below |
| 9 | Elden Ring additions? | **Yes, in two steps:** first the structure with a quick model run, then the words |
| 10 | Few-shot examples? (08.11.) | **Keep them, trimmed:** `look` in two of six |
| 11 | Whitespace in the output? (08.11.) | **No:** constrained decoding uses a grammar without whitespace (`gbnf.py`), sent instead of the schema |

Actions stack: an event holds a list of up to 6 actions, run in order, so Bombarda both damages and destroys.

### Numbers (decision 6)

**DECISION (mine, as the simplest way to carry this out):** types and ranges are v0.2's again. Decimals such as `radius` have a range in the schema, which llama.cpp doesn't enforce (C-01), and L1 rejects what's outside it. Whole numbers stay only where v0.2 had them (`count`, `bounce`, `pierce`, `amount`, `angle`), and the grammar enforces those.

- **Why keep the ranges:** a rejected number shows up in the logs, which is the evidence for the later decision on capping. Without limits the engine would also have to survive `interval: 0` or a radius of a million from day one.
- **What it costs:** under constrained decoding, numbers can fail L1 again, so the 36 of 36 with lists no longer holds by construction (see "Step 1").
- **Capping, decided by Artem 07.11. after step 2:** a number outside its range is set to the nearest limit before validation, instead of rejecting the program. In the prototype this is `drafts/dsl-v0.3/cap.py`. It follows the schema to find each number's own field, and the trial logs list every change under `capped`. `recheck.py` re-evaluates old logs this way.
  - **For the implementation:** it changes the program, so it has to go into both validators (C-33), before the canonical form. The game should log it too.
  - **For the thesis:** report how often numbers were capped, next to validity. Otherwise capping hides that the model wrote nonsense, and a capped spell may not do what was asked: a light with radius 200 becomes 30.

### Who `area` and `occupants` affect (decision 8)

| Effect | Caster | Source |
|---|---|---|
| `damage` | Included | Artem: typical explosions hurt you too |
| `impulse` | Left out | Artem: "push everything around me" |
| `apply_state` | Left out | Artem: "levitate everything around me" could be both, but more likely without you |
| `heal`, `remove_state` | Included | From my proposal: Healing Field should heal you |
| `carry`, `teleport`, `modify_property`, `kill` | Left out | **DECISION, mine:** like the others that act on things around you. Killing yourself by accident seemed the worse default |
| `destroy` | Doesn't matter | The caster isn't `Destructible` |

No new words are needed to go the other way: `damage` that spares you uses the existing `exclude_caster` filter, and "levitate everyone including me" stacks a second effect on `{ "select": "caster" }`.

- **Weak spot:** `apply_state` makes no difference between good and bad states, so an exploding ice bomb can damage you without freezing you.
- **Not covered:** `subject`. This rule doesn't say what happens when you walk into your own trap.
- **An engine rule:** the interpreter has to apply it, and the prompt has to teach it.

## Interpreter choices (Iteration 3, steps 5 and 6)

Made while bringing v0.3 into the game, marked DECISION in the code. Easy to change:
- **`on_near` and the `seek` motion never pick the caster or the body itself.** Otherwise a spell cast at the caster would find the caster at once. An effect targeting `nearest` still can.
- **`on_near` fires once per body,** on the nearest thing in range that passes the filter, as v0.2's `target_in_range` did.
- **A body placed at `this` doesn't follow its anchor,** even with `follows_anchor`: `this` is where the parent was when it spawned the body.
- **A ray's `on_hit` happens where it hit:** `this` and `area` mean the hit point, not the start of the ray.
- **A projectile that reaches its `max_range` without stopping fires `on_expire`,** as the prompt says ("when its time or range runs out").
- **Anchor `nearest`:** the closest matching thing around the caster, or around the parent for a spawned body; offsets go by that thing's facing, so `forward: -3` is behind it. **If nothing is in range, the body doesn't appear.**
- **Projectile `radius`:** the collision sphere stays small, so a wide projectile doesn't catch on the ground; everything that passes within the radius is hit once and counts against `pierce`.
- **`rooted` stops movement** like `frozen` and `petrified`; **`poisoned` does 2 damage a second** like `burning`; **`invisible` hides the actor.** The new elements only get a color.
- **`look` is drawn as a debug shape** on projectiles and orbs, and marks the middle of zones, bursts and barriers.
- **The engine rules (decision 5):** `destroy` acts on `Destructible` and `Attack`, `kill` on `Creature`, `teleport` on the caster, `Creature` and `Movable`; everything else is ignored. **Decision 8:** `area` and `occupants` spare the caster except for `damage`, `heal` and `remove_state`; the list goes from `vocab.INCLUDES_CASTER` to the game through `runtime.json`.

## Vocabulary: step 2, not in this draft

The Elden Ring additions come first (`docs/findings/elden-ring-vocabulary-breakdown.md`). Further candidates from what people typed. Each word needs interpreter code, and every addition makes the prompt longer. The coverage test planned in the spec (about 100 descriptions from many games) would give better evidence than my list.

| Want | Possible addition |
|---|---|
| "vanish" | A state `invisible` |
| "falling stars", "let the sky fall" | Anchor above the aim point, or a formation `rain` |
| "fart", poison cloud | Elements like `poison`, `earth`, `wind`; `vfx: cloud`; states like `poisoned` |
| A beam that keeps hurting | A lasting `ray`, or `beam` |
| "dim all lights" | Effects on the level itself. Larger, and a design question |
| Making matter, as in Drake & Dong's `manifestation` | Larger; a different idea of what a spell is |
