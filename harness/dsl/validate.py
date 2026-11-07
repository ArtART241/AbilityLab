"""Validator for Spell DSL programs (spec §7.1).

Checks a program level by level and stops at the first level that fails:

L0  parse    - is the text valid JSON? (nothing is stripped; salvage is L3, later)
L1  schema   - does it conform to schema/spell.schema.json?
L2  semantic - rules the schema cannot express (see semantic.py)

Every issue names its level and a rule id, because which rule a model breaks
is itself a measurement (FF2). The result records each level as passed
(True), failed (False) or not checked (None).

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

from harness.dsl import vocab
from harness.dsl.issues import L0, L1, L2, LEVELS, Issue
from harness.dsl.schema_gen import SCHEMA_PATH
from harness.dsl.semantic import semantic_issues


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    level: str | None  # first failing level, None if valid
    levels: dict[str, bool | None]  # per level: passed, failed, or not checked
    issues: tuple[Issue, ...] = ()
    program: Any = field(default=None, compare=False)  # parsed JSON, if L0 passed

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "level": self.level,
            "levels": self.levels,
            "issues": [vars(i) for i in self.issues],
        }


def _result(failed_at: str | None, issues: tuple[Issue, ...] = (), program: Any = None) -> ValidationResult:
    levels: dict[str, bool | None] = {}
    for level in LEVELS:
        if failed_at is None or LEVELS.index(level) < LEVELS.index(failed_at):
            levels[level] = True
        elif level == failed_at:
            levels[level] = False
        else:
            levels[level] = None
    return ValidationResult(failed_at is None, failed_at, levels, issues, program)


@lru_cache(maxsize=1)
def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _schema_validator() -> Draft202012Validator:
    schema = load_schema()
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def reject_constant(name: str) -> None:
    """Python's json module accepts NaN and Infinity, which aren't JSON and pass every range check."""
    raise json.JSONDecodeError(f"{name} is not JSON", name, 0)


def validate(text: str) -> ValidationResult:
    """Validate program text (raw model output) through all levels."""
    try:
        program = json.loads(text, parse_constant=reject_constant)
    except json.JSONDecodeError as e:
        issue = Issue(L0, "json_syntax", "$", f"{e.msg} (line {e.lineno}, column {e.colno})")
        return _result(L0, (issue,))
    return validate_program(program)


def validate_program(program: Any) -> ValidationResult:
    """Validate an already parsed program (L1 and L2)."""
    schema_issues = tuple(_schema_issues(program))
    if schema_issues:
        return _result(L1, schema_issues, program)

    rule_issues = tuple(semantic_issues(program))
    if rule_issues:
        return _result(L2, rule_issues, program)

    return _result(None, (), program)


# --- L1: schema ----------------------------------------------------------------

def _schema_issues(program: Any) -> Iterator[Issue]:
    errors = sorted(_schema_validator().iter_errors(program), key=lambda e: list(e.path))
    for error in errors:
        yield _most_specific(error)


def _most_specific(error: ValidationError) -> Issue:
    """For oneOf failures, report the error from the variant the program meant.

    Every variant is recognisable by its tag ("type": "zone", "effect": "damage")
    or, for wrapped actions, by its single key ("spawn", "set_motion"). If the
    program names a variant, that variant's own error is the relevant one;
    otherwise the tag itself is unknown. Without this, a wrong value deep inside
    an effect is reported only as "... is not valid under any of the given schemas".
    """
    while error.validator == "oneOf" and error.context:
        if not isinstance(error.instance, dict):
            return Issue(L1, "type", error.json_path, f"{error.instance!r} is not an object")
        branches: dict[int, list[ValidationError]] = defaultdict(list)
        for sub in error.context:
            branches[sub.relative_schema_path[0]].append(sub)
        meant = [i for i, ref in enumerate(error.validator_value) if _is_meant(ref, error.instance)]
        if not meant or not branches[meant[0]]:
            return _unknown_variant(error)
        error = best_match(branches[meant[0]])
    return Issue(L1, str(error.validator), error.json_path, error.message)


def _variant_key(ref: dict) -> tuple[str, str | None]:
    """(key, value) that identifies a oneOf branch: its tag and tag value, or its wrapper key."""
    definition = load_schema()["$defs"][ref["$ref"].removeprefix("#/$defs/")]
    for key, prop in definition["properties"].items():
        if "const" in prop:
            return key, prop["const"]
    return definition["required"][0], None


def _is_meant(ref: dict, instance: dict) -> bool:
    key, value = _variant_key(ref)
    return instance.get(key) == value if value is not None else key in instance


def _unknown_variant(error: ValidationError) -> Issue:
    keys = [_variant_key(ref) for ref in error.validator_value]
    instance = error.instance

    if "spawn" in instance and ("spawn", None) not in keys and ("effect", "damage") in keys:
        return Issue(L1, "max_depth", f"{error.json_path}.spawn",
                     f"spawn is not allowed here: the maximum nesting depth is {vocab.MAX_DEPTH}")

    tags: dict[str, list[str]] = defaultdict(list)
    for key, value in keys:
        if value is not None:
            tags[key].append(value)
    for tag, allowed in tags.items():
        if tag in instance:
            return Issue(L1, "unknown_variant", f"{error.json_path}.{tag}",
                         f"unknown {tag} {instance[tag]!r}, expected one of {allowed}")
    expected = [f"'{key}'" for key in tags] + [f"'{key}'" for key, value in keys if value is None]
    return Issue(L1, "unknown_variant", error.json_path,
                 f"expected an object with one of the keys {', '.join(expected)}")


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
