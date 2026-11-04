import copy
import json
import random
from pathlib import Path

import pytest

from harness.dsl.canonical import canonical, canonical_form
from harness.dsl.validate import validate_program

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "valid"
VALID = sorted(FIXTURES.glob("*.json"))


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def shuffled(value, rng: random.Random):
    """Same program with shuffled keys and lists; `actions` keep their order."""
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        return {k: (value[k] if k == "actions" else shuffled(value[k], rng)) for k in keys}
    if isinstance(value, list):
        items = [shuffled(v, rng) for v in value]
        rng.shuffle(items)
        return items
    return value


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_canonical_is_deterministic_and_idempotent(path):
    program = json.loads(path.read_text(encoding="utf-8"))
    first = canonical(program)
    assert first == canonical(copy.deepcopy(program))
    assert first == canonical(json.loads(first))


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_canonical_ignores_key_and_list_order(path):
    program = json.loads(path.read_text(encoding="utf-8"))
    for seed in range(5):
        assert canonical(shuffled(program, random.Random(seed))) == canonical(program)


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_canonical_form_stays_valid(path):
    # filling in defaults must not produce something the validator rejects
    result = validate_program(canonical_form(json.loads(path.read_text(encoding="utf-8"))))
    assert result.valid, result.issues


def test_action_order_counts():
    program = load("bombarda")
    actions = program["triggers"][0]["actions"][0]["spawn"]["spell"]["triggers"][0]["actions"]
    swapped = copy.deepcopy(program)
    swapped["triggers"][0]["actions"][0]["spawn"]["spell"]["triggers"][0]["actions"] = list(reversed(actions))
    assert canonical(swapped) != canonical(program)


def test_number_spelling_and_rounding():
    a, b = load("glacius"), load("glacius")
    a["body"]["speed"] = 35
    b["body"]["speed"] = 35.0000000000000000  # the long spellings from CAVEATS C-11
    assert canonical(a) == canonical(b)
    b["body"]["speed"] = 35.001
    assert canonical(a) == canonical(b)
    b["body"]["speed"] = 35.01
    assert canonical(a) != canonical(b)


def test_left_out_defaults_equal_written_out_ones():
    a, b = load("glacius"), load("glacius")
    a["body"].update({"direction": "view", "gravity": 0, "count": 1, "max_range": 100, "motion": {"kind": "straight"}})
    assert canonical(a) == canonical(b)


def test_empty_optional_objects_equal_their_written_out_defaults():
    a, b = load("glacius"), load("glacius")
    a["body"]["modifiers"] = {"bounce": 0, "pierce": 0, "stick_on_impact": False, "aim_assist": "none"}
    a["body"]["at"]["offset"] = {"forward": 0, "up": 0}
    a["triggers"][0]["actions"][0]["target"]["filter"] = {"exclude_caster": False}
    assert canonical(a) == canonical(b)


def test_damage_element_defaults_to_style():
    a, b = load("bombarda"), load("bombarda")
    effect = a["triggers"][0]["actions"][0]["spawn"]["spell"]["triggers"][0]["actions"][0]
    assert "element" not in effect
    effect["element"] = "fire"
    assert canonical(a) == canonical(b)


def test_masked_keeps_structure_only():
    a, b, c = load("glacius"), load("glacius"), load("glacius")
    b["body"]["speed"] = 20
    c["triggers"][0]["actions"][0]["state"] = "burning"
    assert canonical(a) != canonical(b)
    assert canonical(a, mask_numbers=True) == canonical(b, mask_numbers=True)
    assert canonical(a, mask_numbers=True) != canonical(c, mask_numbers=True)


def test_strip_presentation_ignores_name_and_looks_at_every_depth():
    a, b = load("bombarda"), load("bombarda")
    b["name"] = "Boom"
    b["style"]["color"] = "#000000"
    b["triggers"][0]["actions"][0]["spawn"]["spell"]["name"] = "Bigger Boom"
    b["triggers"][0]["actions"][0]["spawn"]["spell"]["style"]["vfx"] = "glow"
    assert canonical(a) != canonical(b)
    assert canonical(a, strip_presentation=True) == canonical(b, strip_presentation=True)

    b["style"]["element"] = "ice"  # the element affects gameplay, so it still counts
    assert canonical(a, strip_presentation=True) != canonical(b, strip_presentation=True)
