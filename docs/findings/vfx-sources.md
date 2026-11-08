# Visual effects: sources and approach

*08.11.2026, desk research by a research agent before Iteration 4's effects work (about two days, Artem). Not yet checked in the editor. Fab listings loaded only partly: **license tier and engine version could not be confirmed for any Fab item**, so check both in the Fab launcher before adding anything.*

## Sources

| Source | Price | What it offers | Status |
|---|---|---|---|
| [Niagara Examples Pack](https://www.fab.com/listings/0e188eca-4e54-4fb2-a9ed-d8b8a565e600) (Epic) | free | 50+ systems for UE 5.7: explosions, impacts, trails, sparks, fire, smoke, mist, buffs/debuffs, lightning, dissolves, markers, teleport pads; Effect Types and scalability set up. [Announcement, 28.01.2026](https://www.unrealengine.com/en-US/news/discover-over-50-free-niagara-systems-ready-to-use-in-unreal-engine-5-7) | Best base. Few user parameters by design. 5.8 not confirmed |
| Content Examples (Epic) | free | Niagara demo maps (ribbons, beams, mesh particles, shapes): templates rather than finished effects | 5.7 build confirmed in a forum thread |
| [[18] Free Spells Niagara](https://www.fab.com/listings/967b7892-d46c-4d75-8121-33418a6899ce) (UrtanoVFX) | free | 18 magic effects, size and color per emitter as user parameters | Contents not itemised |
| [Free Magic Niagara](https://www.fab.com/listings/d0fe50c4-6ebe-40d5-b78a-56960832f49e) (Lord Enot) | free | Size and color changeable | Contents not listed |
| [Niagara Magic Projectiles](https://www.fab.com/listings/2c26743c-fc73-4e01-a4ec-5abd39d9acbc) (Sidearm) | ~27 € | 30 projectiles with impacts, 10 elements incl. arcane, fire, ice, lightning, poison, shadow, water, nature | Exposed parameters unclear |
| [Stylised Niagara Spell FX and status effects](https://www.fab.com/listings/10d2283d-57bd-4d59-a98b-6cf19fcc87c6) | ~4.50 € | 25 effects: projectiles, poison clouds, tornado, rock spike, portal, entangling root, shield, explosion, ice trail, status effects | Parameters not mentioned |
| [Magic Projectiles VFX: Ultimate](https://www.fab.com/listings/526c5afc-ee43-4d70-a4a7-483b32f2ed36) (Hivemind) | price unconfirmed | Muzzle, travel and impact per projectile; color, size, speed, trail exposed; 10 elements incl. wind | |

Licenses: Fab's Standard License allows use in projects, commercial or private; a university project is fine. **Don't commit pack content to a public repository:** redistributing the raw assets is what the license forbids.

## Approach for the game

- **A small set of generic systems with user parameters** (color, radius, lifetime, shape), spawned from C++ with `UNiagaraFunctionLibrary::SpawnSystemAtLocation` / `SpawnSystemAttached`, parameters set before `Activate()`, pooled with `ENCPoolMethod::AutoRelease`.
- **Element families, not one color for all:** fire, ice, lightning and so on differ in motion and texture, so roughly one system per element family per body type, with color and size as parameters. A lookup table from (element, body type, `look`) to a system.
- **States on targets as overlay materials** (`SetOverlayMaterial`): frozen, petrified, wet, poisoned, invisible (dither), asleep; particles only where needed (burning, levitating, rooted).
- **Zones and barriers:** a mesh with a translucent or fresnel material plus a few particles, rather than many large sprites.
- **Budget, with the model on the same GPU (about 4.5 GB left next to Gemma 4 12B):** cap pack textures at about 1024, use Effect Types with scalability, avoid big overlapping translucent sprites. This also matters for FF1: the model's speed should be measured next to the final effects.

## Still to make by hand

The lookup table and the C++ spawner, zone and barrier visuals per shape, meshes for the `look` words (spear, shard, blade, bubble, column), the state overlay material, and tuning per element.
