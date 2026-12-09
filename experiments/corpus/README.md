# The evaluation corpus: how to write it

30 spell descriptions, 10 per complexity level, that the experiments send to every model. Decided in `../decisions.md` (O1, O2, O11).

## Who writes what

| Part | Who | Why |
|---|---|---|
| **The description**, in a player's words | Artem | It's the input of the study |
| **The intent**: one or two lines on what must happen, and what must not | Artem | Only the author knows what he meant; the checklist is built from this, not from a guess |
| **The checklist** (JSON rules) and **the reference program** | Claude drafts them from the description and the intent | The JSON is mechanical work; the validator and the checklist scoring check both |
| **Review** of checklist and reference | Artem, about 2–3 minutes per description | You have the final say on what counts as "fits" |

Write the descriptions and intents before anything is drafted, and **don't try them on any model** before the tag `prereg-v1`. Otherwise the outputs could shape the corpus.

## Format

One line per description in `descriptions.jsonl`:

```json
{"id": "c1_frost_touch", "level": 1, "description": "Freeze the enemy I'm aiming at.", "intent": "must: a frozen state on the enemy I aim at. must not: freeze me."}
```

- `id`: `c1_`, `c2_` or `c3_` for the level, then a short name.
- `level`: 1, 2 or 3 (see below). Your guess is fine; the reference program decides in the end.
- `description`: exactly what the player would type.
- `intent`: plain words, no JSON. "must" and "must not" are enough. A rule may ask for what the description **says or clearly implies** (an "aura around me" moves with me), not for what only the author has in mind. If something matters to you, put the word for it into the description.

## The three levels

Defined by the structure of the reference program (O11):

1. **Simple:** one body, at most two effects, no filter, nothing that lasts. A state counts as one effect. *"Put the creature I'm aiming at to sleep."*
2. **Composed:** more than two effects, a filter (only enemies, only burning things), or a body that lasts (zone, orb, barrier, or a projectile that stays, e.g. stuck and waiting for a recast), including one that acts every second. *"A ring of fire around me that burns enemies for five seconds."*
3. **Nested:** a body that creates another body, or something that happens a set time after the cast (`on_after`, or `on_expire` of a timed body). *"A grenade that splits into three bombs that each leave a slowing cloud."*

## Rules

- **Write like a player.** Vary the length and the style: short and blunt, long and descriptive, a bit vague now and then. Mostly concrete, though; a description that asks for nothing checkable gives a thin checklist.
- **No named spells** from games, books or films (not "Accio", not "a Fireball like in …"). The model should work from the description, not from what it knows.
- **Nothing the models have seen.** Avoid the ideas in:
  - `prompts/fewshot.json`: the seven examples in every prompt (exploding fire bolt, pull object, blue shield, fireflies, fire cone, spark trap, frost sentinel);
  - `data/dev/descriptions.jsonl`: the development set;
  - `drafts/dsl-v0.3/depth2_descriptions.jsonl`: the depth-2 and Elden Ring sets.

  A similar *kind* of spell is fine (another projectile), the same *idea* isn't. Claude will check the corpus against these files automatically.
- **It must be buildable** in the frozen language (`prompts/vocab_doc.md` is what the model sees). If unsure, write it anyway; the reference program will show it, and then it gets changed or replaced.
- **Spread it out:** different bodies (projectile, ray, burst, zone, orb, barrier, self), several elements (not everything fire), effects beyond damage (heal, push, carry, teleport, states, size or gravity changes, destroy).
- **Numbers:** fine to mention ("for five seconds") or leave out. By default the checklist doesn't check numbers (FF2 treats them separately), so "five seconds" vs. "three seconds" won't count as a miss.

## Files

- `descriptions.jsonl`: yours.
- `checklists.jsonl`: drafted by Claude, reviewed by you.
- `references/<id>.json`: one reference program per description, drafted by Claude, reviewed by you.
- `review.md`: everything above on one page per description, for reading (generated: `python -m harness.checklist --review`).

`python -m harness.checklist` checks that every reference passes the validator, fits its own checklist and has the level its description says. The rule format is in `harness/checklist.py`.
