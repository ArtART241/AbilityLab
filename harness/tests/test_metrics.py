import json
from pathlib import Path

from harness.dsl.metrics import (
    exact_match,
    identity_rate,
    jaccard,
    normalized_tree_edit_distance,
    tree_edit_distance,
    vocabulary_terms,
)

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "valid"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_exact_match_counts_real_differences_only():
    a, b = load("glacius"), load("glacius")
    b["body"]["at"]["offset"] = {}  # means the same as left out
    assert exact_match(a, b)
    b["body"]["speed"] = 20
    assert not exact_match(a, b)
    assert exact_match(a, b, mask_numbers=True)


def test_identity_rate_is_the_share_of_the_most_frequent_form():
    a, other = load("glacius"), load("depulso")
    assert identity_rate([a, a, a, other]) == 0.75
    assert identity_rate([a, a]) == 1.0
    assert identity_rate([]) == 0.0


def test_identical_programs_have_distance_zero():
    a = load("bombarda")
    assert tree_edit_distance(a, a) == 0
    assert normalized_tree_edit_distance(a, a) == 0.0


def test_changing_one_value_costs_one_edit():
    a, b = load("glacius"), load("glacius")
    b["body"]["speed"] = 20
    assert tree_edit_distance(a, b) == 1


def test_masking_ignores_changed_numbers():
    a, b = load("glacius"), load("glacius")
    b["body"]["speed"] = 20
    assert tree_edit_distance(a, b, mask_numbers=True) == 0


def test_normalized_distance_stays_between_zero_and_one_and_grows_with_difference():
    a, near, far = load("glacius"), load("glacius"), load("black_hole")
    near["body"]["speed"] = 20
    near_distance = normalized_tree_edit_distance(a, near)
    far_distance = normalized_tree_edit_distance(a, far)
    assert 0.0 < near_distance < far_distance <= 1.0


def test_distance_is_symmetric():
    a, b = load("glacius"), load("bombarda")
    assert tree_edit_distance(a, b) == tree_edit_distance(b, a)


def test_vocabulary_terms_cover_nested_spells_and_skip_free_text():
    terms = vocabulary_terms(load("spark_trap"))
    assert {"type=projectile", "type=zone", "effect=damage", "on_hit", "on_enter", "spawn", "tags=Enemy"} <= terms
    assert not any("Spark Trap" in term or term.startswith("color=") for term in terms)


def test_jaccard_of_identical_programs_is_one():
    assert jaccard(load("glacius"), load("glacius")) == 1.0


def test_jaccard_falls_with_fewer_shared_words():
    glacius = load("glacius")
    assert jaccard(glacius, load("arresto_momentum")) > jaccard(glacius, load("protego"))
