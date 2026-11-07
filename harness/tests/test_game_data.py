import json

import pytest

from harness.dsl.salvage import salvage
from harness.dsl.validate import validate
from harness.export_game import stale_files
from harness.parity_export import PARITY_PATH, record


def test_game_data_is_up_to_date():
    # the game reads copies of the schema and prompt; run python -m harness.export_game
    assert stale_files() == []


def test_parity_file_matches_the_validator():
    # rewrite with python -m harness.parity_export after changing the rules, then rerun the C++ test
    records = [json.loads(line) for line in PARITY_PATH.read_text(encoding="utf-8").splitlines()]
    assert len(records) > 1000
    assert [r for r in records if r != record(r["text"])] == []


@pytest.mark.parametrize("text", ["NaN", "Infinity", "-Infinity", '{"a": NaN}'])
def test_nan_and_infinity_are_not_json(text):
    assert validate(text).level == "L0"
    assert not salvage(text).valid
