from pathlib import Path

import pytest

from harness.dsl.validate import validate

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))
INVALID = sorted((FIXTURES / "invalid").glob("*.json"))


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def test_fixtures_exist():
    assert VALID and INVALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixtures_pass_every_level(path):
    result = validate(read(path))
    assert result.valid, result.issues
    assert result.levels == {"L0": True, "L1": True, "L2": True}


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_fixtures_fail_with_expected_level_and_rule(path):
    # file names: "<level>__<rule>__<case>.json"; each fixture contains exactly one mistake
    expected_level, expected_rule, _ = path.stem.split("__")
    result = validate(read(path))
    assert not result.valid
    assert result.level == expected_level, result.issues
    assert {i.rule for i in result.issues} == {expected_rule}, result.issues


def test_levels_after_the_failing_one_are_not_checked():
    result = validate(read(FIXTURES / "invalid" / "L1__maximum__projectile_too_fast.json"))
    assert result.levels == {"L0": True, "L1": False, "L2": None}


def test_schema_error_points_into_the_meant_variant():
    # not "... is not valid under any of the given schemas" at the action list
    result = validate(read(FIXTURES / "invalid" / "L1__required__effect_without_target.json"))
    assert [(i.path, i.message) for i in result.issues] == \
        [("$.triggers[0].actions[0]", "'target' is a required property")]


def test_semantic_error_reports_nested_path():
    result = validate(read(FIXTURES / "invalid" / "L2__required_filter__destroy_without_filter.json"))
    assert [i.path for i in result.issues] == \
        ["$.triggers[0].actions[0].spawn.spell.triggers[0].actions[2].target"]


def test_to_dict_is_json_ready():
    result = validate(read(FIXTURES / "invalid" / "L0__json_syntax__markdown_fence.json"))
    assert result.to_dict() == {
        "valid": False,
        "level": "L0",
        "levels": {"L0": False, "L1": None, "L2": None},
        "issues": [{"level": "L0", "rule": "json_syntax", "path": "$",
                    "message": "Expecting value (line 1, column 1)"}],
    }
