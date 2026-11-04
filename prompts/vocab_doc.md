# Spell language

`field?` means optional. Leave optional fields out unless you need them. Units: metres, seconds, m/s, degrees.

**spell**: { name: text, up to 40 characters (creative name, usually 1-4 words), style: style, body: body, properties?: list of (property), up to 3, triggers?: list of (trigger), up to 6 }

**trigger**: { on: event, actions: list of (action), up to 6 (run in listed order) }

**action**: one of: an effect; `{ "set_motion": motion }`; `{ "spawn": { "spell": spell } }`

**body**: an object whose `type` is one of:
- `self`   // No physical body; acts on/at the caster immediately.
- `ray` { at: placement, range: number 1..40, direction?: view|toward_caster|away_from_caster|toward_subject|outward|inward|up|down (default view) }  // Instant line trace, hits the first object.
- `projectile` { at: placement, speed: number 1..80, direction?: view|toward_caster|away_from_caster|toward_subject|outward|inward|up|down (default view), gravity?: number 0..2 (default 0), max_range?: number 1..100 (default 100), lifetime?: number 0.1..180, count?: integer 1..8 (default 1), formation?: formation, motion?: motion, modifiers?: modifiers }  // Moving object.
- `orb` { at: placement, lifetime: number 0.1..300, motion?: stationary|follow (default stationary) }  // Static or attached object, e.g. a light source.
- `zone` { at: placement, shape: shape, duration: number 0..30 (0 = instant burst), falloff?: none|linear (default none) }  // Area that affects everything inside.
- `barrier` { at: placement, shape: shape, lifetime: number 0.5..30, blocks: list of (projectiles|spells|zones|creatures), up to 4, follows_caster?: true|false (default false) }  // Solid shape that blocks things.

**effect**: an object whose `effect` is one of:
- `damage` { target: selector, amount: integer 1..100, element?: neutral|fire|ice|lightning|water|arcane|light (defaults to style.element) }
- `heal` { target: selector, amount: integer 1..100 }
- `apply_state` { target: selector, state: burning|frozen|wet|petrified|slowed|levitating|asleep, duration: number 0.5..30 }
- `remove_state` { target: selector, state: burning|frozen|wet|petrified|slowed|levitating|asleep }
- `impulse` { target: selector, direction: view|toward_caster|away_from_caster|toward_subject|outward|inward|up|down, strength: number 0..20 }
- `carry` { target: selector, to: caster|aim_point|this, speed: number 1..15, lift: number 0..3, stop_distance: number 0.5..5, wobble?: none|low|high (default none) }
- `teleport` { target: selector, to: this|aim_point|subject|caster }
- `modify_property` { target: selector, property: scale|mass|gravity|speed, factor: number 0.25..4, duration: number 1..30 }
- `destroy` { target: selector }
- `kill` { target: selector }

**event**: an object whose `event` is one of:
- `start`
- `hit`
- `stop`
- `expire`
- `after` { time: number 0.1..30 }
- `every` { interval: number 0.1..10 }
- `enter`
- `target_in_range` { range: number 1..30, target: selector }
- `recast`

**shape**: an object whose `kind` is one of:
- `sphere` { radius: number 0.5..10 }
- `cone` { angle: integer 10..120, length: number 1..15 }
- `box` { width: number 0.2..15, height: number 0.2..15, depth: number 0.2..15 }
- `ring` { inner: number 0..10, outer: number 0..10 }
- `line` { length: number 1..30, width: number 0.2..3 }
- `disc` { radius: number 0.5..10 }  // flat, e.g. a shield or a ground circle

**formation**: an object whose `kind` is one of: Laid out around the body's `at`.
- `single`
- `ring` { radius: number 0.5..10 }
- `line` { spacing: number 0.2..10 }
- `fan` { angle: integer 10..360 }
- `random` { radius: number 0.5..10 }

**motion**: an object whose `kind` is one of:
- `straight`
- `seek` { target: selector, turn_rate: low|medium|high }
- `orbit` { anchor: caster|subject|aim_point, angular_speed: number 0.5..10 }
- `follow` { anchor: caster|subject|aim_point, offset?: offset }
- `return` { after_distance: number 1..40 }
- `stationary`

**property**: an object whose `kind` is one of: Attachable extras for any body.
- `light` { color: hex color like #FF7A1A, intensity: low|medium|high, radius: number 1..30 }

**style**: { element: neutral|fire|ice|lightning|water|arcane|light, color?: hex color like #FF7A1A (presentation only), vfx?: sparks|smoke|glow|swirl|none (presentation only) }
**placement**: { anchor: caster|wand_tip|aim_point|this|subject, offset?: offset }  // Where a body appears. In a spawned spell, this and subject mean the parent body and the subject of the parent event.
**offset**: { forward?: number -10..10 (default 0; metres along the anchor's facing), up?: number -10..10 (default 0; metres upward) }  // Position relative to the anchor.
**selector**: { select: subject|occupants|caster|this|nearest, filter?: filter, range?: number 1..30 (search range for `nearest`) }
**filter**: { tags_all?: list of (Creature|Enemy|Ally|Movable|Destructible|Flammable|Conductive), up to 7, tags_any?: list of (Creature|Enemy|Ally|Movable|Destructible|Flammable|Conductive), up to 7, states_any?: list of (burning|frozen|wet|petrified|slowed|levitating|asleep), up to 7, exclude_caster?: true|false (default false) }
**modifiers**: { bounce?: integer 0..10 (default 0), pierce?: integer 0..5 (default 0), stick_on_impact?: true|false (default false), stop_on?: list of (impact|max_range), up to 2, aim_assist?: none|weak|strong (default none) }
