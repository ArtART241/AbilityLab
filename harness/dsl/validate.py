"""Validator for ability programs (DSL v0).

Checks a program in three layers and stops at the first layer that fails:

1. parse    - is the text valid JSON?
2. schema   - does it conform to schema/ability.schema.json?
3. semantic - rules the schema does not express (cross-field and nesting rules).

The failing layer is part of the result because which layer catches an error
is itself a measurement (FF2).

CLI:  python -m harness.dsl.validate <file.json | ->
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "ability.schema.json"

PARSE, SCHEMA, SEMANTIC = "parse", "schema", "semantic"


@dataclass(frozen=True)
class Issue:
    layer: str
    path: str  # JSONPath-like location, e.g. "$.delivery.on_hit[1]"
    message: str


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    layer: str | None  # first failing layer, None if valid
    issues: tuple[Issue, ...] = ()
    program: Any = field(default=None, compare=False)  # parsed JSON, if parsing succeeded

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "layer": self.layer,
            "issues": [vars(i) for i in self.issues],
        }


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _schema_validator() -> Draft202012Validator:
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate(text: str) -> ValidationResult:
    """Validate program text (raw model output) through all three layers."""
    try:
        program = json.loads(text)
    except json.JSONDecodeError as e:
        issue = Issue(PARSE, "$", f"{e.msg} (line {e.lineno}, column {e.colno})")
        return ValidationResult(False, PARSE, (issue,))
    return validate_program(program)


def validate_program(program: Any) -> ValidationResult:
    """Validate an already parsed program (schema and semantic layers)."""
    schema_issues = tuple(_schema_issues(program))
    if schema_issues:
        return ValidationResult(False, SCHEMA, schema_issues, program)

    semantic_issues = tuple(_semantic_issues(program))
    if semantic_issues:
        return ValidationResult(False, SEMANTIC, semantic_issues, program)

    return ValidationResult(True, None, (), program)


# --- schema layer -------------------------------------------------------------

def _schema_issues(program: Any) -> Iterator[Issue]:
    errors = sorted(_schema_validator().iter_errors(program), key=lambda e: list(e.path))
    for error in errors:
        yield _most_specific(error)


def _most_specific(error: ValidationError) -> Issue:
    """For oneOf failures, report the error from the branch the program meant.

    Every oneOf branch is discriminated by its "type" const. If exactly one
    branch accepts the program's "type", its errors are the relevant ones;
    if none does, the type itself is unknown.
    Without this, an out-of-range value deep inside an effect is reported only
    as "... is not valid under any of the given schemas" at the delivery.
    """
    while error.validator == "oneOf" and error.context:
        branches: dict[int, list[ValidationError]] = defaultdict(list)
        for sub in error.context:
            branches[sub.relative_schema_path[0]].append(sub)
        meant = [errs for errs in branches.values() if not any(_is_type_mismatch(e) for e in errs)]
        if not meant:
            allowed = [e.validator_value for e in error.context if _is_type_mismatch(e)]
            found = error.instance.get("type") if isinstance(error.instance, dict) else None
            return Issue(SCHEMA, f"{error.json_path}.type", f"unknown type {found!r}, expected one of {allowed}")
        error = best_match(meant[0] if len(meant) == 1 else error.context)
    return Issue(SCHEMA, error.json_path, error.message)


def _is_type_mismatch(error: ValidationError) -> bool:
    return error.validator == "const" and list(error.relative_path) == ["type"]


# --- semantic layer -------------------------------------------------------------

def _semantic_issues(program: dict) -> Iterator[Issue]:
    yield from _check_delivery(program["delivery"], "$.delivery", spawned=False)


def _check_delivery(delivery: dict, path: str, spawned: bool) -> Iterator[Issue]:
    kind = delivery["type"]

    if spawned and kind == "self":
        yield Issue(SEMANTIC, path, "a spawned delivery cannot be 'self' (there is no caster at the spawn point)")

    if kind == "area":
        duration = delivery["duration"]
        tick = delivery.get("tick_interval")
        if duration == 0 and tick is not None:
            yield Issue(SEMANTIC, path, "tick_interval is set, but duration 0 means a single burst")
        elif duration > 0 and tick is None:
            yield Issue(SEMANTIC, path, "an area with duration > 0 needs a tick_interval")
        elif tick is not None and tick > duration:
            yield Issue(SEMANTIC, path, f"tick_interval ({tick}) is longer than duration ({duration})")

    for key in ("effects", "on_hit", "on_expire"):
        for i, effect in enumerate(delivery.get(key, [])):
            if effect["type"] != "spawn":
                continue
            effect_path = f"{path}.{key}[{i}]"
            if spawned:
                yield Issue(SEMANTIC, effect_path, "spawned deliveries may not spawn again (max. nesting depth 2)")
            yield from _check_delivery(effect["delivery"], f"{effect_path}.delivery", spawned=True)


# --- CLI ----------------------------------------------------------------------

def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m harness.dsl.validate <file.json | ->", file=sys.stderr)
        return 2
    text = sys.stdin.read() if argv[0] == "-" else Path(argv[0]).read_text(encoding="utf-8")
    result = validate(text)
    print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    return 0 if result.valid else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
