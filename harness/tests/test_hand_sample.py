"""The hand-rated sample (O18): stratified, blinded, castable only, repeatable."""

import json
from collections import Counter

from harness.checklist import CORPUS as CORPUS_DIR
from harness.hand_sample import castable, draw

MODELS = ["m1", "m2", "m3", "m4", "m5"]
MODES = ["free", "constrained"]


def fake_runs(tmp_path):
    descriptions = [json.loads(l) for l in (CORPUS_DIR / "descriptions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    e1 = tmp_path / "E1"
    e1.mkdir()
    for model in MODELS:
        for mode in MODES:
            run_id = f"E1__{model}__{mode}__t0.7"
            lines = []
            for d in descriptions:
                reference = (CORPUS_DIR / "references" / f"{d['id']}.json").read_text(encoding="utf-8")
                for rep, output in enumerate([reference, "{ not a spell", reference]):
                    lines.append(json.dumps({"run_id": run_id, "description_id": d["id"], "level": d["level"],
                                             "repetition": rep, "output": output}))
            (e1 / f"{run_id}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def test_stratified_20_per_level_2_per_cell_and_level(tmp_path):
    sample, key = draw(fake_runs(tmp_path), CORPUS_DIR / "descriptions.jsonl")
    assert len(sample) == 60
    assert Counter(k["level"] for k in key) == {1: 20, 2: 20, 3: 20}
    assert set(Counter((k["level"], k["model"], k["mode"]) for k in key).values()) == {2}
    assert [s["item"] for s in sample] == list(range(1, 61))


def test_only_castable_answers_and_different_descriptions_per_cell(tmp_path):
    _, key = draw(fake_runs(tmp_path), CORPUS_DIR / "descriptions.jsonl")
    assert all(k["repetition"] != 1 for k in key)  # repetition 1 is the broken one
    per_cell = Counter((k["level"], k["model"], k["mode"], k["description_id"]) for k in key)
    assert max(per_cell.values()) == 1


def test_the_rater_sees_nothing_about_model_mode_or_verdict(tmp_path):
    sample, _ = draw(fake_runs(tmp_path), CORPUS_DIR / "descriptions.jsonl")
    assert all(set(s) == {"item", "description", "program"} for s in sample)


def test_the_same_seed_draws_the_same_sample(tmp_path):
    runs = fake_runs(tmp_path)
    assert draw(runs, CORPUS_DIR / "descriptions.jsonl") == draw(runs, CORPUS_DIR / "descriptions.jsonl")
    assert draw(runs, CORPUS_DIR / "descriptions.jsonl", seed=1) != draw(runs, CORPUS_DIR / "descriptions.jsonl")


def test_castable_repairs_like_the_game():
    reference = (CORPUS_DIR / "references" / "c1_lift.json").read_text(encoding="utf-8")
    assert castable(reference)[1] == "correct"
    assert castable("```json\n" + reference + "\n```")[1] == "repaired"
    assert castable("no spell here") == (None, None)
