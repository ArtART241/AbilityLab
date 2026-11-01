import json

from harness.dsl.canonical import canonical


def test_canonical_ignores_key_order_and_number_spelling():
    a = json.loads('{"amount": 4, "effect": "heal", "duration": 2.0}')
    b = json.loads('{"effect": "heal", "duration": 2, "amount": 4.0}')
    assert canonical(a) == canonical(b)


def test_canonical_masked_keeps_structure_only():
    a = {"effect": "damage", "amount": 40, "element": "fire"}
    b = {"effect": "damage", "amount": 15, "element": "fire"}
    c = {"effect": "damage", "amount": 15, "element": "ice"}
    assert canonical(a) != canonical(b)
    assert canonical(a, mask_numbers=True) == canonical(b, mask_numbers=True)
    assert canonical(b, mask_numbers=True) != canonical(c, mask_numbers=True)
