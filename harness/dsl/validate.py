"""Validator for Spell DSL programs (spec §7.1, v0.3).

Checks a program level by level and stops at the first level that fails:

L0  parse    - is the text valid JSON? (nothing is stripped; salvage is L3, salvage.py)
     capping - numbers outside their range are set to the nearest limit and reported (cap.py)
L1  schema   - does it conform to schema/spell.schema.json?
L2  semantic - the rule the schema cannot express (see semantic.py); the number of bodies the
               spell can create is reported, not judged (v0.3.1)

Every issue names its level and a rule id, because which rule a model breaks
is itself a measurement (FF2). The result records each level as passed
(True), failed (False) or not checked (None).

CLI:  python -m harness.dsl.validate <file.json | ->
"""

from __future__ import annotations

import copy
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, relevance

from harness.dsl import vocab
from harness.dsl.cap import Capped, cap_numbers
from harness.dsl.issues import L0, L1, L2, LEVELS, Issue
from harness.dsl.schema_walk import discriminators, means
from harness.dsl.schema_gen import SCHEMA_PATH
from harness.dsl.semantic import potential_bodies, semantic_issues


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    level: str | None  # first failing level, None if valid
    levels: dict[str, bool | None]  # per level: passed, failed, or not checked
    issues: tuple[Issue, ...] = ()
    program: Any = field(default=None, compare=False)  # parsed JSON, if L0 passed; numbers capped
    capped: tuple[Capped, ...] = ()  # numbers that were out of range, before L1
    bodies: int | None = None  # upper bound of the bodies the spell can create, if L1 passed (semantic.py)

    def to_dict(self) -> dict:
        return {
            "valid": self.valid,
            "level": self.level,
            "levels": self.levels,
            "issues": [vars(i) for i in self.issues],
            "capped": [vars(c) for c in self.capped],
            "bodies": self.bodies,
        }


def _result(failed_at: str | None, issues: tuple[Issue, ...] = (), program: Any = None,
            capped: tuple[Capped, ...] = (), bodies: int | None = None) -> ValidationResult:
    levels: dict[str, bool | None] = {}
    for level in LEVELS:
        if failed_at is None or LEVELS.index(level) < LEVELS.index(failed_at):
            levels[level] = True
        elif level == failed_at:
            levels[level] = False
        else:
            levels[level] = None
    return ValidationResult(failed_at is None, failed_at, levels, issues, program, capped, bodies)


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
    """Validate an already parsed program: capping, then L1 and L2. The program isn't changed;
    the result holds the capped copy."""
    program = copy.deepcopy(program)
    capped = tuple(cap_numbers(program, load_schema()))

    schema_issues = tuple(_schema_issues(program))
    if schema_issues:
        return _result(L1, schema_issues, program, capped)

    bodies = int(potential_bodies(program["body"]))  # a whole number, also if a model wrote "count": 3.0
    rule_issues = tuple(semantic_issues(program))
    if rule_issues:
        return _result(L2, rule_issues, program, capped, bodies)

    return _result(None, (), program, capped, bodies)


# --- L1: schema ----------------------------------------------------------------

def _schema_issues(program: Any) -> Iterator[Issue]:
    errors = sorted(_schema_validator().iter_errors(program), key=lambda e: list(e.path))
    for error in errors:
        yield _most_specific(error)


def _most_specific(error: ValidationError) -> Issue:
    """For oneOf failures, report the error from the alternative the program meant.

    Every alternative is recognisable (schema_walk.py): by its tag ("type": "zone",
    "effect": "damage"), its word list ("anchor": "caster") or, for wrapped actions, its single
    key ("spawn"). If the program names an alternative, that one's own error is the relevant
    one; otherwise the tag itself is unknown. Without this, a wrong value deep inside an effect
    is reported only as "... is not valid under any of the given schemas".
    """
    root = load_schema()
    while error.validator == "oneOf" and error.context:
        if not isinstance(error.instance, dict):
            return Issue(L1, "type", error.json_path, f"{error.instance!r} is not an object")
        branches: dict[int, list[ValidationError]] = defaultdict(list)
        for sub in error.context:
            branches[sub.relative_schema_path[0]].append(sub)
        meant = [i for i, branch in enumerate(error.validator_value) if means(branch, error.instance, root)]
        if not meant or not branches[meant[0]]:
            return _unknown_variant(error)
        # not best_match: it descends into nested oneOfs on its own and may pick the wrong alternative there
        error = max(branches[meant[0]], key=relevance)
    return Issue(L1, str(error.validator), error.json_path, error.message)


def _unknown_variant(error: ValidationError) -> Issue:
    root = load_schema()
    keys = [key for branch in error.validator_value for key in discriminators(branch, root)]
    instance = error.instance

    wrappers = {key for key, allowed in keys if allowed is None}
    if "spawn" in instance and "spawn" not in wrappers and any(k == "effect" for k, _ in keys):
        # the deepest level has no spawn; a `self` body has none at all (and no `kill`)
        if any(k == "effect" and allowed == ["kill"] for k, allowed in keys):
            return Issue(L1, "max_depth", f"{error.json_path}.spawn",
                         f"spawn is not allowed here: the maximum nesting depth is {vocab.MAX_DEPTH}")
        return Issue(L1, "unknown_variant", f"{error.json_path}.spawn", "a self body can't spawn anything")

    tags: dict[str, list] = defaultdict(list)
    for key, allowed in keys:
        if allowed is not None:
            tags[key] += [v for v in allowed if v not in tags[key]]
    for tag, allowed in tags.items():
        if tag in instance:
            return Issue(L1, "unknown_variant", f"{error.json_path}.{tag}",
                         f"{tag} {instance[tag]!r} isn't possible here, expected one of {allowed}")
    expected = [f"'{key}'" for key in tags] + [f"'{key}'" for key in sorted(wrappers)]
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
