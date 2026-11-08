"""Caps numbers to their limits instead of rejecting the program (decision 6, Artem 07.11.2026).

llama.cpp doesn't enforce decimal ranges (CAVEATS C-01), so a model can write `radius: 200`.
Before L1, every number outside its field's range is set to the nearest limit, and each change
is reported, so logs and the thesis can count how often it happened. Only numbers change:
anything else that's wrong stays wrong. Whole numbers are capped the same way; under
constrained decoding the grammar already keeps them in range.

The walk follows the schema to find each number's own field (schema_walk.py). Where a part
means no alternative of a oneOf, it's left alone and L1 will reject it.

The C++ validator does the same (SpellValidator*.cpp, CAVEATS C-33).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from harness.dsl.schema_walk import meant_branch, resolve


@dataclass(frozen=True)
class Capped:
    path: str
    original: float
    capped: float


def cap_numbers(program: Any, schema: dict) -> list[Capped]:
    """Caps out-of-range numbers in place. Returns the changes."""
    changes: list[Capped] = []
    if isinstance(program, dict):
        _walk(program, schema, schema, "$", changes)
    return changes


def _walk(value: Any, schema: dict, root: dict, path: str, changes: list[Capped]) -> Any:
    schema = resolve(schema, root)
    if "oneOf" in schema:
        branch = meant_branch(schema, value, root)
        return value if branch is None else _walk(value, branch, root, path, changes)
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and schema.get("type") in ("number", "integer"):
        low, high = schema.get("minimum"), schema.get("maximum")
        capped = value
        if low is not None and value < low:
            capped = low
        if high is not None and value > high:
            capped = high
        if capped != value:
            changes.append(Capped(path, value, capped))
        return capped
    if isinstance(value, dict) and "properties" in schema:
        for key, sub in schema["properties"].items():
            if key in value:
                value[key] = _walk(value[key], sub, root, f"{path}.{key}", changes)
        return value
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            value[index] = _walk(item, schema["items"], root, f"{path}[{index}]", changes)
    return value
