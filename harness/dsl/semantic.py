"""L2: rules the schema can't express (docs/dsl-v0.3-draft.md).

In v0.3 almost every rule is part of the schema, so constrained decoding guarantees it. One
remains, because it needs the whole body at once:

    no_effect      the cast body does nothing and shows nothing: a projectile, orb or zone
                   with no event and no light (a ray and a self body always have their event,
                   a barrier always blocks, a burst always has on_start)

v0.3.1 (item 3, Artem 11.11.2026): `entity_budget` is no longer a rule. It counted every body a
spell could ever create, while the limit is meant for live bodies, so it rejected spells such as
a storm that drops a bolt every second. The engine now caps live bodies per caster, and
potential_bodies() is still reported with every validation, so the thesis can say how many
programs could reach the cap.

Runs only on schema-valid programs, so the structure can be relied on. The C++ validator in
the game implements the same (CAVEATS C-33).
"""

from __future__ import annotations

import math
from typing import Iterator

from harness.dsl.issues import L2, Issue

DEFAULT_MAX_RANGE = 100  # a projectile without max_range or lifetime ends after this many metres


def semantic_issues(program: dict) -> Iterator[Issue]:
    body = program["body"]
    if not has_effect(body):
        yield Issue(L2, "no_effect", "$.body",
                    f"this {body['type']} has no event and no light, so it does nothing")


def events(body: dict) -> Iterator[tuple[str, object, list]]:
    """(field name, value, its actions) for every event on a body."""
    for key, value in body.items():
        if key.startswith("on_"):
            yield key, value, value if isinstance(value, list) else value.get("do", [])


def has_effect(body: dict) -> bool:
    if body["type"] == "barrier" or "light" in body:
        return True
    return any(actions for _, _, actions in events(body))


def potential_bodies(body: dict) -> int:
    """Upper bound of the bodies a body creates: itself (times its formation) plus everything it spawns.

    `on_enter` and `on_near` count once, as in v0.2: how often something enters can't be known.
    """
    instances = body.get("formation", {}).get("count", 1)
    own = 0 if body["type"] == "self" else instances
    spawned = 0
    for key, value, actions in events(body):
        per_firing = sum(potential_bodies(a["spawn"]) for a in actions if "spawn" in a)
        if per_firing:
            spawned += _firings(key, value, body) * per_firing
    return own + instances * spawned


def _firings(key: str, value, body: dict) -> int:
    if key == "on_every":
        return math.floor(_lifespan(body) / value["interval"] + 1e-9)
    if key == "on_hit" and body["type"] == "projectile":
        return 1 + body.get("pierce", 0) + body.get("bounce", 0)
    return 1


def _lifespan(body: dict) -> float:
    kind = body["type"]
    if kind == "zone":
        return body["duration"]
    if kind in ("orb", "barrier"):
        return body["lifetime"]
    if kind == "projectile":
        return body.get("lifetime", body.get("max_range", DEFAULT_MAX_RANGE) / body["speed"])
    return 0
