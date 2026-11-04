import json
from pathlib import Path

import pytest

from harness.dsl.salvage import CLAMPED, DROPPED_EMPTY, DROPPED_KEY, EXTRACTED, salvage
from harness.run import evaluate

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))

# Invalid fixtures that salvage can repair, by the repair it needs; all others must fizzle.
REPAIRABLE = {
    "L0__json_syntax__markdown_fence": EXTRACTED,
    "L0__json_syntax__prose_before_json": EXTRACTED,
    "L1__additionalProperties__extra_key": DROPPED_KEY,
    "L1__maximum__projectile_too_fast": CLAMPED,
    "L2__empty_object__empty_offset": DROPPED_EMPTY,
}
INVALID = sorted((FIXTURES / "invalid").glob("*.json"))


def load(name: str) -> dict:
    return json.loads((FIXTURES / "valid" / f"{name}.json").read_text(encoding="utf-8"))


def kinds(result) -> list[str]:
    return [r.kind for r in result.repairs]


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_programs_need_no_repair(path):
    result = salvage(path.read_text(encoding="utf-8"))
    assert result.valid and not result.repairs
    assert result.program == json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_fixtures_are_repaired_or_fizzle_as_declared(path):
    result = salvage(path.read_text(encoding="utf-8"))
    if path.stem in REPAIRABLE:
        assert result.valid, result.issues
        assert REPAIRABLE[path.stem] in kinds(result)
    else:
        assert not result.valid


def test_text_around_the_object_is_removed():
    text = json.dumps(load("glacius"))
    result = salvage(f"Sure! Here is your spell:\n{text}\nHope that helps.")
    assert result.valid and kinds(result) == [EXTRACTED]


def test_a_stray_closing_brace_after_the_object_is_removed():
    # seen in the first run: "Extra data" on dev_torch
    result = salvage(json.dumps(load("glacius")) + "}")
    assert result.valid and kinds(result) == [EXTRACTED]


def test_numbers_are_clamped_to_their_range_on_both_ends():
    program = load("glacius")
    program["body"]["speed"] = 500
    program["triggers"][0]["actions"][0]["duration"] = 0.01
    result = salvage(json.dumps(program))
    assert result.valid
    assert result.program["body"]["speed"] == 80
    assert result.program["triggers"][0]["actions"][0]["duration"] == 0.5
    assert kinds(result) == [CLAMPED, CLAMPED]


def test_numbers_in_nested_spells_are_clamped():
    program = load("bombarda")
    nested = program["triggers"][0]["actions"][0]["spawn"]["spell"]
    nested["triggers"][0]["actions"][0]["amount"] = 900
    result = salvage(json.dumps(program))
    assert result.valid
    assert result.repairs[0].path == "$.triggers[0].actions[0].spawn.spell.triggers[0].actions[0].amount"


def test_unknown_keys_are_dropped_at_every_depth_and_logged():
    program = load("glacius")
    program["mana_cost"] = 20
    program["body"]["motion_details"] = {"x": 1}
    program["triggers"][0]["actions"][0]["repeat"] = 3
    result = salvage(json.dumps(program))
    assert result.valid
    assert {r.path for r in result.repairs} == {"$.mana_cost", "$.body.motion_details", "$.triggers[0].actions[0].repeat"}


def test_empty_optional_list_is_dropped_but_empty_required_list_fizzles():
    program = load("protego")
    program["triggers"] = []
    assert salvage(json.dumps(program)).valid

    program = load("glacius")
    program["triggers"][0]["actions"] = []
    assert not salvage(json.dumps(program)).valid


def test_salvage_does_not_invent_what_is_missing():
    program = load("lumos")
    del program["body"]["lifetime"]  # required, no default
    assert not salvage(json.dumps(program)).valid


@pytest.mark.parametrize("change", [
    lambda p: p["triggers"][0]["actions"].__setitem__(0, {"effect": {"damage": {"amount": 10}}}),
    lambda p: p["body"].__setitem__("motion", "seek"),
    lambda p: p["style"].__setitem__("element", "earth"),
    lambda p: p["body"].__setitem__("type", "beam"),
])
def test_wrong_structure_and_unknown_words_are_not_guessed_at(change):
    # the typical free decoding failures from the first run
    program = load("glacius")
    change(program)
    result = salvage(json.dumps(program))
    assert not result.valid and result.issues


def test_semantic_errors_fizzle():
    program = load("glacius")
    program["triggers"][0]["actions"][0]["target"] = {"select": "occupants"}
    result = salvage(json.dumps(program))
    assert not result.valid
    assert result.issues[0].level == "L2"


def test_broken_json_fizzles():
    for text in ["", "no json at all", '{"name": "cut off', '{"name": "x",}']:
        result = salvage(text)
        assert not result.valid and result.program is None


def test_salvage_is_deterministic():
    program = load("glacius")
    program["body"]["speed"] = 500
    text = json.dumps(program)
    assert salvage(text).to_dict() == salvage(text).to_dict()


def test_evaluate_logs_l3_independent_of_the_fence_policy():
    fenced = "```json\n" + json.dumps(load("glacius")) + "\n```"
    rejected, stripped = evaluate(fenced, "reject"), evaluate(fenced, "strip")
    assert rejected["validity"]["levels"] == {"L0": False, "L1": None, "L2": None, "L3": True}
    assert stripped["validity"]["levels"] == {"L0": True, "L1": True, "L2": True, "L3": True}
    assert rejected["salvage"]["canonical"] == stripped["salvage"]["canonical"]
    assert rejected["canonical"] is None


def test_a_fizzle_has_no_canonical_form():
    record = evaluate("not json", "reject")
    assert record["salvage"]["valid"] is False and record["salvage"]["canonical"] is None
