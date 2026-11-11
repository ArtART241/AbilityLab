"""Generate the Spell DSL v0.3 JSON Schema from vocab.py.

The idea (docs/dsl-v0.3-draft.md): what constrained decoding should guarantee goes into the
schema. So the schema is unrolled by context: every body, event and nesting level gets its own
definitions, and each place in a program offers only what works there. `on_hit` exists only on
bodies that can hit, `subject` only in events that have one, `occupants` only on zones and
bursts. The depth limit works the same way: the deepest level's actions have no spawn, so the
schema has no recursive $ref.

Keys are listed required first, then optional, as llama.cpp's grammar used to emit them. Since
v0.3.1 the grammar is our own (grammar_gen.py), which writes keys in the schema's order, so a few
objects list an optional key earlier: a trigger's `filter` before its `do`, and a ray's or burst's
optional fields before its event. A model then says what reacts, and what a body is, before what
it does. Fixtures and few-shot examples follow the schema's order (test_spell_schema.py).

Usage:
    python -m harness.dsl.schema_gen           write schema/spell.schema.json
    python -m harness.dsl.schema_gen --check   exit 1 if the file is out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from harness.dsl import vocab
from harness.dsl.vocab import Int, Num

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "spell.schema.json"

# Who an effect can target, per context. Only what makes sense there can be written.
TARGETS = {
    "self": ("caster",),
    "body": ("area", "nearest", "caster"),
    "body_subject": ("subject", "area", "nearest", "caster"),
    "zone": ("occupants", "nearest", "caster"),
    "zone_subject": ("subject", "occupants", "nearest", "caster"),
}

CAST_BODIES = ("self", "projectile", "ray", "burst", "orb", "zone", "barrier")
SPAWNED_BODIES = ("projectile", "ray", "orb", "zone", "barrier")  # not `self` (nothing to spawn), not `burst` (use `area`)


# --- value helpers ----------------------------------------------------------------

def number(name: str) -> dict:
    t = vocab.NUMBERS[name]
    kind = "integer" if isinstance(t, Int) else "number"
    assert isinstance(t, (Int, Num))
    return {"type": kind, "minimum": t.min, "maximum": t.max}


def enum(values) -> dict:
    return {"enum": list(values)}


def const(value) -> dict:
    return {"const": value}


def flag() -> dict:
    return {"enum": [True]}  # a flag is there or left out, so there's one way to say "no"


def list_of(item: dict, max_items: int, unique: bool = False) -> dict:
    schema = {"type": "array", "items": item, "minItems": 1, "maxItems": max_items}
    if unique:
        schema["uniqueItems"] = True
    return schema


def obj(required: dict, optional: dict | None = None, order: list[str] | None = None) -> dict:
    """Required keys first, then optional, unless `order` lists all keys in another order.
    The grammar writes keys in this order (grammar_gen.py)."""
    properties = {**required, **(optional or {})}
    if order is not None:
        assert sorted(order) == sorted(properties), order
        properties = {key: properties[key] for key in order}
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


HEX = {"type": "string", "pattern": vocab.HEX_PATTERN, "minLength": 7, "maxLength": 7}


class _Generator:
    def __init__(self, max_depth: int):
        self.max_depth = max_depth
        self.defs: dict[str, Any] = {}

    def ref(self, name: str, make) -> dict:
        if name not in self.defs:
            self.defs[name] = {}  # placeholder, guards against re-entry
            self.defs[name] = make()
        return {"$ref": f"#/$defs/{name}"}

    # --- small parts ------------------------------------------------------------

    def filter(self) -> dict:
        return self.ref("filter", lambda: obj({}, {
            "tags": list_of(enum(vocab.TAGS), len(vocab.TAGS), unique=True),  # any of these
            "states": list_of(enum(vocab.STATES), len(vocab.STATES), unique=True),  # any of these
            "exclude_caster": flag(),
        }))

    def selector(self, kind: str) -> dict:
        fields = {"caster": {}, "subject": {}, "occupants": {},
                  "area": {"radius": number("area_radius")}, "nearest": {"range": number("nearest_range")}}[kind]
        optional = None if kind == "caster" else {"filter": self.filter()}
        return self.ref(f"select_{kind}", lambda: obj({"select": const(kind), **fields}, optional))

    def target(self, context: str) -> dict:
        kinds = TARGETS[context]
        if len(kinds) == 1:
            return self.selector(kinds[0])
        return self.ref(f"target_{context}", lambda: {"oneOf": [self.selector(k) for k in kinds]})

    def placement(self, level: int) -> dict:
        anchors = list(vocab.ANCHORS) + (["this"] if level > 0 else [])
        offset = self.ref("offset", lambda: obj({}, {"forward": number("offset"), "up": number("offset")}))
        fixed = obj({"anchor": enum(anchors)}, {"offset": offset})
        # at a target found when the body appears; offsets go by that target's facing
        at_target = obj({"anchor": const("nearest"), "range": number("nearest_range")},
                        {"filter": self.filter(), "offset": offset})
        return self.ref(f"placement_{level}", lambda: {"oneOf": [fixed, at_target]})

    def shape(self) -> dict:
        return self.ref("shape", lambda: {"oneOf": [
            obj({"kind": const("sphere"), "radius": number("shape_radius")}),
            obj({"kind": const("cone"), "angle": number("cone_angle"), "length": number("cone_length")}),
            obj({"kind": const("box"), "width": number("box_size"), "height": number("box_size"), "depth": number("box_size")}),
            obj({"kind": const("ring"), "inner": number("ring_inner"), "width": number("thin")}),  # can't be inside out
            obj({"kind": const("line"), "length": number("line_length"), "width": number("thin")}),
            obj({"kind": const("disc"), "radius": number("shape_radius")}),
        ]})

    def formation(self) -> dict:
        count = number("count")  # a formation always has several; without one there's one
        return self.ref("formation", lambda: {"oneOf": [
            obj({"kind": const("ring"), "count": count, "radius": number("formation_radius")}),
            obj({"kind": const("line"), "count": count, "spacing": number("spacing")}),
            obj({"kind": const("fan"), "count": count, "angle": number("fan_angle")}),
            obj({"kind": const("random"), "count": count, "radius": number("formation_radius")}),
        ]})

    def motion(self) -> dict:
        return self.ref("motion", lambda: {"oneOf": [
            obj({"kind": const("seek"), "range": number("seek_range"), "turn_rate": enum(vocab.LEVELS)},
                {"filter": self.filter()}),
            obj({"kind": const("orbit"), "anchor": enum(vocab.MOTION_ANCHORS), "angular_speed": number("angular_speed")}),
            obj({"kind": const("return"), "after_distance": number("after_distance")}),
        ]})

    def light(self) -> dict:
        return self.ref("light", lambda: obj({"color": HEX, "intensity": enum(vocab.LEVELS),
                                               "radius": number("light_radius")}))

    # --- effects and actions ----------------------------------------------------

    def effect(self, name: str, context: str) -> dict:
        target = self.target(context)
        params = {
            "damage": {"amount": number("amount")},
            "heal": {"amount": number("amount")},
            "apply_state": {"state": enum(vocab.STATES), "duration": number("state_duration")},
            "remove_state": {"state": enum(vocab.STATES)},
            "impulse": {"direction": enum(vocab.IMPULSE_DIRECTIONS), "strength": number("strength")},
            "carry": {"to": enum(vocab.CARRY_TO), "speed": number("carry_speed"),
                      "lift": number("lift"), "stop_distance": number("stop_distance")},
            "teleport": {"to": enum(vocab.TELEPORT_TO)},
            "modify_property": {"property": enum(vocab.PROPERTIES),
                                "factor": number("factor"), "duration": number("modify_duration")},
            "destroy": {},
            "kill": {},
        }[name]
        optional = {"wobble": enum(vocab.WOBBLE)} if name == "carry" else None
        return self.ref(f"effect_{name}_{context}",
                        lambda: obj({"effect": const(name), "target": target, **params}, optional))

    def actions(self, context: str, level: int, projectile: bool = False) -> dict:
        """The list an event runs. set_motion only on projectiles; spawn only above the deepest level."""
        def make():
            names = vocab.EFFECTS_ON_CASTER if context == "self" else vocab.EFFECTS
            variants = [self.effect(name, context) for name in names]
            if projectile:
                variants.append(self.ref("set_motion", lambda: obj({"set_motion": self.motion()})))
            if level < self.max_depth and context != "self":
                variants.append(self.spawn(level + 1))
            return list_of({"oneOf": variants}, vocab.MAX_ACTIONS)
        return self.ref(f"actions_{context}_{level}{'_p' if projectile else ''}", make)

    def spawn(self, level: int) -> dict:
        def make():
            return obj({"spawn": {"oneOf": [self.body(kind, level) for kind in SPAWNED_BODIES]}})
        return self.ref(f"spawn_{level}", make)

    # --- bodies -----------------------------------------------------------------

    def timed(self, key: str, value: dict, context: str, level: int, projectile: bool) -> dict:
        return obj({key: value, "do": self.actions(context, level, projectile)})

    def body(self, kind: str, level: int) -> dict:
        return self.ref(f"body_{kind}_{level}", lambda: self._body(kind, level))

    def _body(self, kind: str, level: int) -> dict:
        at = self.placement(level)
        light = self.light()
        look = enum(vocab.LOOKS)
        if kind == "self":
            return obj({"type": const("self"), "on_start": self.actions("self", level)})
        if kind == "ray":
            return obj(
                {"type": const("ray"), "at": at, "range": number("ray_range"),
                 "on_hit": self.actions("body_subject", level)},
                {"direction": enum(vocab.BODY_DIRECTIONS), "look": look},
                order=["type", "at", "range", "direction", "look", "on_hit"],  # v0.3.1: what it is before what it does
            )
        if kind == "burst":
            return obj(
                {"type": const("burst"), "at": at, "shape": self.shape(), "on_start": self.actions("zone", level)},
                {"falloff": enum(["linear"]), "look": look},
                order=["type", "at", "shape", "falloff", "look", "on_start"],
            )
        if kind == "projectile":
            plain = self.actions("body", level, projectile=True)
            subject = self.actions("body_subject", level, projectile=True)
            return obj(
                {"type": const("projectile"), "at": at, "speed": number("speed")},
                {
                    "direction": enum(vocab.BODY_DIRECTIONS),
                    "gravity": number("gravity"),
                    "max_range": number("max_range"),
                    "lifetime": number("projectile_lifetime"),
                    "formation": self.formation(),
                    "motion": self.motion(),
                    "radius": number("projectile_radius"),  # how wide it hits
                    "bounce": number("bounce"),
                    "pierce": number("pierce"),
                    "stick_on_impact": flag(),
                    "aim_assist": enum(vocab.AIM_ASSIST),
                    "look": look,
                    "light": light,
                    "on_start": plain,
                    "on_hit": subject,
                    "on_stop": obj({"when": list_of(enum(vocab.STOP_WHEN), 2, unique=True)}, {"do": plain}),
                    "on_expire": plain,
                    "on_after": self.timed("time", number("time"), "body", level, True),
                    "on_every": self.timed("interval", number("interval"), "body", level, True),
                    "on_near": obj({"range": number("near_range"), "do": subject}, {"filter": self.filter()},
                                   order=["range", "filter", "do"]),  # v0.3.1: what it reacts to before what it does
                    "on_recast": plain,
                },
            )
        if kind == "orb":
            plain = self.actions("body", level)
            return obj(
                {"type": const("orb"), "at": at, "lifetime": number("orb_lifetime")},
                {
                    "follows_anchor": flag(),
                    "look": look,
                    "light": light,
                    "on_start": plain,
                    "on_expire": plain,
                    "on_after": self.timed("time", number("time"), "body", level, False),
                    "on_every": self.timed("interval", number("interval"), "body", level, False),
                    "on_near": obj({"range": number("near_range"), "do": self.actions("body_subject", level)},
                                   {"filter": self.filter()}, order=["range", "filter", "do"]),
                    "on_recast": plain,
                },
            )
        if kind == "zone":
            plain = self.actions("zone", level)
            return obj(
                {"type": const("zone"), "at": at, "shape": self.shape(), "duration": number("zone_duration")},
                {
                    "falloff": enum(["linear"]),
                    "follows_anchor": flag(),
                    "look": look,
                    "light": light,
                    "on_start": plain,
                    "on_enter": obj({"do": self.actions("zone_subject", level)}, {"filter": self.filter()},
                                    order=["filter", "do"]),
                    "on_every": self.timed("interval", number("interval"), "zone", level, False),
                    "on_after": self.timed("time", number("time"), "zone", level, False),
                    "on_expire": plain,
                    "on_recast": plain,
                },
            )
        if kind == "barrier":
            plain = self.actions("body", level)
            return obj(
                {"type": const("barrier"), "at": at, "shape": self.shape(), "lifetime": number("barrier_lifetime"),
                 "blocks": list_of(enum(vocab.BLOCKABLE), len(vocab.BLOCKABLE), unique=True)},
                {"follows_anchor": flag(), "look": look, "light": light,
                 "on_start": plain, "on_expire": plain, "on_recast": plain},
            )
        raise ValueError(kind)


def build_schema(max_depth: int = vocab.MAX_DEPTH) -> dict:
    gen = _Generator(max_depth)
    style = gen.ref("style", lambda: obj({"element": enum(vocab.ELEMENTS)}, {"color": HEX, "vfx": enum(vocab.VFX)}))
    bodies = [gen.body(kind, 0) for kind in CAST_BODIES]
    low, high = vocab.NAME_LENGTH
    root = obj({"name": {"type": "string", "minLength": low, "maxLength": high}, "style": style, "body": {"oneOf": bodies}})
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Spell",
        "description": (
            "Spell DSL v0.3, generated from harness/dsl/vocab.py - do not edit by hand. "
            f"Max nesting depth {max_depth}. Units: metres, seconds, m/s, degrees."
        ),
        **root,
        "$defs": dict(sorted(gen.defs.items())),
    }


def render(schema: dict) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render(build_schema())
    if argv == ["--check"]:
        if not SCHEMA_PATH.exists() or SCHEMA_PATH.read_text(encoding="utf-8") != text:
            print(f"{SCHEMA_PATH} is out of date; run python -m harness.dsl.schema_gen", file=sys.stderr)
            return 1
        return 0
    if argv:
        print("usage: python -m harness.dsl.schema_gen [--check]", file=sys.stderr)
        return 2
    SCHEMA_PATH.write_text(text, encoding="utf-8", newline="\n")  # LF, as .gitattributes stores JSON
    print(f"wrote {SCHEMA_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
