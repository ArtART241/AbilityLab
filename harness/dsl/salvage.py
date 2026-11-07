"""L3: can a broken output be repaired deterministically, without asking the model again? (spec §7.1)

Repairs, each logged with its path:
    extracted_json   text around the first JSON object is removed (fences, prose, trailing text)
    dropped_key      keys the language doesn't have are removed
    clamped_number   numbers outside their range are moved to the nearest allowed value
    dropped_empty    empty optional lists and objects are removed; they mean the same as left out

The repaired program then has to pass L1 and L2 like any other. If it doesn't, the spell
fizzles: wrong structure and wrong meaning are not guessed at.

DECISION: the spec also lists "fill missing optional params with defaults". That changes no
verdict: a missing optional field is already valid, the canonical form fills in its default,
and required fields have no default. So there is no such repair here.

Always starts from the raw output, so L3 doesn't depend on the fence policy.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from harness.dsl import vocab
from harness.dsl.issues import Issue
from harness.dsl.validate import reject_constant, validate_program
from harness.dsl.vocab import Int, ListOf, Num, Ref, Struct, Union, ValueType

EXTRACTED, DROPPED_KEY, CLAMPED, DROPPED_EMPTY = "extracted_json", "dropped_key", "clamped_number", "dropped_empty"


@dataclass(frozen=True)
class Repair:
    kind: str
    path: str
    detail: str


@dataclass(frozen=True)
class SalvageResult:
    valid: bool  # False: the spell fizzles
    repairs: tuple[Repair, ...] = ()
    issues: tuple[Issue, ...] = ()
    program: Any = field(default=None, compare=False)  # the repaired program, if it parsed

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "repairs": [vars(r) for r in self.repairs],
            "issues": [vars(i) for i in self.issues],
        }


def salvage(text: str) -> SalvageResult:
    repairs: list[Repair] = []
    program = _extract_object(text, repairs)
    if program is None:
        return SalvageResult(False, tuple(repairs), (Issue("L3", "no_json_object", "$", "no complete JSON object found"),))

    if isinstance(program, dict):
        _repair_struct(program, vocab.SPELL, "$", repairs)

    result = validate_program(program)
    return SalvageResult(result.valid, tuple(repairs), result.issues, program)


def _extract_object(text: str, repairs: list[Repair]) -> dict | None:
    """The first complete JSON object in the text."""
    start = text.find("{")
    if start < 0:
        return None
    try:
        program, end = json.JSONDecoder(parse_constant=reject_constant).raw_decode(text, start)
    except json.JSONDecodeError:
        return None
    if text[:start].strip() or text[end:].strip():
        repairs.append(Repair(EXTRACTED, "$", f"removed {start} characters before and {len(text) - end} after the object"))
    return program


def _repair_struct(obj: dict, struct: Struct, path: str, repairs: list[Repair], tag: str | None = None) -> None:
    fields = {f.name: f for f in struct.fields}
    for key in list(obj):
        key_path = f"{path}.{key}"
        if key == tag:
            continue
        field_ = fields.get(key)
        if field_ is None:
            del obj[key]
            repairs.append(Repair(DROPPED_KEY, key_path, "not part of the language here"))
        elif not field_.required and obj[key] in ([], {}):
            del obj[key]
            repairs.append(Repair(DROPPED_EMPTY, key_path, "empty, means the same as left out"))
        else:
            obj[key] = _repair_value(obj[key], field_.type, key_path, repairs)


def _repair_value(value: Any, type_: ValueType, path: str, repairs: list[Repair]) -> Any:
    if isinstance(type_, (Num, Int)):
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            clamped = max(type_.min, min(type_.max, value))
            if clamped != value:
                repairs.append(Repair(CLAMPED, path, f"{value} -> {clamped}"))
            return clamped
    elif isinstance(type_, ListOf):
        if isinstance(value, list):
            return [_repair_value(item, type_.item, f"{path}[{i}]", repairs) for i, item in enumerate(value)]
    elif isinstance(type_, Ref) and isinstance(value, dict):
        _repair_ref(value, type_.name, path, repairs)
    return value


def _repair_ref(obj: dict, name: str, path: str, repairs: list[Repair]) -> None:
    """Objects of an unknown variant stay as they are: which fields belong there can't be known."""
    if name == "action":
        if "spawn" in obj:
            _repair_struct(obj, vocab.SPAWN_ACTION, path, repairs)
        elif "set_motion" in obj:
            _repair_struct(obj, vocab.SET_MOTION_ACTION, path, repairs)
        else:
            _repair_variant(obj, vocab.EFFECT, path, repairs)
        return
    definition = vocab.DEFINITIONS[name]
    if isinstance(definition, Union):
        _repair_variant(obj, definition, path, repairs)
    else:
        _repair_struct(obj, definition, path, repairs)


def _repair_variant(obj: dict, union: Union, path: str, repairs: list[Repair]) -> None:
    tag_value = obj.get(union.tag)
    variant = next((v for v in union.variants if v.name == tag_value), None)
    if variant is not None:
        _repair_struct(obj, variant, path, repairs, tag=union.tag)
