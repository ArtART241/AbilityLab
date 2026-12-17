"""Every L1 issue of a program, for the failure statistics (C-29), without changing the validator.

The validator (`harness/dsl/validate.py`, frozen with `prereg-v1`, mirrored in C++) reports one issue
per `oneOf`: the body and each effect are one, and inside the alternative the program meant it keeps
only the most relevant error. Which programs pass is unaffected, but a body with two wrong effects
counts as one failure. Here the same walk keeps every error of the meant alternative instead, and
descends into nested `oneOf`s the same way. DECISION 17.12. (Artem, option b): count in the analysis,
leave the validator as it is.

Counted once per rule and place (rule, path). L0 has one issue by nature (the parser stops),
and L2 has a single rule today (`no_effect`, `harness/dsl/semantic.py`), so only L1 needs this.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterator

from jsonschema.exceptions import ValidationError

from harness.dsl.issues import L1, Issue
from harness.dsl.schema_walk import means
from harness.dsl.validate import _schema_validator, _unknown_variant, load_schema


def every_l1_issue(program: Any) -> list[Issue]:
    """All schema issues of a (capped) program in path order, one per rule and place: an effect missing
    four fields is one `required` there, not four (the messages differ, the failure is one)."""
    seen, issues = set(), []
    for error in sorted(_schema_validator().iter_errors(program), key=lambda e: list(e.path)):
        for issue in _expand(error, load_schema()):
            key = (issue.rule, issue.path)
            if key not in seen:
                seen.add(key)
                issues.append(issue)
    return issues


def _expand(error: ValidationError, root: dict) -> Iterator[Issue]:
    """As `validate._most_specific`, but every error of the meant alternative, not the most relevant one."""
    if error.validator == "oneOf" and error.context:
        if not isinstance(error.instance, dict):
            yield Issue(L1, "type", error.json_path, f"{error.instance!r} is not an object")
            return
        branches: dict[int, list[ValidationError]] = defaultdict(list)
        for sub in error.context:
            branches[sub.relative_schema_path[0]].append(sub)
        meant = [i for i, branch in enumerate(error.validator_value) if means(branch, error.instance, root)]
        if not meant or not branches[meant[0]]:
            yield _unknown_variant(error)
            return
        for sub in sorted(branches[meant[0]], key=lambda e: list(e.path)):
            yield from _expand(sub, root)
        return
    yield Issue(L1, str(error.validator), error.json_path, error.message)
