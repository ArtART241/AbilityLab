"""Canonical form of Spell DSL programs (spec §7.2, v0.3).

Two programs that mean the same get the same canonical form, so identity checks and tree
comparisons count real differences only. Removed differences:

- key order and number spelling (4 vs 4.0), rounded to 2 decimals
- the order of lists; only action lists keep theirs (an event's actions run in order):
  the value of an `on_...` field that is a list, and every `do`
- empty objects such as `"offset": {}`: they mean the same as left out (v0.2's empty_object rule)

v0.3 has no defaults to fill in: a left-out field can only be written one way, by leaving it out.
Since v0.3.1, two fields that are written out but change nothing are dropped: a body's
`direction: forward`, which means the same as no direction, and `follows_anchor` on a body whose
anchor isn't `caster` or `wand_tip`, because the engine only follows those (`this`, `nearest` and
`aim_point` are where something was when the body appeared).

mask_numbers=True turns every number into "#", which leaves the structure of a program. That is
the basis for "same structure, different parameters" (FF2).

strip_presentation=True removes what doesn't affect gameplay: `name`, `style.color`,
`style.vfx` and every `look`, so that two functionally identical spells count as identical
even if they're named or drawn differently.

Expects a schema-valid program (L1), with numbers already capped.
"""

from __future__ import annotations

import json
from typing import Any

NUMBER_MASK = "#"
FOLLOWED_ANCHORS = ("caster", "wand_tip")  # the engine follows only these (SpellBody.cpp, v0.3.1)
DECIMALS = 2


def canonical_form(program: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> dict:
    """The canonical program as a plain dict."""
    form = _drop_neutral(_drop_empty_objects(program))
    if strip_presentation:
        form = _strip_presentation(form)
    return _sort_lists(_normalize(form, mask_numbers))


def canonical(program: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> str:
    """Compact JSON with sorted keys: equal strings mean equal programs."""
    return _dump(canonical_form(program, mask_numbers, strip_presentation))


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _drop_empty_objects(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _drop_empty_objects(v) for k, v in value.items() if v != {}}
    if isinstance(value, list):
        return [_drop_empty_objects(v) for v in value]
    return value


def _drop_neutral(value: Any) -> Any:
    """Drops fields that are written out but change nothing (see the module's docstring)."""
    if isinstance(value, dict):
        is_body = "type" in value
        anchor = value.get("at", {}).get("anchor") if is_body and isinstance(value.get("at"), dict) else None
        return {k: _drop_neutral(v) for k, v in value.items()
                if not (is_body and k == "direction" and v == "forward")
                and not (is_body and k == "follows_anchor" and anchor not in FOLLOWED_ANCHORS)}
    if isinstance(value, list):
        return [_drop_neutral(v) for v in value]
    return value


def _strip_presentation(program: dict) -> dict:
    stripped = {k: v for k, v in program.items() if k != "name"}
    stripped["style"] = {"element": program["style"]["element"]}
    stripped["body"] = _without_looks(program["body"])
    return stripped


def _without_looks(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _without_looks(v) for k, v in value.items() if k != "look"}
    if isinstance(value, list):
        return [_without_looks(v) for v in value]
    return value


def _normalize(value: Any, mask_numbers: bool) -> Any:
    if isinstance(value, dict):
        return {k: _normalize(v, mask_numbers) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v, mask_numbers) for v in value]
    if isinstance(value, bool):  # bool is a subclass of int, keep it as is
        return value
    if isinstance(value, (int, float)):
        if mask_numbers:
            return NUMBER_MASK
        rounded = round(float(value), DECIMALS)
        return int(rounded) if rounded.is_integer() else rounded
    return value


def _is_action_list(key: str, value: Any) -> bool:
    return isinstance(value, list) and (key == "do" or key.startswith("on_"))


def _sort_lists(value: Any) -> Any:
    """Sorts all lists except action lists, by their canonical JSON (innermost first)."""
    if isinstance(value, dict):
        return {k: ([_sort_lists(a) for a in v] if _is_action_list(k, v) else _sort_lists(v)) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_sort_lists(v) for v in value), key=_dump)
    return value
