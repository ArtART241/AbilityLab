# In-game check of the 30 reference programs

The validator and the checklist only see the JSON. This check shows whether each reference also does in the game what its description says. It isn't a model run, so it's allowed before `prereg-v1` (`../decisions.md`, to-dos).

## Setup

1. Editor, Play, then **T** for the training ground: shooters and dummies (`Creature`, `Enemy`), a hurt ally (`Creature`, `Ally`), movable boxes, destructible and flammable crates. **R** resets it (targets back, leftovers and your states cleared, health refilled).
2. Console (`~`): `Spell.Cast <id>`, e.g. `Spell.Cast c3_swift_dash`. **Recast** = the same command again.
3. Helpful: `spell.DebugDraw 1` shows zones, shapes and offsets as outlines.

**Result (10.12., Artem):** every reference does what its description says, with the exceptions below; the Result column wasn't filled in row by row. No reference was changed.

- **c2_tendril:** the enemy is rooted first and pulled toward a tendril right after, although the impulse comes first in the actions. The spell still does both; the order within one event isn't what the engine shows. The weakest reference in the game.
- **c2_swamp:** the player isn't slowed (the state isn't implemented for the player character); a dummy in the swamp is slowed, in the log and in its animation.
- **c2_dark_influence:** the slow shows in the log; the gravity change is neither logged nor visible, since the dummies don't walk or jump.
- **c3_true_light:** works, but only if you run after the ball; whether the spell or the time ended the invisibility isn't obvious.
- **c3_catch_this:** the recast push doesn't reliably hit the lifted box: it may have dropped by then, or `nearest` picks another box that is closer. The idea works.
- **c3_swift_dash:** you land behind the dummy facing away from it; the delay leaves time to turn and see the push.

Fill in the last column: **ok**, or what went wrong. A problem in a reference means either the reference changes (and still has to pass `python -m harness.checklist`) or it's an engine limit, noted for the thesis.

## Level 1

| id | Do | Watch for | Result |
|---|---|---|---|
| c1_green_laser | aim at a dummy | it loses health; nothing explodes | |
| c1_giant | aim at a dummy | it grows to about 3× | |
| c1_push_away | stand among boxes | the boxes fly away from you; you don't move | |
| c1_lift | aim at a box | it floats up for a few seconds | |
| c1_superspeed | aim at a spot 10–20 m away | you're teleported there | |
| c1_feather | cast, then jump | you fall slowly for 15 s | |
| c1_disintegrate | aim at a destructible crate, then at a dummy | the crate breaks; the dummy dies or vanishes | |
| c1_illusion | cast near the shooters | you're invisible (do the shooters stop aiming at you?) | |
| c1_poison_arrow | aim at a dummy | a hit, then health ticking down for 6 s | |
| c1_kill_me | cast | your health drops to 0 (and refills) | |

## Level 2

| id | Do | Watch for | Result |
|---|---|---|---|
| c2_healing_aura | let a shooter hit you, then cast and walk to the hurt ally | your health and the ally's rise; the aura moves with you | |
| c2_swamp | cast, walk into the area ahead | you're slowed inside, normal outside | |
| c2_lantern | cast, walk away | a light stays where it was placed | |
| c2_poison_cloud | stand between a dummy and the hurt ally | the dummy is poisoned, the ally and you aren't | |
| c2_rainfall | set a flammable crate burning (`Spell.Cast incendio`), stand in front of it, cast | the fire goes out; things inside get wet | |
| c2_tendril | shoot at the floor near the dummies | the dummies are pulled toward the tendrils and then can't move. **Watch:** does rooted cancel the pull before it moves them? | |
| c2_heal_allies | stand near the hurt ally and a damaged dummy | the ally heals every second, the dummy doesn't | |
| c2_remote_explosive | throw at a wall near crates; wait; recast | nothing on impact; the explosion only on recast | |
| c2_arcane_dome | stand in the shooters' line of fire, cast | their shots are blocked; you can walk out through the dome | |
| c2_dark_influence | cast, walk up to the dummies | they're slowed and heavier while near you; you aren't | |

## Level 3

| id | Do | Watch for | Result |
|---|---|---|---|
| c3_dynamite | throw it onto the floor near crates | it lies still for about 3 s, then explodes. **Watch:** does it vanish on landing without exploding? | |
| c3_photon_star | cast near the dummies and shooters | a light above you; after 3 s six projectiles fly out and chase enemies, not the ally | |
| c3_true_light | cast `c1_illusion` first, then this, walking along behind the ball | after 2 s you're visible again. **Watch:** the ball moves on at 6 m/s, so you may be outside its 10 m radius | |
| c3_crush | aim at a dummy | it floats up; 1.5 s later it takes damage and shrinks to half | |
| c3_traitor_spears | aim at a dummy | the bolt hits; a ring of spears appears around it and homes in | |
| c3_bouncy_cluster_grenade | throw it on open floor | it bounces, explodes after 2 s, four small ones bounce and explode 1 s later. **Watch:** does it run out of bounces and vanish before the 2 s? | |
| c3_recall | cast, walk away for 5 s | you're invisible; after 5 s you're back where you cast it | |
| c3_catch_this | aim at a movable box; then recast | the box comes to you and lifts; on recast it's flung forward. **Watch:** does the recast push the box, or you? | |
| c3_fire_trail | cast and run past crates | burning patches stay behind you; crates and dummies in them burn, you don't | |
| c3_swift_dash | face a dummy within 15 m, cast | you appear 2 m from it, then it's pushed away from you. **Watch:** which side you land on (the offset goes by the dummy's own facing) | |
