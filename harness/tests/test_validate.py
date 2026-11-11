import json
from pathlib import Path

import pytest

from harness.dsl.validate import validate, validate_program

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))
INVALID = sorted((FIXTURES / "invalid").glob("*.json"))


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load(name: str) -> dict:
    return json.loads(read(FIXTURES / "valid" / f"{name}.json"))


def test_fixtures_exist():
    assert VALID and INVALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixtures_pass_every_level_without_capping(path):
    result = validate(read(path))
    assert result.valid, result.issues
    assert result.levels == {"L0": True, "L1": True, "L2": True}
    assert result.capped == ()


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_fixtures_fail_with_expected_level_and_rule(path):
    # file names: "<level>__<rule>__<case>.json"; each fixture contains exactly one mistake
    expected_level, expected_rule, _ = path.stem.split("__")
    result = validate(read(path))
    assert not result.valid
    assert result.level == expected_level, result.issues
    assert {i.rule for i in result.issues} == {expected_rule}, result.issues


def test_levels_after_the_failing_one_are_not_checked():
    result = validate(read(FIXTURES / "invalid" / "L1__enum__unknown_state.json"))
    assert result.levels == {"L0": True, "L1": False, "L2": None}


def test_schema_error_points_into_the_meant_variant():
    # not "... is not valid under any of the given schemas" at the action list
    result = validate(read(FIXTURES / "invalid" / "L1__required__effect_without_target.json"))
    assert [(i.path, i.message) for i in result.issues] == [("$.body.on_hit[0]", "'target' is a required property")]


def test_a_target_that_doesnt_exist_here_names_the_ones_that_do():
    # v0.2's most common failure when played by hand (C-37) is now an L1 error with a helpful message
    result = validate(read(FIXTURES / "invalid" / "L1__unknown_variant__occupants_on_projectile.json"))
    assert [i.path for i in result.issues] == ["$.body.on_hit[0].target.select"]
    assert "'subject', 'area', 'nearest', 'caster'" in result.issues[0].message


def test_placement_at_nearest_is_told_apart_from_a_fixed_anchor():
    program = load("glacius")
    program["body"]["at"] = {"anchor": "nearest", "filter": {"tags": ["Enemy"]}}
    result = validate_program(program)
    assert [(i.rule, i.path) for i in result.issues] == [("required", "$.body.at")]


def test_spawn_in_a_self_body_is_not_called_too_deep():
    program = {"name": "x", "style": {"element": "neutral"},
               "body": {"type": "self", "on_start": [{"spawn": {"type": "orb", "at": {"anchor": "caster"}, "lifetime": 1}}]}}
    result = validate_program(program)
    assert [i.rule for i in result.issues] == ["unknown_variant"]


# --- capping (decision 6) --------------------------------------------------------------

def test_numbers_out_of_range_are_capped_and_reported():
    program = load("glacius")
    program["body"]["speed"] = 500
    program["body"]["on_hit"][0]["duration"] = 0.01
    result = validate_program(program)
    assert result.valid
    assert result.program["body"]["speed"] == 80
    assert result.program["body"]["on_hit"][0]["duration"] == 0.5
    assert [(c.path, c.original, c.capped) for c in result.capped] == [
        ("$.body.speed", 500, 80), ("$.body.on_hit[0].duration", 0.01, 0.5)]
    assert program["body"]["speed"] == 500  # the input stays as it was


def test_capping_follows_the_field_a_number_is_in():
    # the same key, different limits: a state lasts at most 30 s, so does modify_property, but from 1 s
    program = load("glacius")
    program["body"]["on_hit"] = [
        {"effect": "apply_state", "target": {"select": "subject"}, "state": "frozen", "duration": 0.6},
        {"effect": "modify_property", "target": {"select": "subject"}, "property": "speed", "factor": 9, "duration": 0.6},
    ]
    result = validate_program(program)
    assert result.valid
    assert [(c.path, c.capped) for c in result.capped] == [
        ("$.body.on_hit[1].factor", 4), ("$.body.on_hit[1].duration", 1)]


def test_numbers_in_spawned_bodies_are_capped():
    program = load("spark_trap")
    zone = program["body"]["on_hit"][0]["spawn"]
    zone["on_enter"]["do"][0]["spawn"]["speed"] = 900
    result = validate_program(program)
    assert result.valid
    assert [c.path for c in result.capped] == ["$.body.on_hit[0].spawn.on_enter.do[0].spawn.speed"]


def test_capping_doesnt_save_a_wrong_structure():
    program = load("glacius")
    program["body"]["speed"] = 500
    program["body"]["on_hit"][0]["state"] = "shocked"
    result = validate_program(program)
    assert result.level == "L1"
    assert [i.rule for i in result.issues] == ["enum"]
    assert len(result.capped) == 1


def test_to_dict_is_json_ready():
    result = validate(read(FIXTURES / "invalid" / "L0__json_syntax__markdown_fence.json"))
    assert result.to_dict() == {
        "valid": False,
        "level": "L0",
        "levels": {"L0": False, "L1": None, "L2": None},
        "issues": [{"level": "L0", "rule": "json_syntax", "path": "$",
                    "message": "Expecting value (line 1, column 1)"}],
        "capped": [],
        "bodies": None,
    }


def test_too_many_bodies_is_reported_not_rejected():
    # v0.3.1: the engine caps live bodies; the validator only says how many the spell could create
    text = (Path(__file__).resolve().parents[2] / "data" / "fixtures" / "valid" / "endless_sparks.json").read_text(encoding="utf-8")
    result = validate(text)
    assert result.valid, result.issues
    assert result.bodies == 61  # the orb, plus one spark every 0.5 s for 30 s
    assert result.to_dict()["bodies"] == 61
