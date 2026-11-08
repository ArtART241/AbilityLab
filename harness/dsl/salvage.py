"""L3: can a broken output be repaired deterministically, without asking the model again? (spec §7.1)

Repairs, each logged with its path:
    extracted_json   text around the first JSON object is removed (fences, prose, trailing text)
    dropped_key      keys that don't exist in that part of the program are removed
    dropped_empty    empty optional lists and objects are removed; they mean the same as left out

The repaired program then goes through capping, L1 and L2 like any other. If it doesn't pass,
the spell fizzles: wrong structure and wrong meaning are not guessed at. Numbers out of range
need no repair here: since v0.3 every validation caps them (cap.py).

DECISION: an event that a body doesn't have (`on_hit` on a barrier) is not dropped, although
it's a key that doesn't exist there. Dropping it would silently remove what the spell does, so
such a spell fizzles instead. In v0.2 this was an L2 rule and fizzled too.

Which part of the schema a part of the program is follows schema_walk.py, as in capping.
Always starts from the raw output, so L3 doesn't depend on the fence policy.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from harness.dsl.issues import Issue
from harness.dsl.schema_walk import meant_branch, resolve
from harness.dsl.validate import load_schema, reject_constant, validate_program

EXTRACTED, DROPPED_KEY, DROPPED_EMPTY = "extracted_json", "dropped_key", "dropped_empty"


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
    program: Any = field(default=None, compare=False)  # the repaired program with numbers capped, if it parsed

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

    schema = load_schema()
    _repair(program, schema, schema, "$", repairs)
    result = validate_program(program)
    return SalvageResult(result.valid, tuple(repairs), result.issues, result.program)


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


def _repair(value: Any, schema: dict, root: dict, path: str, repairs: list[Repair]) -> None:
    """Repairs in place. Parts of an unknown alternative stay as they are: which keys belong there can't be known."""
    schema = resolve(schema, root)
    if "oneOf" in schema:
        branch = meant_branch(schema, value, root)
        if branch is not None:
            _repair(value, branch, root, path, repairs)
        return
    if isinstance(value, dict) and "properties" in schema:
        properties, required = schema["properties"], schema.get("required", [])
        for key in list(value):
            key_path = f"{path}.{key}"
            if key not in properties:
                if not key.startswith("on_"):  # see the DECISION above
                    del value[key]
                    repairs.append(Repair(DROPPED_KEY, key_path, "not part of the language here"))
            elif key not in required and value[key] in ([], {}):
                del value[key]
                repairs.append(Repair(DROPPED_EMPTY, key_path, "empty, means the same as left out"))
            else:
                _repair(value[key], properties[key], root, key_path, repairs)
    elif isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            _repair(item, schema["items"], root, f"{path}[{index}]", repairs)
