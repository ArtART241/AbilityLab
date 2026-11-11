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
    """Same program with shuffled keys and lists; action lists keep their order."""
    if isinstance(value, dict):
        keys = list(value)
        rng.shuffle(keys)
        return {k: (value[k] if k == "do" or k.startswith("on_") and isinstance(value[k], list)
                    else shuffled(value[k], rng)) for k in keys}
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
    # normalising must not produce something the validator rejects
    result = validate_program(canonical_form(json.loads(path.read_text(encoding="utf-8"))))
    assert result.valid, result.issues


def test_action_order_counts():
    program = load("bombarda")
    swapped = copy.deepcopy(program)
    swapped["body"]["on_hit"] = list(reversed(program["body"]["on_hit"]))
    assert canonical(swapped) != canonical(program)


def test_action_order_counts_in_do_lists_too():
    program = load("black_hole")
    zone = program["body"]["on_stop"]["do"][0]["spawn"]
    swapped = copy.deepcopy(program)
    swapped["body"]["on_stop"]["do"][0]["spawn"]["on_expire"] = list(reversed(zone["on_expire"]))
    assert canonical(swapped) != canonical(program)


def test_other_lists_dont_count_their_order():
    a, b = load("protego"), load("protego")
    b["body"]["blocks"] = list(reversed(a["body"]["blocks"]))
    assert canonical(a) == canonical(b)


def test_number_spelling_and_rounding():
    a, b = load("glacius"), load("glacius")
    a["body"]["speed"] = 35
    b["body"]["speed"] = 35.0000000000000000  # the long spellings from CAVEATS C-11
    assert canonical(a) == canonical(b)
    b["body"]["speed"] = 35.001
    assert canonical(a) == canonical(b)
    b["body"]["speed"] = 35.01
    assert canonical(a) != canonical(b)


def test_empty_objects_equal_left_out_ones():
    a, b = load("glacius"), load("glacius")
    a["body"]["at"]["offset"] = {}
    a["body"]["on_hit"][0]["target"]["filter"] = {}
    assert canonical(a) == canonical(b)


def test_masked_keeps_structure_only():
    a, b, c = load("glacius"), load("glacius"), load("glacius")
    b["body"]["speed"] = 20
    c["body"]["on_hit"][0]["state"] = "burning"
    assert canonical(a) != canonical(b)
    assert canonical(a, mask_numbers=True) == canonical(b, mask_numbers=True)
    assert canonical(a, mask_numbers=True) != canonical(c, mask_numbers=True)


def test_strip_presentation_ignores_name_color_vfx_and_looks_at_every_depth():
    a, b = load("frost_sentinel"), load("frost_sentinel")
    b["name"] = "Ice Guard"
    b["style"]["color"] = "#000000"
    b["style"]["vfx"] = "smoke"
    bolt = b["body"]["on_every"]["do"][0]["spawn"]
    bolt["look"] = "shard"
    bolt["on_hit"][1]["spawn"]["look"] = "cloud"
    assert canonical(a) != canonical(b)
    assert canonical(a, strip_presentation=True) == canonical(b, strip_presentation=True)

    b["style"]["element"] = "fire"  # the element affects gameplay, so it still counts
    assert canonical(a, strip_presentation=True) != canonical(b, strip_presentation=True)


def test_direction_forward_means_no_direction():
    # v0.3.1: `forward` is the default written out, so it counts as the same program
    program = load("bombarda")
    written = copy.deepcopy(program)
    written["body"]["direction"] = "forward"
    assert validate_program(written).valid
    assert canonical(written) == canonical(program)
    upward = copy.deepcopy(program)
    upward["body"]["direction"] = "up"
    assert canonical(upward) != canonical(program)


def test_follows_anchor_counts_only_where_the_engine_follows():
    # v0.3.1: a body at aim_point, this or nearest stays where it appeared, flag or not
    wall = load("ice_wall")
    assert wall["body"]["at"]["anchor"] == "aim_point"
    flagged = copy.deepcopy(wall)
    flagged["body"]["follows_anchor"] = True
    assert validate_program(flagged).valid
    assert canonical(flagged) == canonical(wall)
    shield = load("protego")
    assert shield["body"]["at"]["anchor"] == "caster" and shield["body"]["follows_anchor"] is True
    still = copy.deepcopy(shield)
    del still["body"]["follows_anchor"]
    assert canonical(still) != canonical(shield)
