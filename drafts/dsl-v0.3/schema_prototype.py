"""Prototype of the Spell DSL v0.3 schema. A draft for review, not used by the game or harness.

The idea: what a v0.2 L2 rule had to check, this schema makes impossible to write, so constrained
decoding guarantees it. Context (which body, which event, which depth) is unrolled into separate
definitions, the same way v0.2 already unrolls depth.

Usage: python drafts/dsl-v0.3/schema_prototype.py [max_depth]   writes spell.schema.json next to this file
"""

import json
import sys
from pathlib import Path

ELEMENTS = ["neutral", "fire", "ice", "lightning", "water", "arcane", "light"]
VFX = ["sparks", "smoke", "glow", "swirl"]
TAGS = ["Creature", "Enemy", "Ally", "Movable", "Destructible", "Flammable", "Conductive"]
STATES = ["burning", "frozen", "wet", "petrified", "slowed", "levitating", "asleep"]
LEVELS = ["low", "medium", "high"]
IMPULSE = ["view", "toward_caster", "away_from_caster", "outward", "inward", "up", "down"]


# --- value helpers ----------------------------------------------------------------

def enum(*values):
    return {"enum": list(values)}


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def number(low, high):
    """A decimal, chosen freely by the model. llama.cpp doesn't enforce this range (CAVEATS C-01), only L1 does."""
    return {"type": "number", "minimum": low, "maximum": high}


def const(value):
    return {"const": value}


def boolean():
    return enum(True)  # a flag is either there or left out, so there's one way to say "no"


def list_of(item, max_items, unique=False):
    schema = {"type": "array", "items": item, "minItems": 1, "maxItems": max_items}
    if unique:
        schema["uniqueItems"] = True
    return schema


def obj(required, optional=None):
    """Required keys first, because llama.cpp's grammar emits them in that order."""
    return {
        "type": "object",
        "properties": {**required, **(optional or {})},
        "required": list(required),
        "additionalProperties": False,
    }


# Decided by Artem, 07.11.: no lists of allowed numbers, the model picks the number.
# DECISION: the types and ranges are v0.2's, so a ridiculous number is rejected in L1 and can be counted.
# Capping or rounding instead is for later, if the counts call for it.
RADIUS = number(0.5, 10)
SIZE = number(0.2, 15)
OFFSET_VALUE = number(-10, 10)
INTERVAL = number(0.1, 10)
GRAVITY = number(0, 2)
FACTOR = number(0.25, 4)
LIFT = number(0, 3)
STOP_DISTANCE = number(0.5, 5)
ANGULAR_SPEED = number(0.5, 10)
SPACING = number(0.2, 10)
THIN = number(0.2, 3)
RANGE = number(1, 30)
TIME = number(0.1, 30)
STATE_TIME = number(0.5, 30)
HEX = {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$", "minLength": 7, "maxLength": 7}


# Who an effect can target, per context. Only what makes sense there can be written.
TARGETS = {
    "self": ["caster"],
    "body": ["area", "nearest", "caster"],
    "body_subject": ["subject", "area", "nearest", "caster"],
    "zone": ["occupants", "nearest", "caster"],
    "zone_subject": ["subject", "occupants", "nearest", "caster"],
}


# Step 2, decided by Artem 07.11.: the additions the Elden Ring-style spells ask for
# (docs/findings/elden-ring-vocabulary-breakdown.md) and a few from what people typed.
# build_schema(extended=False) is step 1, the structure without these.
EXTRA_ELEMENTS = ["dark", "earth", "poison", "wind"]
EXTRA_TAGS = ["Attack"]
EXTRA_STATES = ["rooted", "invisible", "poisoned"]
WIDE_OFFSET_VALUE = number(-50, 50)  # for "from the sky": models wrote 20 and 50 for meteors
LOOKS = ["sphere", "ring", "spear", "shard", "rock", "bubble", "string", "blade", "portal", "beam", "column", "cloud"]


class Generator:
    def __init__(self, max_depth, extended=False):
        self.max_depth = max_depth
        self.extended = extended
        self.elements = ELEMENTS + (EXTRA_ELEMENTS if extended else [])
        self.tags = TAGS + (EXTRA_TAGS if extended else [])
        self.states = STATES + (EXTRA_STATES if extended else [])
        self.defs = {}

    def extras(self, *names):
        """Fields that only exist in the extended vocabulary."""
        if not self.extended:
            return {}
        return {name: {"look": enum(*LOOKS), "follows_anchor": boolean(), "radius": RADIUS}[name] for name in names}

    def ref(self, name, make):
        if name not in self.defs:
            self.defs[name] = {}  # placeholder, guards against re-entry
            self.defs[name] = make()
        return {"$ref": f"#/$defs/{name}"}

    # --- small parts ------------------------------------------------------------

    def filter(self):
        return self.ref("filter", lambda: obj({}, {
            "tags": list_of(enum(*self.tags), len(self.tags), unique=True),  # any of these
            "states": list_of(enum(*self.states), len(self.states), unique=True),  # any of these
            "exclude_caster": boolean(),
        }))

    def selector(self, kind):
        fields = {"caster": {}, "subject": {}, "occupants": {},
                  "area": {"radius": RADIUS}, "nearest": {"range": RANGE}}[kind]
        optional = None if kind == "caster" else {"filter": self.filter()}
        return self.ref(f"select_{kind}", lambda: obj({"select": const(kind), **fields}, optional))

    def target(self, context):
        kinds = TARGETS[context]
        if len(kinds) == 1:
            return self.selector(kinds[0])
        return self.ref(f"target_{context}", lambda: {"oneOf": [self.selector(k) for k in kinds]})

    def placement(self, level):
        anchors = ["wand_tip", "caster", "aim_point"] + (["this"] if level > 0 else [])
        reach = WIDE_OFFSET_VALUE if self.extended else OFFSET_VALUE
        offset = self.ref("offset", lambda: obj({}, {"forward": reach, "up": reach}))
        fixed = obj({"anchor": enum(*anchors)}, {"offset": offset})
        if not self.extended:
            return self.ref(f"placement_{level}", lambda: fixed)
        # Placing a body at a target found when it's created; offsets go by that target's facing.
        at_target = obj({"anchor": const("nearest"), "range": RANGE}, {"filter": self.filter(), "offset": offset})
        return self.ref(f"placement_{level}", lambda: {"oneOf": [fixed, at_target]})

    def shape(self):
        return self.ref("shape", lambda: {"oneOf": [
            obj({"kind": const("sphere"), "radius": RADIUS}),
            obj({"kind": const("cone"), "angle": integer(10, 120), "length": number(1, 15)}),
            obj({"kind": const("box"), "width": SIZE, "height": SIZE, "depth": SIZE}),
            obj({"kind": const("ring"), "inner": number(0, 10), "width": THIN}),  # can't be inside out
            obj({"kind": const("line"), "length": number(1, 30), "width": THIN}),
            obj({"kind": const("disc"), "radius": RADIUS}),
        ]})

    def formation(self):
        count = integer(2, 8)  # the count lives here: a formation always has several, and without one there's one
        return self.ref("formation", lambda: {"oneOf": [
            obj({"kind": const("ring"), "count": count, "radius": RADIUS}),
            obj({"kind": const("line"), "count": count, "spacing": SPACING}),
            obj({"kind": const("fan"), "count": count, "angle": integer(10, 360)}),
            obj({"kind": const("random"), "count": count, "radius": RADIUS}),
        ]})

    def motion(self):
        return self.ref("motion", lambda: {"oneOf": [
            obj({"kind": const("seek"), "range": RANGE, "turn_rate": enum(*LEVELS)}, {"filter": self.filter()}),
            obj({"kind": const("orbit"), "anchor": enum("caster", "aim_point"), "angular_speed": ANGULAR_SPEED}),
            obj({"kind": const("return"), "after_distance": number(1, 40)}),
        ]})

    def light(self):
        return self.ref("light", lambda: obj({"color": HEX, "intensity": enum(*LEVELS), "radius": RANGE}))

    # --- effects and actions ----------------------------------------------------

    def effect(self, name, context):
        target = self.target(context)
        params = {
            "damage": {"amount": integer(1, 100)},
            "heal": {"amount": integer(1, 100)},
            "apply_state": {"state": enum(*self.states), "duration": STATE_TIME},
            "remove_state": {"state": enum(*self.states)},
            "impulse": {"direction": enum(*IMPULSE), "strength": number(0, 20)},
            "carry": {"to": enum("caster", "aim_point", "this"), "speed": number(1, 15),
                      "lift": LIFT, "stop_distance": STOP_DISTANCE},
            "teleport": {"to": enum("aim_point", "this", "caster")},
            "modify_property": {"property": enum("scale", "mass", "gravity", "speed"),
                                "factor": FACTOR, "duration": number(1, 30)},
            "destroy": {},
            "kill": {},
        }[name]
        optional = {"wobble": enum("low", "high")} if name == "carry" else None
        return self.ref(f"effect_{name}_{context}", lambda: obj({"effect": const(name), "target": target, **params}, optional))

    EFFECTS_ON_CASTER = ("heal", "apply_state", "remove_state", "impulse", "teleport", "modify_property", "damage")
    EFFECTS = ("damage", "heal", "apply_state", "remove_state", "impulse", "carry", "teleport", "modify_property", "destroy", "kill")

    def actions(self, context, level, projectile=False):
        """The list a trigger runs. set_motion only on projectiles; spawn only above the deepest level."""
        def make():
            names = self.EFFECTS_ON_CASTER if context == "self" else self.EFFECTS
            variants = [self.effect(name, context) for name in names]
            if projectile:
                variants.append(self.ref("set_motion", lambda: obj({"set_motion": self.motion()})))
            if level < self.max_depth and context != "self":
                variants.append(self.spawn(level + 1))
            return list_of({"oneOf": variants}, 6)
        return self.ref(f"actions_{context}_{level}{'_p' if projectile else ''}", make)

    def spawn(self, level):
        def make():
            # Not `self` (nothing to spawn) and not `burst` (use the `area` target), so there's one way to explode.
            bodies = [self.body(kind, level) for kind in ("projectile", "ray", "orb", "zone", "barrier")]
            return obj({"spawn": {"oneOf": bodies}})
        return self.ref(f"spawn_{level}", make)

    # --- bodies -----------------------------------------------------------------

    def timed(self, key, value, context, level, projectile):
        return obj({key: value, "do": self.actions(context, level, projectile)})

    def body(self, kind, level):
        return self.ref(f"body_{kind}_{level}", lambda: self._body(kind, level))

    def _body(self, kind, level):
        at = self.placement(level)
        light = self.light()
        if kind == "self":
            return obj({"type": const("self"), "on_start": self.actions("self", level)})
        if kind == "ray":
            return obj(
                {"type": const("ray"), "at": at, "range": number(1, 40),
                 "on_hit": self.actions("body_subject", level)},
                {"direction": enum("up", "down"), **self.extras("look")},
            )
        if kind == "burst":
            return obj(
                {"type": const("burst"), "at": at, "shape": self.shape(), "on_start": self.actions("zone", level)},
                {"falloff": enum("linear"), **self.extras("look")},
            )
        if kind == "projectile":
            plain = self.actions("body", level, projectile=True)
            subject = self.actions("body_subject", level, projectile=True)
            return obj(
                {"type": const("projectile"), "at": at, "speed": number(1, 80)},
                {
                    "direction": enum("up", "down"),
                    "gravity": GRAVITY,
                    "max_range": number(1, 100),
                    "lifetime": number(0.1, 180),
                    "formation": self.formation(),
                    "motion": self.motion(),
                    **self.extras("radius"),  # how wide it hits
                    "bounce": integer(1, 10),
                    "pierce": integer(1, 20 if self.extended else 5),
                    "stick_on_impact": boolean(),
                    "aim_assist": enum("weak", "strong"),
                    **self.extras("look"),
                    "light": light,
                    "on_start": plain,
                    "on_hit": subject,
                    "on_stop": obj({"when": list_of(enum("impact", "max_range"), 2, unique=True)}, {"do": plain}),
                    "on_expire": plain,
                    "on_after": self.timed("time", TIME, "body", level, True),
                    "on_every": self.timed("interval", INTERVAL, "body", level, True),
                    "on_near": obj({"range": RANGE, "do": subject}, {"filter": self.filter()}),
                    "on_recast": plain,
                },
            )
        if kind == "orb":
            plain = self.actions("body", level)
            return obj(
                {"type": const("orb"), "at": at, "lifetime": number(0.1, 300)},
                {
                    "follows_anchor": boolean(),
                    **self.extras("look"),
                    "light": light,
                    "on_start": plain,
                    "on_expire": plain,
                    "on_after": self.timed("time", TIME, "body", level, False),
                    "on_every": self.timed("interval", INTERVAL, "body", level, False),
                    "on_near": obj({"range": RANGE, "do": self.actions("body_subject", level)},
                                   {"filter": self.filter()}),
                    "on_recast": plain,
                },
            )
        if kind == "zone":
            plain = self.actions("zone", level)
            enter = self.actions("zone_subject", level)
            if self.extended:  # as on_near: it can react only to some things
                enter = obj({"do": enter}, {"filter": self.filter()})
            return obj(
                {"type": const("zone"), "at": at, "shape": self.shape(), "duration": TIME},  # 0 would be a burst
                {
                    "falloff": enum("linear"),
                    **self.extras("follows_anchor", "look"),
                    "light": light,
                    "on_start": plain,
                    "on_enter": enter,
                    "on_every": self.timed("interval", INTERVAL, "zone", level, False),
                    "on_after": self.timed("time", TIME, "zone", level, False),
                    "on_expire": plain,
                    "on_recast": plain,
                },
            )
        if kind == "barrier":
            plain = self.actions("body", level)
            return obj(
                {"type": const("barrier"), "at": at, "shape": self.shape(), "lifetime": number(0.5, 30),
                 "blocks": list_of(enum("projectiles", "spells", "zones", "creatures"), 4, unique=True)},
                {"follows_anchor": boolean(), **self.extras("look"), "light": light,
                 "on_start": plain, "on_expire": plain, "on_recast": plain},
            )
        raise ValueError(kind)

    def build(self):
        style = self.ref("style", lambda: obj({"element": enum(*self.elements)}, {"color": HEX, "vfx": enum(*VFX)}))
        bodies = [self.body(kind, 0) for kind in ("self", "projectile", "ray", "burst", "orb", "zone", "barrier")]
        root = obj({"name": {"type": "string", "minLength": 1, "maxLength": 40}, "style": style, "body": {"oneOf": bodies}})
        return {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "title": "Spell",
            "description": f"Spell DSL v0.3 DRAFT. Max nesting depth {self.max_depth}.",
            **root,
            "$defs": dict(sorted(self.defs.items())),
        }


MAX_DEPTH = 2  # trigger-to-spawn hops, as in v0.2 (AD-01)


def build_schema(max_depth=MAX_DEPTH, extended=True):
    return Generator(max_depth, extended).build()


if __name__ == "__main__":
    depth = int(sys.argv[1]) if len(sys.argv) > 1 else MAX_DEPTH
    schema = build_schema(depth)
    text = json.dumps(schema, indent=2) + "\n"
    if depth == MAX_DEPTH:
        (Path(__file__).parent / "spell.schema.json").write_text(text, encoding="utf-8", newline="\n")
    print(f"depth {depth}: {len(schema['$defs'])} definitions, {len(text)} bytes pretty, {len(json.dumps(schema))} compact")
