# Elden Ring-inspired spells: what vocabulary is missing, and does v0.3 hold?

*07.11.2026. Artem wrote 12 descriptions (`drafts/dsl-v0.3/depth2_descriptions.jsonl`). This breaks down 11 of them; the sword (`sorcery1`) is left out on purpose. Input for his decisions on `docs/dsl-v0.3-draft.md`.*

Every program below exists twice in `drafts/dsl-v0.3/elden_breakdown.json`: as close as today's v0.3 gets, and with the additions. `check_elden.py` validates all of them. The programs are mine, not a model's, and how well they capture each spell is my judgement.

## Result

**v0.3's architecture holds.** All 11 spells fit, with additions that are new words or fields. None needs a new body type, a new kind of structure or a new L2 rule.

| Check | Result |
|---|---|
| Programs valid (today's schema / with additions) | 11 of 11 / 11 of 11 |
| Schema with all additions | 53 KB instead of 50 KB, about 7 % more |
| Hand-written L2 rules added | 0 |
| Does llama.cpp accept the extended grammar? | Yes: 11 calls on Gemma 4 12B, all valid, 33–36 tokens/s, as fast as without. That prompt doesn't describe the new words, so this tests the grammar, not whether models use them |
| Existing few-shot examples that break | 2 (`spark_trap`, `frost_sentinel`), only because `on_enter` changes shape. Quick to rewrite |

**Surprise: none of the 11 needs depth 2.** Ten fit in depth 0, and the portal in depth 1. These spells are rich in *what they are*, not in how deep they nest. This doesn't argue against depth 2, which stays as decided: the chains in the other 12 spells need it. It does say that vocabulary will unlock more of these spells than depth will.

## Spell by spell

"Today" is how close the current draft gets, by my judgement.

| Spell | Today | What it's missing | Depth |
|---|---|---|---|
| `sorcery2` bolt from behind the closest enemy | Partly: player must aim at the enemy, and "behind" is only seen from the player | Place a body at the nearest enemy | 0 |
| `sorcery3` orbs fly outward, then home in | **Fully:** `fan` of 360°, `on_after` → `set_motion` seek | Only `look` | 0 |
| `sorcery4` rocks from the floor, immovable enemy | Partly: at the aim point, `petrified` topples instead of holding | Place at nearest enemy, state `rooted`, element `earth`, `look` | 0 |
| `sorcery5` magic bomb in an arc | **Fully:** `gravity` + `area` | Only `look` | 0 |
| `sorcery6` portal turns attacks into homing orbs | Barely: a barrier that blocks, no orbs | Tag `Attack`, filter on `on_enter`, zones that follow, `look` | 1 |
| `sorcery7` big magic stream | Close: a `line` zone, but it doesn't follow your aim | Zones that follow, `look` | 0 |
| `sorcery8` dark orb draws in attacks | Partly: it pulls everything | Tag `Attack`, element `dark`, `look` | 0 |
| `incantation1` flying ring pushes what it touches | Partly: a thin projectile through 5 things at most | Projectile `radius`, higher `pierce`, `look` | 0 |
| `incantation2` boomerang rings | Close: only thin | Projectile `radius`, `look` | 0 |
| `incantation3` beam of light falls in a circle | Close: only the look is missing | `look` | 0 |
| `incantation4` many strings home in | Close: "many" stops at 8 | `look`; perhaps a higher `count` | 0 |

The hardest one, showing how far ordinary pieces go:

```jsonc
// sorcery6: a zone in front of the player. Whatever hostile attack enters is destroyed
// and becomes an orb that circles the player for 2 s, then hunts an enemy.
{"name":"Warding Portal","style":{"element":"arcane","vfx":"swirl"},
 "body":{"type":"zone","at":{"anchor":"caster","offset":{"forward":1.5}},"shape":{"kind":"disc","radius":2},"duration":5,
   "follows_anchor":true,"look":"portal",
   "on_enter":{"filter":{"tags":["Attack"]},"do":[
     {"effect":"destroy","target":{"select":"subject"}},
     {"spawn":{"type":"projectile","at":{"anchor":"caster","offset":{"up":1}},"speed":10,
       "motion":{"kind":"orbit","anchor":"caster","angular_speed":3},"look":"sphere",
       "on_hit":[{"effect":"damage","target":{"select":"subject"},"amount":20}],
       "on_after":{"time":2,"do":[{"set_motion":{"kind":"seek","range":30,"turn_rate":"high","filter":{"tags":["Enemy"]}}}]}}}]}}}
```

## The additions

| Addition | For | Kind of change | Note |
|---|---|---|---|
| **`look`** on every body: `sphere`, `ring`, `spear`, `shard`, `rock`, `bubble`, `string`, `blade`, `portal`, `beam`, `column`, `cloud` | 10 of 11 | One optional field | Presentation only, so FF2's `strip_presentation` must drop it, like `color`. Until there's real art it can only change the debug drawing |
| **Tag `Attack`** | `sorcery6`, `sorcery8` | One more word, but a bigger idea | Hostile attacks become things in the world that spells can select. `destroy` has to work on them. No new verbs needed |
| **Anchor `nearest`** with `range` and `filter` | `sorcery2`, `sorcery4` | Placement gets a second form | The engine must decide what happens when nothing is in range. Fizzle seems simplest |
| **Projectile `radius`** | `incantation1`, `incantation2` | One optional field | How wide it hits. Drake & Dong's projectile has this too |
| **`follows_anchor` on zones** | `sorcery6`, `sorcery7` | Same field as orbs and barriers | Should turn with the anchor for a beam to follow the aim |
| **Filter on `on_enter`** | `sorcery6` | `on_enter` becomes `{ do, filter? }`, like `on_near` | Without it, `spawn` fires for anything entering, because a filter only sits on targets. Also makes traps better in general |
| **Higher `pierce`** | `incantation1` | Range only | "Everything it touches" |
| **`dark`, `earth`, `rooted`** | `sorcery4`, `sorcery8` | Words in existing lists | The cheap kind; the rest of the vocabulary can grow the same way |

The first three matter most. **Worth noting about `look`:** it does for players what the words can't: most of these spells are recognisable by how they look, and today nearly every projectile is the same dot.

## Back to the architecture

**What the spells confirm:**
- **Events as fields** held up: the portal needed no new event. An `on_block` on barriers was my first idea, and a zone with a filtered `on_enter` made it unnecessary.
- **Targets by context** held up: every target in these programs was offered where it's needed.
- **One verb list held up:** drawing in attacks is just `impulse` inward, on `area`, filtered to `Attack`. Nothing here needed a canned `portal` or `absorb` effect, so AD-01 stands.
- **Rules stay out of L2:** all additions are either free of conditions or the engine's job.

**Where it's under some strain, none of it blocking:**
1. **Multi-phase spells:** one `on_after` per body covers "outward, then home". A third phase needs a `spawn`. Allowing a list of `on_after` would be a small change if players ask for it.
2. **Filters on events are uneven:** `on_near` and now `on_enter` have them, `on_hit` doesn't. So "if it hits an enemy, spawn this" can't be said. Making `on_hit` the same shape is consistent but costs tokens on the most common event. I'd wait.
3. **Two ways for a few things:** a stream could be a `zone` or a `ray`, and a wide projectile is close to a moving zone. I chose `radius` over moving zones to keep one kind of moving thing. FF2 will show some of this as variation.
4. **Hostility is assumed, not modelled:** `Attack` works if the engine tags only enemy attacks. There's still no real idea of teams (spec question 6).
5. **Holding a spell isn't there:** a stream lasts a set time. Holding the button to keep it going would be a change to how casting works, not to the language. Not needed by these descriptions.

## What it means for your open decisions

| Decision in the draft | What these spells add |
|---|---|
| 1 Events as fields, targets by context | Supports it |
| 3 `area` next to `occupants` | Supports it: used by `sorcery5`, `sorcery8` |
| 4 Keep `burst`? | **Now has a case:** `sorcery4` and `incantation3` are exactly one instant hit in a shape |
| 5 `required_filter` to the engine | Supports it. The engine rule grows: `destroy` also works on `Attack` |
| 6 Numbers from allowed lists | Mostly fine. `count` up to 8 is low for "many", `pierce` needs more, and `on_after` at 1 s or more may be coarse |
| 7 Sub-spells inherit the style | No spell here needs a different element in a sub-spell, but they do need a different look, which `look` per body solves |
| 8 Caster in `area` and `occupants` | Not decided by these: all of them filter on `Enemy` or `Attack` |

Also: removing the `subject` anchor in v0.3 caused no problem here. `sorcery2` and `sorcery4` need a target at cast time, which is the new `nearest` anchor.

## What this doesn't show

- **Whether models will use the new words.** The prompt hasn't been extended, and adding them makes it longer (my estimate: a few percent).
- **Whether these descriptions are representative.** Artem chose them as ones that seemed possible, so the sample leans towards spells that fit. A broader list could still break something.
- **Playing it.** `sorcery6` and `sorcery8` can't be seen in the game until something shoots at the player: the test level has only a dummy that doesn't attack. Everything here also needs the interpreter, which still speaks v0.2. Much of the movement exists there already (`fan`, `seek`, `orbit`, `return`, `set_motion`, `line` zones); new would be mostly the `nearest` anchor, `radius`, `look`, following zones, `Attack` and `rooted`.
