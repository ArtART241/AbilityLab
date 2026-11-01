"""Validity levels and the issue record shared by the validator modules."""

from __future__ import annotations

from dataclasses import dataclass

L0, L1, L2 = "L0", "L1", "L2"  # parse, schema, semantic (spec §7.1); L3 salvage comes later
LEVELS = (L0, L1, L2)


@dataclass(frozen=True)
class Issue:
    level: str
    rule: str  # L0: json_syntax; L1: the failing schema keyword or max_depth/unknown_variant; L2: rule id
    path: str  # JSONPath-like location, e.g. "$.triggers[0].actions[1]"
    message: str
