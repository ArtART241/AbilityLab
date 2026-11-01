import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from harness.dsl import vocab
from harness.dsl.schema_gen import SCHEMA_PATH, build_schema, render

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))


@pytest.fixture(scope="module")
def validator():
    return Draft202012Validator(build_schema())


def is_valid(validator, program) -> bool:
    return not list(validator.iter_errors(program))


def test_committed_schema_is_up_to_date():
    # the schema file is generated; a stale file means vocab.py changed without regenerating
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render(build_schema())


def test_schema_is_a_valid_json_schema():
    Draft202012Validator.check_schema(build_schema())


def test_schema_has_no_recursive_refs():
    defs = build_schema()["$defs"]

    def refs(node):
        if isinstance(node, dict):
            if "$ref" in node:
                yield node["$ref"].removeprefix("#/$defs/")
            for value in node.values():
                yield from refs(value)
        elif isinstance(node, list):
            for value in node:
                yield from refs(value)

    def visit(name, path):
        assert name not in path, f"recursive $ref: {' -> '.join(path + (name,))}"
        for child in refs(defs[name]):
            visit(child, path + (name,))

    for name in defs:
        visit(name, ())


def test_fixtures_exist():
    assert VALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixtures(validator, path):
    program = json.loads(path.read_text(encoding="utf-8"))
    errors = [e.message for e in validator.iter_errors(program)]
    assert not errors


def nested(depth: int) -> dict:
    """A spell whose spawn chain is `depth` hops long."""
    spell = {
        "name": f"Level {depth}",
        "style": {"element": "neutral"},
        "body": {"type": "zone", "at": {"anchor": "this"}, "shape": {"kind": "sphere", "radius": 1}, "duration": 0},
    }
    for level in range(depth - 1, -1, -1):
        spell = {
            "name": f"Level {level}",
            "style": {"element": "neutral"},
            "body": {"type": "self"},
            "triggers": [{"on": {"event": "start"}, "actions": [{"spawn": {"spell": spell}}]}],
        }
    return spell


@pytest.mark.parametrize("depth", range(vocab.MAX_DEPTH + 1))
def test_depth_up_to_max_is_valid(validator, depth):
    assert is_valid(validator, nested(depth))


def test_depth_beyond_max_is_invalid(validator):
    assert not is_valid(validator, nested(vocab.MAX_DEPTH + 1))


def test_effect_without_target_is_invalid(validator):
    program = nested(0)
    program["triggers"] = [{"on": {"event": "start"}, "actions": [{"effect": "damage", "amount": 10}]}]
    assert not is_valid(validator, program)


def test_empty_trigger_list_is_invalid(validator):
    # "no triggers" is written by leaving the field out (one way to say it)
    program = nested(0)
    program["triggers"] = []
    assert not is_valid(validator, program)
