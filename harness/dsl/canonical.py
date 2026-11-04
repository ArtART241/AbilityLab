"""Canonical form of Spell DSL programs (spec §7.2).

Two programs that mean the same get the same canonical form, so identity checks
and tree comparisons count real differences only. Removed differences:

- key order and number spelling (4 vs 4.0), rounded to 2 decimals
- the order of lists; only a trigger's `actions` keep theirs (spec §3)
- left-out optional fields: defaults from vocab.py are filled in

mask_numbers=True turns every number into "#", which leaves the structure of a
program. That is the basis for "same structure, different parameters" (FF2).

strip_presentation=True removes what doesn't affect gameplay: `name`, `style.color`
and `style.vfx`, so that two functionally identical spells count as identical even if
they are named differently.

Expects a schema-valid program (L1).
"""

from __future__ import annotations

import json
from typing import Any

from harness.dsl import vocab
from harness.dsl.vocab import ListOf, Ref, Struct, Union, ValueType

NUMBER_MASK = "#"
DECIMALS = 2

# DECISION: these fields have no default in the schema, but leaving them out means the same
# as writing them out. Filled in here only, so the schema and the grammar stay small.
IMPLICIT_OBJECTS = {
    "modifiers": {},
    "filter": {},
    "offset": {},
    "motion": {"kind": "straight"},
    "formation": {"kind": "single"},
}


def canonical_form(program: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> dict:
    """The canonical program as a plain dict."""
    filled = _fill_spell(program)
    if strip_presentation:
        _strip_presentation(filled)
    return _sort_lists(_normalize(filled, mask_numbers))


def canonical(program: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> str:
    """Compact JSON with sorted keys: equal strings mean equal programs."""
    return _dump(canonical_form(program, mask_numbers, strip_presentation))


def _dump(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# --- defaults -------------------------------------------------------------------------

def _fill_spell(spell: dict) -> dict:
    return _fill_struct(spell, vocab.SPELL, spell["style"]["element"])


def _fill_struct(obj: dict, struct: Struct, element: str) -> dict:
    filled = dict(obj)
    for field in struct.fields:
        if field.name in filled:
            filled[field.name] = _fill_value(filled[field.name], field.type, element)
        elif field.default is not None:
            filled[field.name] = field.default
        elif field.name in IMPLICIT_OBJECTS and isinstance(field.type, Ref):
            filled[field.name] = _fill_value(dict(IMPLICIT_OBJECTS[field.name]), field.type, element)
    return filled


def _fill_value(value: Any, type_: ValueType, element: str) -> Any:
    if isinstance(type_, ListOf):
        return [_fill_value(item, type_.item, element) for item in value]
    if not isinstance(type_, Ref):
        return value
    if type_.name == "spell":
        return _fill_spell(value)
    if type_.name == "action":
        return _fill_action(value, element)
    definition = vocab.DEFINITIONS[type_.name]
    if isinstance(definition, Union):
        return _fill_struct(value, vocab.variant(definition, value[definition.tag]), element)
    return _fill_struct(value, definition, element)


def _fill_action(action: dict, element: str) -> dict:
    if "spawn" in action:
        return _fill_struct(action, vocab.SPAWN_ACTION, element)
    if "set_motion" in action:
        return _fill_struct(action, vocab.SET_MOTION_ACTION, element)
    filled = _fill_struct(action, vocab.variant(vocab.EFFECT, action["effect"]), element)
    if action["effect"] == "damage":
        filled.setdefault("element", element)  # spec §4.6: defaults to style.element
    return filled


# --- presentation ---------------------------------------------------------------------

def _strip_presentation(node: Any) -> None:
    """Removes presentation fields in place, in every nested spell too."""
    if isinstance(node, dict):
        if "style" in node and "body" in node:
            node.pop("name", None)
            node["style"] = {"element": node["style"]["element"]}
        for value in node.values():
            _strip_presentation(value)
    elif isinstance(node, list):
        for value in node:
            _strip_presentation(value)


# --- numbers and order ----------------------------------------------------------------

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


def _sort_lists(value: Any) -> Any:
    """Sorts all lists except `actions`, by their canonical JSON (innermost first)."""
    if isinstance(value, dict):
        return {k: (_sort_actions(v) if k == "actions" else _sort_lists(v)) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_sort_lists(v) for v in value), key=_dump)
    return value


def _sort_actions(actions: list) -> list:
    return [_sort_lists(action) for action in actions]
