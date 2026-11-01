"""Spell DSL vocabulary (spec: spell-dsl-v0-handover.md, v0.1).

The single source of the language. The JSON Schema (schema_gen.py), and
later the prompt docs and the semantic validator, are derived from these
definitions, so nothing is maintained twice.

Conventions:
- Every object is a Struct: a list of fields, required ones first. llama.cpp's
  grammar emits required keys first and optional keys after them, in declared
  order, so this order is also the key order under constrained decoding.
- A Union is "one of several Structs", told apart by a constant tag field,
  e.g. {"type": "zone", ...}. The generator adds the tag as the first key.
- Lists always have at least one item. An empty list is written by leaving
  the field out, so there is only one way to say "none".
- Units: metres, seconds, m/s, degrees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Union as TypingUnion


# --- Value types ----------------------------------------------------------------

@dataclass(frozen=True)
class Num:
    """Decimal number. llama.cpp's grammar does not enforce these ranges (CAVEATS C-01)."""
    min: float
    max: float


@dataclass(frozen=True)
class Int:
    """Integer number. The grammar does enforce these ranges."""
    min: int
    max: int


@dataclass(frozen=True)
class Enum:
    values: tuple[str, ...]


@dataclass(frozen=True)
class Bool:
    pass


@dataclass(frozen=True)
class Text:
    min_len: int = 1
    max_len: int = 40
    pattern: str | None = None


@dataclass(frozen=True)
class Ref:
    """Reference to another Struct or Union by name.

    deeper=True marks the one place where nesting depth grows: spawn → spell.
    """
    name: str
    deeper: bool = False


@dataclass(frozen=True)
class ListOf:
    item: "ValueType"
    max_items: int
    unique: bool = False


ValueType = TypingUnion[Num, Int, Enum, Bool, Text, Ref, ListOf]


@dataclass(frozen=True)
class Field:
    name: str
    type: ValueType
    required: bool
    default: Any = None
    doc: str = ""


def req(name: str, type: ValueType, doc: str = "") -> Field:
    return Field(name, type, required=True, doc=doc)


def opt(name: str, type: ValueType, default: Any = None, doc: str = "") -> Field:
    return Field(name, type, required=False, default=default, doc=doc)


@dataclass(frozen=True)
class Struct:
    name: str
    fields: tuple[Field, ...] = ()
    doc: str = ""


@dataclass(frozen=True)
class Union:
    name: str
    tag: str
    variants: tuple[Struct, ...]  # each variant's name is its tag value
    doc: str = ""


# --- Word lists -------------------------------------------------------------------

MAX_DEPTH = 2  # trigger→spawn hops: base → sub → sub-sub (spec §2, AD-01)

ELEMENTS = ("neutral", "fire", "ice", "lightning", "water", "arcane", "light")
VFX = ("sparks", "smoke", "glow", "swirl", "none")
TAGS = ("Creature", "Enemy", "Ally", "Movable", "Destructible", "Flammable", "Conductive")
STATES = ("burning", "frozen", "wet", "petrified", "slowed", "levitating", "asleep")
ANCHORS = ("caster", "wand_tip", "aim_point", "this", "subject")
MOTION_ANCHORS = ("caster", "subject", "aim_point")
DIRECTIONS = ("view", "toward_caster", "away_from_caster", "toward_subject",
              "outward", "inward", "up", "down")
SELECTS = ("subject", "occupants", "caster", "this", "nearest")
LEVELS = ("low", "medium", "high")
BLOCKABLE = ("projectiles", "spells", "zones", "creatures")
HEX_COLOR = Text(min_len=7, max_len=7, pattern=r"^#[0-9A-Fa-f]{6}$")


# --- Building blocks --------------------------------------------------------------

STYLE = Struct("style", (
    # Spec v0.1: element affects gameplay (default damage element, interaction rules).
    req("element", Enum(ELEMENTS)),
    opt("color", HEX_COLOR, doc="presentation only"),
    opt("vfx", Enum(VFX), doc="presentation only"),
))

OFFSET = Struct("offset", (
    opt("forward", Num(-10, 10), default=0, doc="metres along the anchor's facing"),
    opt("up", Num(-10, 10), default=0, doc="metres upward"),
), doc="Position relative to the anchor.")

PLACEMENT = Struct("placement", (
    req("anchor", Enum(ANCHORS)),
    opt("offset", Ref("offset")),
), doc="Where a body appears. Anchors resolve where the spell is created (spec §4.3).")

FILTER = Struct("filter", (
    opt("tags_all", ListOf(Enum(TAGS), len(TAGS), unique=True)),
    opt("tags_any", ListOf(Enum(TAGS), len(TAGS), unique=True)),
    opt("states_any", ListOf(Enum(STATES), len(STATES), unique=True)),
    opt("exclude_caster", Bool(), default=False),
))

SELECTOR = Struct("selector", (
    req("select", Enum(SELECTS)),
    opt("filter", Ref("filter")),
    # DECISION: `nearest` needs a search range; the spec names it ("within range")
    # but gives no field. Optional here; inside `target_in_range` the event's range applies.
    opt("range", Num(1, 30), doc="search range for `nearest`"),
))

SHAPE = Union("shape", "kind", (
    Struct("sphere", (req("radius", Num(0.5, 10)),)),
    Struct("cone", (req("angle", Int(10, 120)), req("length", Num(1, 15)))),
    Struct("box", (req("width", Num(0.2, 15)), req("height", Num(0.2, 15)), req("depth", Num(0.2, 15)))),
    Struct("ring", (req("inner", Num(0, 10)), req("outer", Num(0, 10)))),
    Struct("line", (req("length", Num(1, 30)), req("width", Num(0.2, 3)))),
    Struct("disc", (req("radius", Num(0.5, 10)),), doc="flat, e.g. a shield or a ground circle"),
))

# DECISION: one parameter per formation instead of a shared "spacing/radius",
# so each kind has exactly the field it needs. `fan` gets an angle (degrees),
# which the spec's spacing/radius could not express.
FORMATION = Union("formation", "kind", (
    Struct("single"),
    Struct("ring", (req("radius", Num(0.5, 10)),)),
    Struct("line", (req("spacing", Num(0.2, 10)),)),
    Struct("fan", (req("angle", Int(10, 360)),)),
    Struct("random", (req("radius", Num(0.5, 10)),)),
), doc="Laid out around the body's `at`.")

MOTION = Union("motion", "kind", (
    Struct("straight"),
    Struct("seek", (req("target", Ref("selector")), req("turn_rate", Enum(LEVELS)))),
    # Spec v0.1: no radius; the body orbits at the distance it starts at.
    Struct("orbit", (req("anchor", Enum(MOTION_ANCHORS)), req("angular_speed", Num(0.5, 10)))),
    Struct("follow", (req("anchor", Enum(MOTION_ANCHORS)), opt("offset", Ref("offset")))),
    Struct("return", (req("after_distance", Num(1, 40)),)),
    Struct("stationary"),
))

MODIFIERS = Struct("modifiers", (
    opt("bounce", Int(0, 10), default=0),
    opt("pierce", Int(0, 5), default=0),
    opt("stick_on_impact", Bool(), default=False),
    opt("stop_on", ListOf(Enum(("impact", "max_range")), 2, unique=True)),
    opt("aim_assist", Enum(("none", "weak", "strong")), default="none"),
))

LIGHT = Struct("light", (
    req("color", HEX_COLOR),
    req("intensity", Enum(LEVELS)),
    req("radius", Num(1, 30)),
))

PROPERTY = Union("property", "kind", (LIGHT,), doc="Attachable extras for any body.")


# --- Bodies -----------------------------------------------------------------------

# DECISION: parameters with an obvious neutral value (direction = view, gravity = 0,
# count = 1, ...) are optional with a documented default. The canonical form will
# fill in defaults, so "left out" and "written out" compare as equal.
BODY = Union("body", "type", (
    Struct("self", doc="No physical body; acts on/at the caster immediately."),
    Struct("ray", (
        req("at", Ref("placement")),
        req("range", Num(1, 40)),
        opt("direction", Enum(DIRECTIONS), default="view"),
    ), doc="Instant line trace, hits the first object."),
    Struct("projectile", (
        req("at", Ref("placement")),
        req("speed", Num(1, 80)),
        opt("direction", Enum(DIRECTIONS), default="view"),
        opt("gravity", Num(0, 2), default=0),
        # DECISION: default = the maximum, so a projectile that hits nothing always
        # ends. Several spec examples (Glacius, Avada Kedavra, ...) set neither
        # max_range nor lifetime.
        opt("max_range", Num(1, 100), default=100),
        opt("lifetime", Num(0.1, 180)),
        opt("count", Int(1, 8), default=1),
        opt("formation", Ref("formation")),
        opt("motion", Ref("motion")),
        opt("modifiers", Ref("modifiers")),
    ), doc="Moving object."),
    Struct("orb", (
        req("at", Ref("placement")),
        req("lifetime", Num(0.1, 300)),
        # DECISION: the orb's motion is a plain word, not a Motion object: it either
        # stays put or follows its `at` anchor (e.g. Lumos at the wand tip).
        opt("motion", Enum(("stationary", "follow")), default="stationary"),
    ), doc="Static or attached object, e.g. a light source."),
    Struct("zone", (
        req("at", Ref("placement")),
        req("shape", Ref("shape")),
        req("duration", Num(0, 30), doc="0 = instant burst"),
        opt("falloff", Enum(("none", "linear")), default="none"),
    ), doc="Area that affects everything inside."),
    Struct("barrier", (
        req("at", Ref("placement")),
        req("shape", Ref("shape")),
        req("lifetime", Num(0.5, 30)),
        req("blocks", ListOf(Enum(BLOCKABLE), len(BLOCKABLE), unique=True)),
        opt("follows_caster", Bool(), default=False),
    ), doc="Solid shape that blocks things."),
))


# --- Triggers and actions ---------------------------------------------------------

EVENT = Union("event", "event", (
    Struct("start"),
    Struct("hit"),
    Struct("stop"),
    Struct("expire"),
    Struct("after", (req("time", Num(0.1, 30)),)),
    Struct("every", (req("interval", Num(0.1, 10)),)),
    Struct("enter"),
    Struct("target_in_range", (req("range", Num(1, 30)), req("target", Ref("selector")))),
    Struct("recast"),
))

TARGET = req("target", Ref("selector"))  # Spec v0.1: required on every effect

EFFECT = Union("effect", "effect", (
    Struct("damage", (TARGET, req("amount", Int(1, 100)),
                      opt("element", Enum(ELEMENTS), doc="defaults to style.element"))),
    Struct("heal", (TARGET, req("amount", Int(1, 100)))),
    Struct("apply_state", (TARGET, req("state", Enum(STATES)), req("duration", Num(0.5, 30)))),
    Struct("remove_state", (TARGET, req("state", Enum(STATES)))),
    Struct("impulse", (TARGET, req("direction", Enum(DIRECTIONS)), req("strength", Num(0, 20)))),
    Struct("carry", (
        TARGET,
        req("to", Enum(("caster", "aim_point", "this"))),
        req("speed", Num(1, 15)),
        req("lift", Num(0, 3)),
        req("stop_distance", Num(0.5, 5)),
        opt("wobble", Enum(("none", "low", "high")), default="none"),
    )),
    # DECISION: the spec's `who` (caster | subject) is just a target, so teleport
    # uses the normal `target` selector. A filter on it covers "only creatures".
    Struct("teleport", (TARGET, req("to", Enum(("this", "aim_point", "subject", "caster"))))),
    Struct("modify_property", (
        TARGET,
        req("property", Enum(("scale", "mass", "gravity", "speed"))),
        req("factor", Num(0.25, 4)),
        req("duration", Num(1, 30)),
    )),
    Struct("destroy", (TARGET,)),
    Struct("kill", (TARGET,), doc="Spec §8 Q2 still open; included provisionally."),
))

# Actions that are not effects are wrapped in a single key, as in the spec examples.
SET_MOTION_ACTION = Struct("set_motion_action", (req("set_motion", Ref("motion")),),
                           doc="Spec §8 Q1 still open; included because Orbiting Blades uses it.")
SPAWN = Struct("spawn", (req("spell", Ref("spell", deeper=True)),))
SPAWN_ACTION = Struct("spawn_action", (req("spawn", Ref("spawn")),))

TRIGGER = Struct("trigger", (
    req("on", Ref("event")),
    req("actions", ListOf(Ref("action"), 6), doc="run in listed order"),
))

SPELL = Struct("spell", (
    req("name", Text(1, 40), doc="creative name, usually 1-4 words"),
    req("style", Ref("style")),
    req("body", Ref("body")),
    opt("properties", ListOf(Ref("property"), 3)),
    opt("triggers", ListOf(Ref("trigger"), 6)),
))

# "action" is built by the generator: every EFFECT variant, SET_MOTION_ACTION, and
# SPAWN_ACTION except at the deepest level.
DEFINITIONS: dict[str, Struct | Union] = {d.name: d for d in (
    STYLE, OFFSET, PLACEMENT, FILTER, SELECTOR, SHAPE, FORMATION, MOTION, MODIFIERS,
    PROPERTY, BODY, EVENT, EFFECT, SET_MOTION_ACTION, SPAWN, SPAWN_ACTION, TRIGGER, SPELL,
)}

# Definitions that contain a spawn path and therefore exist once per depth level.
DEPTH_SCOPED = ("spell", "trigger", "action", "spawn", "spawn_action")


# --- Engine limits (spec §5.4) ----------------------------------------------------

ENTITY_BUDGET = 32  # max. spell bodies one cast may create in total


# --- Helpers ----------------------------------------------------------------------

def variant(union: Union, name: str) -> Struct:
    return next(v for v in union.variants if v.name == name)


def with_defaults(struct: Struct, obj: dict) -> dict:
    """obj with every left-out optional field set to its documented default."""
    defaults = {f.name: f.default for f in struct.fields if f.default is not None}
    return {**defaults, **obj}
