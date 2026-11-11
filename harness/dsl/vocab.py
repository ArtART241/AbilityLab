"""Spell DSL v0.3 vocabulary: the words and numbers of the language.

The single source for every word list, number range and limit. The structure (which body has
which events, which targets exist where) lives in schema_gen.py, which builds the schema from
these. The prompt's language section (prompts/vocab_doc.template.md) takes its word lists and
ranges from here too, through docs_gen.py, so the prompt can't drift from the schema.

Design and decisions: docs/dsl-v0.3-draft.md. Units: metres, seconds, m/s, degrees.

Numbers (decision 6, Artem 07.11.2026): the model picks them freely. A decimal range (`Num`)
is not enforced by llama.cpp's grammar (CAVEATS C-01); a number outside it is capped to the
nearest limit before validation (cap.py). Whole numbers (`Int`) are enforced by the grammar.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Num:
    """A decimal. Out of range gets capped, not rejected."""
    min: float
    max: float


@dataclass(frozen=True)
class Int:
    """A whole number. The grammar enforces the range."""
    min: int
    max: int


# --- Words ------------------------------------------------------------------------

ELEMENTS = ("neutral", "fire", "ice", "lightning", "water", "arcane", "light", "dark", "earth", "poison", "wind")
VFX = ("sparks", "smoke", "glow", "swirl")
TAGS = ("Creature", "Enemy", "Ally", "Movable", "Destructible", "Flammable", "Conductive", "Attack")
STATES = ("burning", "frozen", "wet", "petrified", "slowed", "levitating", "asleep", "rooted", "invisible", "poisoned")
LOOKS = ("sphere", "ring", "spear", "shard", "rock", "bubble", "string", "blade", "portal", "beam", "column", "cloud")
LEVELS = ("low", "medium", "high")
IMPULSE_DIRECTIONS = ("view", "toward_caster", "away_from_caster", "outward", "inward", "up", "down")
# v0.3.1: `forward` means the same as leaving the field out (the canonical form drops it). Without
# it, a model that started writing "direction" could only finish with up or down.
BODY_DIRECTIONS = ("forward", "up", "down")
BLOCKABLE = ("projectiles", "spells", "zones", "creatures")
STOP_WHEN = ("impact", "max_range")
ANCHORS = ("wand_tip", "caster", "aim_point")  # a spawned body may also use `this`
MOTION_ANCHORS = ("caster", "aim_point")
CARRY_TO = ("caster", "aim_point", "this")
TELEPORT_TO = ("aim_point", "this", "caster")
PROPERTIES = ("scale", "mass", "gravity", "speed")
AIM_ASSIST = ("weak", "strong")
WOBBLE = ("low", "high")
HEX_PATTERN = "^#[0-9A-Fa-f]{6}$"


# --- Numbers ----------------------------------------------------------------------

# Named so that the schema and the prompt doc use the same range. The prompt template
# refers to them as {name}.
NUMBERS: dict[str, Num | Int] = {
    # bodies
    "speed": Num(1, 80),
    "gravity": Num(0, 2),
    "max_range": Num(1, 100),
    "projectile_lifetime": Num(0.1, 180),
    "projectile_radius": Num(0.5, 10),
    "bounce": Int(1, 10),
    "pierce": Int(1, 20),
    "ray_range": Num(1, 40),
    "zone_duration": Num(0.1, 30),  # 0 would be a burst
    "orb_lifetime": Num(0.1, 300),
    "barrier_lifetime": Num(0.5, 30),
    # events
    "time": Num(0.1, 30),
    "interval": Num(0.1, 10),
    "near_range": Num(1, 30),
    # targets and placement
    "area_radius": Num(0.5, 10),
    "nearest_range": Num(1, 30),
    "offset": Num(-50, 50),  # wide enough for "from the sky"
    # effects
    "amount": Int(1, 100),
    "state_duration": Num(0.5, 30),
    "strength": Num(0, 20),
    "carry_speed": Num(1, 15),
    "lift": Num(0, 3),
    "stop_distance": Num(0.5, 5),
    "factor": Num(0.25, 4),
    "modify_duration": Num(1, 30),
    # parts
    "shape_radius": Num(0.5, 10),
    "cone_angle": Int(10, 120),
    "cone_length": Num(1, 15),
    "box_size": Num(0.2, 15),
    "ring_inner": Num(0, 10),
    "thin": Num(0.2, 3),
    "line_length": Num(1, 30),
    "count": Int(2, 8),
    "formation_radius": Num(0.5, 10),
    "spacing": Num(0.2, 10),
    "fan_angle": Int(10, 360),
    "seek_range": Num(1, 30),
    "angular_speed": Num(0.5, 10),
    "after_distance": Num(1, 40),
    "light_radius": Num(1, 30),
}

NAME_LENGTH = (1, 40)


# --- Effects ----------------------------------------------------------------------

EFFECTS = ("damage", "heal", "apply_state", "remove_state", "impulse", "carry", "teleport",
           "modify_property", "destroy", "kill")
EFFECTS_ON_CASTER = ("heal", "apply_state", "remove_state", "impulse", "teleport", "modify_property", "damage")  # in a `self` body

# Decision 8 (Artem, 07.11.2026), an engine rule: `area` and `occupants` include the caster
# only for these effects. The rest leave the caster out.
INCLUDES_CASTER = ("damage", "heal", "remove_state")


# --- Limits -----------------------------------------------------------------------

MAX_DEPTH = 2  # trigger-to-spawn hops (AD-01); decided to stay at 2 (Artem, 07.11.2026)
MAX_ACTIONS = 6  # per event
ENTITY_BUDGET = 32  # max. live spell bodies per caster, an engine limit since v0.3.1 (no longer an L2 rule)
