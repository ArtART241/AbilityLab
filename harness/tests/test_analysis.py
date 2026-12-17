"""The analysis on small made-up runs: what counts as correct, castable and fitting (O14, O15), identity
among castable answers (O16), and the pairing of the hypotheses."""

import json

import pytest

from harness import analysis
from harness.checklist import CORPUS

REF = {p.stem: p.read_text(encoding="utf-8") for p in (CORPUS / "references").glob("*.json")}
LEVEL = {d["id"]: d["level"] for d in map(json.loads, (CORPUS / "descriptions.jsonl").read_text(encoding="utf-8").splitlines()) if d}


def record(exp, model, mode, temp, desc, rep, output, seconds=1.0):
    return {"run_id": f"{exp}__{model}__{mode}__t{temp:g}", "mode": mode, "sampling": {"temperature": temp},
            "thinking": False, "description_id": desc, "level": LEVEL[desc], "repetition": rep, "output": output,
            "total_s": seconds, "ttft_s": 0.1, "tokens_per_s": 50.0, "output_tokens": 60, "finish_reason": "stop"}


def write_runs(tmp_path, records):
    for r in records:
        exp = r["run_id"].split("__")[0]
        (tmp_path / exp).mkdir(exist_ok=True)
        with (tmp_path / exp / f"{r['run_id']}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(r) + "\n")
    return tmp_path


def lift_pushing_down():
    p = json.loads(REF["c1_lift"])
    p["body"]["on_hit"] = [{"effect": "impulse", "target": {"select": "subject"}, "direction": "down", "strength": 5}]
    return json.dumps(p)


def test_correct_castable_and_fits(tmp_path):
    fenced = "```json\n" + REF["c1_lift"] + "\n```"
    runs = write_runs(tmp_path, [
        record("E1", "m", "free", 0.7, "c1_lift", 0, REF["c1_lift"]),
        record("E1", "m", "free", 0.7, "c1_lift", 1, fenced),
        record("E1", "m", "free", 0.7, "c1_lift", 2, "{ broken"),
        record("E1", "m", "free", 0.7, "c1_lift", 3, lift_pushing_down()),
    ])
    a = {x.repetition: x for x in analysis.load_answers(runs)}
    assert (a[0].correct, a[0].kind, a[0].fits) == (True, "correct", True)
    assert (a[1].correct, a[1].strip_valid, a[1].kind, a[1].fits) == (False, True, "repaired", True)
    assert (a[2].castable, a[2].fits, a[2].share) == (False, False, 0.0)
    assert (a[3].correct, a[3].fits) == (True, False)
    assert a[0].ted_reference == 0.0 and a[3].ted_reference > 0


def test_identity_among_castable_answers_with_its_basis(tmp_path):
    outputs = [REF["c1_lift"], REF["c1_lift"]] + ["{ broken"] * 8
    runs = write_runs(tmp_path, [record("E1", "m", "constrained", 0.7, "c1_lift", i, o) for i, o in enumerate(outputs)])
    answers = analysis.load_answers(runs)
    assert analysis.identity(answers) == (2, 2)
    s = analysis.summarize(answers)
    assert s["identity"] == 1.0 and s["identity_descriptions"] == 1
    assert s["per_description"]["c1_lift"] == {"identity": (2, 2), "castable": 2, "n": 10}
    assert analysis.identity(answers[2:]) is None  # fewer than 2 castable: no identity rate


def test_identical_answers_are_similar_not_missing(tmp_path):
    outputs = [REF["c1_lift"]] * 3
    runs = write_runs(tmp_path, [record("E1", "m", "constrained", 0.7, "c1_lift", i, o) for i, o in enumerate(outputs)])
    answers = analysis.load_answers(runs)
    assert analysis.pairwise_mean(answers, "jaccard") == 1.0
    assert analysis.pairwise_mean(answers, "ted") == 0.0


def test_h2_uses_only_pairs_where_both_answers_are_correct(tmp_path):
    records = []
    for rep in range(10):
        # free: half don't parse, the other half fit; constrained: all correct, all fit
        records.append(record("E1", "m", "free", 0.7, "c1_lift", rep, REF["c1_lift"] if rep % 2 else "{ broken"))
        records.append(record("E1", "m", "constrained", 0.7, "c1_lift", rep, REF["c1_lift"]))
    h = analysis.hypotheses(analysis.load_answers(write_runs(tmp_path, records)))
    assert h["H1 m"]["only_constrained"] == 5 and h["H1 m"]["only_free"] == 0
    assert h["H2 m"]["pairs"] == 5 and h["H2 m"]["difference"] == 0.0 and h["H2 m"]["holds"]


def test_h3_pairs_the_two_gemma_4_models_by_description_and_seed(tmp_path):
    records = []
    for rep in range(10):
        records.append(record("E1", analysis.SMALL, "constrained", 0.7, "c1_lift", rep, lift_pushing_down(), seconds=1.0))
        records.append(record("E1", analysis.LARGE, "constrained", 0.7, "c1_lift", rep, REF["c1_lift"], seconds=2.0 + rep / 10))
    h = analysis.hypotheses(analysis.load_answers(write_runs(tmp_path, records)))
    assert h["H3 fit"]["only_large"] == 10 and h["H3 fit"]["direction_ok"]
    assert h["H3 time"]["direction_ok"] and h["H3 time"]["p"] < 0.05


def test_report_renders(tmp_path):
    runs = write_runs(tmp_path, [record("E1", "m", mode, 0.7, "c1_lift", rep, REF["c1_lift"])
                                 for mode in ("free", "constrained") for rep in range(3)])
    result = analysis.analyse(analysis.load_answers(runs))
    text = analysis.report(result)
    assert "## Hypotheses" in text and "H1 m" in text


def test_where_the_grammar_steps_in_and_creativity(tmp_path):
    records = []
    for rep in range(4):
        free = "{ broken" if rep < 2 else REF["c1_lift"]
        records.append(record("E1", "m", "free", 0.7, "c1_lift", rep, free))
        records.append(record("E1", "m", "constrained", 0.7, "c1_lift", rep, REF["c1_lift"] if rep % 2 else lift_pushing_down()))
    answers = analysis.load_answers(write_runs(tmp_path, records))
    steps = analysis.grammar_steps_in(answers)["m"]
    assert steps["pairs"] == 2 and steps["free_fits_after_repair"] == 0.0 and steps["constrained_fits"] == 0.5
    c = analysis.creativity(answers)["m"]
    assert c["descriptions"] == 1
    assert c["free"]["distinct_per_description"] == 1 and c["constrained"]["distinct_per_description"] == 2
    assert c["constrained_forms_also_free"] == 0.5 and c["free_forms_also_constrained"] == 1.0


def test_t4_compares_e1_constrained_with_both_hosted_models_together(tmp_path):
    records = []
    for rep in range(10):
        # hosted: one fits always, the other half the time; together 75 %, so the bar is 60 %
        records.append(record("E4", "gpt-6.2-sol", "free", 0.7, "c1_lift", rep, REF["c1_lift"]))
        records.append(record("E4", "gemini-4-neon", "free", 0.7, "c1_lift", rep, REF["c1_lift"] if rep % 2 else lift_pushing_down()))
        # local: fits 7 of 10 (meets 60 %, not 80 % of the better one), the other 5 of 10
        records.append(record("E1", "good", "constrained", 0.7, "c1_lift", rep, REF["c1_lift"] if rep < 7 else lift_pushing_down()))
        records.append(record("E1", "weak", "constrained", 0.7, "c1_lift", rep, REF["c1_lift"] if rep < 5 else lift_pushing_down()))
    th = analysis.thresholds(analysis.load_answers(write_runs(tmp_path, records)))
    h = th["hosted"][1]
    assert h["models"] == {"GPT-6.2 Sol": 1.0, "Gemini 4 Neon": 0.5} and h["fit"] == 0.75
    assert h["bar"] == pytest.approx(0.6) and h["bar_best"] == pytest.approx(0.8)
    good, weak = th["T4"]["good level 1"], th["T4"]["weak level 1"]
    assert good["T4_met"] and not good["T4_met_best"] and good["share_of_hosted"] == pytest.approx(0.7 / 0.75)
    assert not weak["T4_met"]
    assert "T4 needs" not in th["pending"]
    assert "**T4**" in analysis.report(analysis.analyse(analysis.load_answers(tmp_path)))


def test_a_fit_exactly_on_the_t4_bar_meets_it(tmp_path):
    # hosted 9 of 10 (bar 72 %), local 18 of 25 = 72 %: in floats 0.8 * 0.9 is a hair above 0.72
    records = [record("E4", "gpt-6.2-sol", "free", 0.7, "c1_lift", rep, REF["c1_lift"] if rep < 9 else lift_pushing_down())
               for rep in range(10)]
    records += [record("E1", "m", "constrained", 0.7, "c1_lift", rep, REF["c1_lift"] if rep < 18 else lift_pushing_down())
                for rep in range(25)]
    assert analysis.thresholds(analysis.load_answers(write_runs(tmp_path, records)))["T4"]["m level 1"]["T4_met"]


def test_without_hosted_models_t4_stays_open(tmp_path):
    runs = write_runs(tmp_path, [record("E1", "m", "constrained", 0.7, "c1_lift", 0, REF["c1_lift"])])
    th = analysis.thresholds(analysis.load_answers(runs))
    assert th["T4"] == {} and "T4 needs the hosted models" in th["pending"]


def test_failure_counts_take_every_l1_issue_not_only_the_validators(tmp_path):
    # a ray with two effects the language doesn't have: the validator reports one, the analysis counts both
    program = json.loads(REF["c1_green_laser"])
    program["body"]["on_hit"] = [{"effect": "explode", "target": {"select": "subject"}},
                                 {"effect": "zap", "target": {"select": "subject"}}]
    runs = write_runs(tmp_path, [record("E1", "m", "free", 0.7, "c1_green_laser", 0, json.dumps(program))])
    a = analysis.load_answers(runs)[0]
    assert a.failed_level == "L1" and a.issues == ("unknown_variant", "unknown_variant")
    assert analysis.summarize([a])["issues"] == {"unknown_variant": 2}
