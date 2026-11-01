"""Canonical form of Spell DSL programs (extended in Iteration 0, step 3).

Two programs that differ only in key order or number spelling (4 vs 4.0)
get the same canonical string, so identity checks and tree comparisons
count real differences only.

With mask_numbers=True every numeric value becomes "#", which leaves the
structure of a program (body types, effects, enums). That is the
basis for "same structure, different parameters" in the consistency analysis.
"""

from __future__ import annotations

import json
from typing import Any

NUMBER_MASK = "#"


def normalize(value: Any, mask_numbers: bool = False) -> Any:
    if isinstance(value, dict):
        return {k: normalize(v, mask_numbers) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v, mask_numbers) for v in value]
    if isinstance(value, bool):  # bool is a subclass of int, keep it as is
        return value
    if isinstance(value, (int, float)):
        if mask_numbers:
            return NUMBER_MASK
        if isinstance(value, float) and value.is_integer():
            return int(value)
    return value


def canonical(program: Any, mask_numbers: bool = False) -> str:
    """Compact JSON with sorted keys and normalised numbers."""
    return json.dumps(
        normalize(program, mask_numbers),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
