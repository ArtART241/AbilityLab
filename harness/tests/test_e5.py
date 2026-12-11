from collections import Counter

from harness import e5


def corpus():
    import json
    return [json.loads(line) for line in e5.CORPUS.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_draw_is_fixed_and_mixes_the_levels():
    chosen = e5.draw(corpus())
    assert Counter(d["level"] for d in chosen) == {1: 3, 2: 3, 3: 4}
    assert [d["id"] for d in chosen] == [d["id"] for d in e5.draw(corpus())]


def test_the_file_the_game_reads_matches_the_draw():
    rows = [line.split("\t") for line in e5.OUT.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    by_id = {d["id"]: d for d in corpus()}
    assert [r[0] for r in rows] == [d["id"] for d in e5.draw(corpus())]
    for spell_id, level, text in rows:
        assert int(level) == by_id[spell_id]["level"]
        assert text == by_id[spell_id]["description"]  # the same words E1 sent, so seeds are comparable
