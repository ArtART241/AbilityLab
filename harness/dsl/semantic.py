"""L2: semantic rules the schema cannot express (spec §7.1, CAVEATS C-13).

Runs only on schema-valid programs, so the structure can be relied on.
Every rule yields Issues with its own rule id; the C++ validator in UE has to
implement the same rules, checked by the shared fixtures in data/fixtures/.
"""

from __future__ import annotations

import math
from typing import Iterator

from harness.dsl import vocab
from harness.dsl.issues import L2, Issue

# Events whose `subject` is an entity (spec §4.5); all others have none.
SUBJECT_EVENTS = ("hit", "enter", "target_in_range")

# Effects that only make sense on targets carrying certain tags (spec §7.1).
REQUIRED_TAGS = {
    "destroy": ("Destructible",),
    "kill": ("Creature",),
    "teleport": ("Creature", "Movable"),  # unless the target is the caster
}


def semantic_issues(program: dict) -> Iterator[Issue]:
    yield from _check_spell(program, "$", parent_event=None)
    yield from _check_empty_objects(program, "$")
    bodies = _potential_bodies(program)
    if bodies > vocab.ENTITY_BUDGET:
        yield Issue(L2, "entity_budget", "$",
                    f"this spell can create up to {bodies} bodies, the budget is {vocab.ENTITY_BUDGET}")


def _body(spell: dict) -> dict:
    """The spell's body with defaults filled in."""
    body = spell["body"]
    return vocab.with_defaults(vocab.variant(vocab.BODY, body["type"]), body)


# --- per spell --------------------------------------------------------------------

def _check_spell(spell: dict, path: str, parent_event: str | None) -> Iterator[Issue]:
    """parent_event: the event of the trigger that spawned this spell, None for the cast spell."""
    body = _body(spell)
    yield from _check_body(body, f"{path}.body", parent_event, spawned=path != "$")

    for i, trigger in enumerate(spell.get("triggers", [])):
        trigger_path = f"{path}.triggers[{i}]"
        on = trigger["on"]
        event = on["event"]

        problem = _event_problem(event, body)
        if problem:
            yield Issue(L2, problem[0], f"{trigger_path}.on.event", problem[1])
        if event == "target_in_range":
            yield from _check_selector(on["target"], f"{trigger_path}.on.target", event, body, event_target=True)

        for j, action in enumerate(trigger["actions"]):
            action_path = f"{trigger_path}.actions[{j}]"
            if "effect" in action:
                yield from _check_effect(action, action_path, event, body)
            elif "set_motion" in action:
                yield from _check_set_motion(action["set_motion"], action_path, event, body)
            elif "spawn" in action:
                yield from _check_spell(action["spawn"]["spell"], f"{action_path}.spawn.spell", parent_event=event)


def _check_body(body: dict, path: str, parent_event: str | None, spawned: bool) -> Iterator[Issue]:
    anchor = body.get("at", {}).get("anchor")
    if not spawned and anchor in ("this", "subject"):
        yield Issue(L2, "anchor_context", f"{path}.at.anchor",
                    f"the cast spell has no parent body or event, so '{anchor}' is undefined; "
                    "use caster, wand_tip or aim_point")
    if spawned and anchor == "subject" and parent_event not in SUBJECT_EVENTS:
        yield Issue(L2, "anchor_context", f"{path}.at.anchor",
                    f"the spawning event '{parent_event}' has no subject")

    if body["type"] == "projectile":
        if body["count"] > 1 and "formation" not in body:
            yield Issue(L2, "formation_count", path, "count > 1 needs a formation")
        kind = body.get("formation", {}).get("kind", "single")
        if body["count"] == 1 and kind != "single":
            yield Issue(L2, "formation_count", f"{path}.formation", f"a {kind} formation needs count > 1")
        motion = body.get("motion", {})
        if motion.get("kind") == "seek":
            yield from _check_nearest_range(motion["target"], f"{path}.motion.target")

    shape = body.get("shape", {})
    if shape.get("kind") == "ring" and shape["inner"] >= shape["outer"]:
        yield Issue(L2, "ring_radii", f"{path}.shape", "a ring's inner radius must be smaller than its outer radius")


# --- events -----------------------------------------------------------------------

def _has_lifetime(body: dict) -> bool:
    kind = body["type"]
    return (kind in ("orb", "barrier")
            or (kind == "zone" and body["duration"] > 0)
            or (kind == "projectile" and "lifetime" in body))


def _event_problem(event: str, body: dict) -> tuple[str, str] | None:
    """(rule, message) if `event` can never fire on `body` (spec §4.5)."""
    kind = body["type"]
    if kind == "zone" and body["duration"] == 0 and event != "start":
        return "burst_zone_events", f"a zone with duration 0 is a single burst; '{event}' never fires, only 'start'"

    fires, needs = {
        "start": (True, ""),
        "after": (True, ""),
        "hit": (kind in ("ray", "projectile"), "a ray or projectile"),
        "stop": (kind == "projectile" and "stop_on" in body.get("modifiers", {}),
                 "a projectile with modifiers.stop_on"),
        "expire": (_has_lifetime(body), "a body with lifetime or duration"),
        "recast": (_has_lifetime(body), "a body with lifetime or duration"),
        "every": (kind in ("zone", "orb", "projectile"), "a zone, orb or projectile"),
        "enter": (kind == "zone", "a zone"),
        "target_in_range": (kind in ("projectile", "orb"), "a projectile or orb"),
    }[event]
    if not fires:
        return "event_body", f"'{event}' never fires on this '{kind}' body; it needs {needs}"
    return None


# --- actions and selectors --------------------------------------------------------

def _check_effect(effect: dict, path: str, event: str, body: dict) -> Iterator[Issue]:
    target = effect["target"]
    yield from _check_selector(target, f"{path}.target", event, body)

    allowed = REQUIRED_TAGS.get(effect["effect"])
    if allowed and not (effect["effect"] == "teleport" and target["select"] == "caster"):
        if not _filter_requires(target, allowed):
            yield Issue(L2, "required_filter", f"{path}.target",
                        f"'{effect['effect']}' needs a target filter on {' or '.join(allowed)}")


def _check_set_motion(motion: dict, path: str, event: str, body: dict) -> Iterator[Issue]:
    if body["type"] not in ("projectile", "orb"):
        yield Issue(L2, "set_motion_body", path, f"set_motion needs a projectile or orb, not a '{body['type']}'")
    if motion["kind"] == "seek":
        yield from _check_selector(motion["target"], f"{path}.set_motion.target", event, body)


def _check_selector(selector: dict, path: str, event: str, body: dict, event_target: bool = False) -> Iterator[Issue]:
    select = selector["select"]
    if select == "subject" and event not in SUBJECT_EVENTS and not event_target:
        yield Issue(L2, "subject_unavailable", f"{path}.select",
                    f"'{event}' has no subject; use caster, this or occupants")
    if select == "occupants" and body["type"] != "zone":
        yield Issue(L2, "occupants_without_zone", f"{path}.select",
                    f"'occupants' needs a zone body, not a '{body['type']}'")
    if not event_target:  # as target_in_range's own target, the event's range applies
        yield from _check_nearest_range(selector, path)


def _check_nearest_range(selector: dict, path: str) -> Iterator[Issue]:
    if selector["select"] == "nearest" and "range" not in selector:
        yield Issue(L2, "nearest_range", path, "'nearest' needs a range")


def _filter_requires(selector: dict, allowed: tuple[str, ...]) -> bool:
    """True if the filter guarantees the target carries one of the allowed tags."""
    f = selector.get("filter", {})
    tags_any = f.get("tags_any", [])
    return (any(tag in allowed for tag in f.get("tags_all", []))
            or (bool(tags_any) and all(tag in allowed for tag in tags_any)))


# --- whole-program rules ----------------------------------------------------------

def _check_empty_objects(node, path: str) -> Iterator[Issue]:
    # objects whose fields are all optional (offset, filter, modifiers) are left out instead of written as {}
    if isinstance(node, dict):
        if not node:
            yield Issue(L2, "empty_object", path, "empty object; leave the field out instead")
        for key, value in node.items():
            yield from _check_empty_objects(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _check_empty_objects(value, f"{path}[{i}]")


def _potential_bodies(spell: dict) -> int:
    """Upper bound of the bodies a spell creates: its own plus everything its triggers spawn."""
    body = _body(spell)
    instances = body.get("count", 1)
    own = 0 if body["type"] == "self" else instances

    spawned_per_instance = 0
    for trigger in spell.get("triggers", []):
        per_firing = sum(_potential_bodies(a["spawn"]["spell"]) for a in trigger["actions"] if "spawn" in a)
        if per_firing:
            spawned_per_instance += _firings(trigger["on"], body) * per_firing
    return own + instances * spawned_per_instance


def _firings(on: dict, body: dict) -> int:
    """How often a trigger can fire per body instance."""
    event = on["event"]
    if event == "every":
        return math.floor(_lifespan(body) / on["interval"] + 1e-9)
    if event == "hit" and body["type"] == "projectile":
        modifiers = vocab.with_defaults(vocab.MODIFIERS, body.get("modifiers", {}))
        return 1 + modifiers["pierce"] + modifiers["bounce"]
    # DECISION: `enter` counts once, although it fires per entering entity; the
    # engine still enforces the budget at runtime (spec §5.4).
    return 1


def _lifespan(body: dict) -> float:
    kind = body["type"]
    if kind == "zone":
        return body["duration"]
    if kind in ("orb", "barrier"):
        return body["lifetime"]
    if kind == "projectile":
        return body.get("lifetime", body["max_range"] / body["speed"])
    return 0
