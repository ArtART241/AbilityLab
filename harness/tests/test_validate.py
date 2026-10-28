import json
from pathlib import Path

import pytest

from harness.dsl.canonical import canonical
from harness.dsl.validate import load_schema, validate

EXAMPLES = Path(__file__).resolve().parents[2] / "schema" / "examples"
VALID = sorted((EXAMPLES / "valid").glob("*.json"))
INVALID = sorted((EXAMPLES / "invalid").glob("*.json"))


def test_examples_exist():
    assert VALID and INVALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_examples(path):
    result = validate(path.read_text(encoding="utf-8"))
    assert result.valid, result.issues


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_examples_fail_in_expected_layer(path):
    # file names start with the layer that must catch the error: "<layer>__<case>.json"
    expected_layer = path.stem.split("__")[0]
    result = validate(path.read_text(encoding="utf-8"))
    assert not result.valid
    assert result.layer == expected_layer, result.issues


def test_schema_error_points_into_the_failing_effect():
    result = validate((EXAMPLES / "invalid" / "schema__damage_out_of_range.json").read_text(encoding="utf-8"))
    assert [i.path for i in result.issues] == ["$.delivery.effects[0].amount"]


def test_semantic_error_reports_nested_path():
    result = validate((EXAMPLES / "invalid" / "semantic__nested_spawn.json").read_text(encoding="utf-8"))
    assert [i.path for i in result.issues] == ["$.delivery.on_hit[0].delivery.on_hit[0]"]


def test_schema_itself_is_valid_json_schema():
    assert load_schema()["$schema"].endswith("2020-12/schema")


def test_canonical_ignores_key_order_and_number_spelling():
    a = json.loads('{"cost": 4, "name": "X", "cooldown": 2.0}')
    b = json.loads('{"name": "X", "cooldown": 2, "cost": 4.0}')
    assert canonical(a) == canonical(b)


def test_canonical_masked_keeps_structure_only():
    a = {"type": "damage", "amount": 40, "element": "fire"}
    b = {"type": "damage", "amount": 15, "element": "fire"}
    c = {"type": "damage", "amount": 15, "element": "frost"}
    assert canonical(a) != canonical(b)
    assert canonical(a, mask_numbers=True) == canonical(b, mask_numbers=True)
    assert canonical(b, mask_numbers=True) != canonical(c, mask_numbers=True)
