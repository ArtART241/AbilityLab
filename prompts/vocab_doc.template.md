# Spell language

`field?` means optional. `a|b|c` means one of these. `1..80` means any number in that range, decimals allowed. `whole 2..8` means a whole number. Units: metres, seconds, m/s, degrees.

**spell**: { name: text (creative, usually 1-4 words), style: { element: <<ELEMENTS>>, color?: hex like #FF7A1A, vfx?: <<VFX>> }, body: one of the bodies }

## Bodies

Every body has a `type`. Every body but `self` can have `look?`: what it looks like, one of <<LOOKS>>. `actions` is a list of up to <<MAX_ACTIONS>> effects, run in order.

- `self`: acts on the caster at once. { on_start: actions }. Target only `caster`.
- `projectile`: a moving object. { at, speed: <<speed>>, direction?: <<BODY_DIRECTIONS>> (default: forward, where the caster looks), gravity?: <<gravity>>, max_range?: <<max_range>>, lifetime?: <<projectile_lifetime>>, formation?, motion?, radius?: <<projectile_radius>> (how wide it hits), bounce?: <<bounce>>, pierce?: <<pierce>>, stick_on_impact?: true, aim_assist?: <<AIM_ASSIST>>, light?, on_start?: actions, on_hit?: actions, on_stop?: { when: list of <<STOP_WHEN>>, do?: actions }, on_expire?: actions, on_after?: { time: <<time>>, do: actions }, on_every?: { interval: <<interval>>, do: actions }, on_near?: { range: <<near_range>>, filter?, do: actions }, on_recast?: actions }
- `ray`: an instant line that hits the first thing. { at, range: <<ray_range>>, direction?: <<BODY_DIRECTIONS>> (default: forward), on_hit: actions }
- `burst`: hits everything in a shape once, right away. { at, shape, falloff?: linear, on_start: actions }. Only as the cast spell, not spawned.
- `zone`: an area that lasts. { at, shape, duration: <<zone_duration>>, falloff?: linear, follows_anchor?: true, light?, on_start?: actions, on_enter?: { filter?, do: actions }, on_every?, on_after?, on_expire?: actions, on_recast?: actions }
- `orb`: an object that stays in place or stays with its anchor, e.g. a light. { at, lifetime: <<orb_lifetime>>, follows_anchor?: true, light?, on_start?, on_expire?, on_after?, on_every?, on_near?, on_recast? }
- `barrier`: a solid shape that blocks things. { at, shape, lifetime: <<barrier_lifetime>>, blocks: list of <<BLOCKABLE>>, follows_anchor?: true, light?, on_start?, on_expire?, on_recast? }

`on_hit` fires when it hits something. `on_stop` when it stops at one of `when`. `on_expire` when its time or range runs out. `on_near` once, when the first thing comes within `range`. `on_enter` when something enters the zone. `on_recast` when the player casts again.

`follows_anchor: true` makes the body move with the caster. It works only with the anchors `caster` and `wand_tip`; a body at `aim_point` stays where it appeared.

## Targets

Every effect has a `target`, one of:
- `{ select: caster }`: the one who cast the spell.
- `{ select: subject, filter? }`: what was hit, entered the zone or came near. Only in `on_hit`, `on_enter`, `on_near`.
- `{ select: occupants, filter? }`: everything inside this `zone` or `burst`.
- `{ select: area, radius: <<area_radius>>, filter? }`: everything around this `projectile`, `ray`, `orb` or `barrier`, or around the point it hit.
- `{ select: nearest, range: <<nearest_range>>, filter? }`: the closest thing within range.

filter: { tags?: any of <<TAGS>>, states?: any of the states, exclude_caster?: true }. `Attack` means an enemy's attack on its way, such as a hostile projectile.

`occupants` and `area` include the caster for <<INCLUDES_CASTER>>, and leave the caster out for every other effect. To change that, add `exclude_caster: true` to the filter, or add a second effect with the target `caster`.

## Effects

Every effect has `effect` and `target`.

- `damage` { amount: <<amount>> }: uses the spell's element.
- `heal` { amount: <<amount>> }
- `apply_state` { state: <<STATES>>, duration: <<state_duration>> }. `rooted` means it can't move.
- `remove_state` { state }
- `impulse` { direction: <<IMPULSE_DIRECTIONS>>, strength: <<strength>> }: a physical push.
- `carry` { to: <<CARRY_TO>>, speed: <<carry_speed>>, lift: <<lift>>, stop_distance: <<stop_distance>>, wobble?: <<WOBBLE>> }: moves it there, then lets go.
- `teleport` { to: <<TELEPORT_TO>> }
- `modify_property` { property: <<PROPERTIES>>, factor: <<factor>>, duration: <<modify_duration>> }
- `destroy`: breaks what can be broken and dispels attacks, ignores the rest.
- `kill`: kills creatures, ignores the rest.

Besides effects, `actions` can hold:
- `{ spawn: body }`: creates another body, any but `self` and `burst`. It has the spell's style. A spawned body can spawn once more, not deeper. Its `at` can also use the anchor `this`: where the parent is or what it hit.
- `{ set_motion: motion }`: changes how this projectile moves. Only on a projectile.

## Parts

- at: { anchor: <<ANCHORS>>, offset?: { forward?, up?: <<offset>> } }, or at the closest thing found when the body appears: { anchor: nearest, range: <<nearest_range>>, filter?, offset? }
- shape, by `kind`: `sphere` { radius: <<shape_radius>> }, `disc` { radius: <<shape_radius>> }, `cone` { angle: <<cone_angle>>, length: <<cone_length>> }, `box` { width, height, depth: <<box_size>> }, `ring` { inner: <<ring_inner>>, width: <<thin>> }, `line` { length: <<line_length>>, width: <<thin>> }
- formation, several projectiles, by `kind`: `ring` { count: <<count>>, radius: <<formation_radius>> }, `line` { count, spacing: <<spacing>> }, `fan` { count, angle: <<fan_angle>> }, `random` { count, radius: <<formation_radius>> }
- motion, by `kind`: `seek` { range: <<seek_range>>, turn_rate: <<LEVELS>>, filter? }, `orbit` { anchor: <<MOTION_ANCHORS>>, angular_speed: <<angular_speed>> } (it circles at the distance it starts at; the projectile's `speed` is how fast it flies once `set_motion` sends it off), `return` { after_distance: <<after_distance>> }
- light: { color: hex, intensity: <<LEVELS>>, radius: <<light_radius>> }
