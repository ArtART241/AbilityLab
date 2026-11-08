import json
from pathlib import Path

import pytest

from harness.dsl.salvage import DROPPED_EMPTY, DROPPED_KEY, EXTRACTED, salvage
from harness.run import evaluate

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))

# Invalid fixtures that salvage can repair, by the repair it needs; all others must fizzle.
REPAIRABLE = {
    "L0__json_syntax__markdown_fence": EXTRACTED,
    "L0__json_syntax__prose_before_json": EXTRACTED,
    "L1__additionalProperties__extra_key": DROPPED_KEY,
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


def test_numbers_out_of_range_are_capped_by_validation_not_repaired():
    # since v0.3 every validation caps numbers (decision 6), so salvage has nothing to do there
    program = load("glacius")
    program["body"]["speed"] = 500
    result = salvage(json.dumps(program))
    assert result.valid and not result.repairs
    assert result.program["body"]["speed"] == 80


def test_unknown_keys_are_dropped_at_every_depth_and_logged():
    program = load("spark_trap")
    program["mana_cost"] = 20
    program["body"]["trail"] = {"x": 1}
    program["body"]["on_hit"][0]["spawn"]["on_enter"]["do"][0]["spawn"]["power"] = 3
    result = salvage(json.dumps(program))
    assert result.valid
    assert {r.path for r in result.repairs} == {
        "$.mana_cost", "$.body.trail", "$.body.on_hit[0].spawn.on_enter.do[0].spawn.power"}


def test_the_old_damage_element_is_dropped():
    # v0.2 had damage.element; models kept writing it (38 times in the dev runs)
    program = load("glacius")
    program["body"]["on_hit"] = [{"effect": "damage", "target": {"select": "subject"}, "amount": 10, "element": "ice"}]
    result = salvage(json.dumps(program))
    assert result.valid and kinds(result) == [DROPPED_KEY]


def test_an_event_the_body_doesnt_have_is_not_dropped():
    # dropping it would silently remove what the spell does (DECISION in salvage.py)
    result = salvage((FIXTURES / "invalid" / "L1__additionalProperties__hit_on_barrier.json").read_text(encoding="utf-8"))
    assert not result.valid and not result.repairs


def test_empty_optional_parts_are_dropped_but_an_empty_action_list_fizzles():
    program = load("protego")
    program["body"]["at"]["offset"] = {}
    result = salvage(json.dumps(program))
    assert result.valid and kinds(result) == [DROPPED_EMPTY]

    program = load("glacius")
    program["body"]["on_hit"] = []  # optional, so it's dropped; then the projectile does nothing
    result = salvage(json.dumps(program))
    assert not result.valid and result.issues[0].rule == "no_effect"

    program = load("accio")
    program["body"]["on_hit"] = []  # required on a ray
    assert not salvage(json.dumps(program)).valid


def test_salvage_does_not_invent_what_is_missing():
    program = load("lumos")
    del program["body"]["lifetime"]  # required, no default
    assert not salvage(json.dumps(program)).valid


@pytest.mark.parametrize("change", [
    lambda p: p["body"]["on_hit"].__setitem__(0, {"effect": {"damage": {"amount": 10}}}),
    lambda p: p["body"].__setitem__("motion", "seek"),
    lambda p: p["style"].__setitem__("element", "shadow"),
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
    del program["body"]["on_hit"]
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
