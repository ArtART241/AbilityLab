"""The analysis of the experiment runs (experiments/plan.md, decisions.md O1-O18).

Reads experiments/runs/<experiment>/*.jsonl, scores every answer and writes experiments/results/:
    report.md        the tables and the hypotheses, for reading
    cells.csv        one row per cell (experiment, model, mode, temperature, thinking) and level
    hypotheses.json  every test with its raw and Holm-adjusted p-value
    summary.json     the main figures, for charts

Per answer (O14, O15): **correct** = valid by itself (no fence stripping, no repair); **castable** =
correct, else repaired by salvage, as the game does; **fits** = the castable program meets its
checklist (a fizzled answer doesn't fit). Identity (O16) is computed among the castable answers of a
description, with its basis and a Wilson interval. Intervals for rates also come from resampling the
30 descriptions (O17).

CLI:  python -m harness.analysis
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from harness import e5, stats
from harness.checklist import CORPUS, load_checklists, score
from apted import APTED

from harness.dsl.canonical import canonical, canonical_form
from harness.dsl.fence import STRIP, apply_policy
from harness.dsl.metrics import _Costs, _size, _to_tree, jaccard, normalized_tree_edit_distance
from harness.dsl.salvage import salvage
from harness.dsl.validate import validate
from harness.every_issue import every_l1_issue

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "experiments" / "runs"
RESULTS = ROOT / "experiments" / "results"
LEVELS = (1, 2, 3)

MODEL_NAMES = {
    "gemma-3-4b-it-Q4_K_M": "Gemma 3 4B",
    "gemma-4-E4B_q4_0-it": "Gemma 4 E4B",
    "gemma-4-12b-it-qat-q4_0": "Gemma 4 12B",
    "Qwen3.5-9B-Q4_K_M": "Qwen3.5 9B",
    "NVIDIA-Nemotron3-Nano-4B-Q4_K_M": "Nemotron 3 Nano 4B",
    "gpt-6.2-sol": "GPT-6.2 Sol",  # E4, hosted
    "gemini-4-neon": "Gemini 4 Neon",
}
SMALL, LARGE = "gemma-4-E4B_q4_0-it", "gemma-4-12b-it-qat-q4_0"  # H3


# --- one answer -------------------------------------------------------------------------

@dataclass
class Answer:
    experiment: str
    run_id: str
    model: str
    mode: str
    temperature: float
    thinking: bool
    description: str
    level: int
    repetition: int
    output: str
    correct: bool = False
    strip_valid: bool = False
    kind: str | None = None           # "correct", "repaired" or None (fizzled)
    program: dict | None = field(default=None, repr=False)
    fits: bool = False
    share: float = 0.0
    fits_v11: bool = False           # with the three widened rules (O20), a sensitivity line
    issues: tuple[str, ...] = ()      # every issue of the failing level (C-29); at L1 from every_issue.py
    failed_level: str | None = None
    capped: int = 0
    total_s: float = math.nan
    ttft_s: float = math.nan
    tokens_per_s: float = math.nan
    output_tokens: int = 0
    finish_reason: str = ""
    canon: str | None = None          # castable program, presentation stripped
    canon_masked: str | None = None   # ... and numbers masked
    ted_reference: float | None = None

    @property
    def castable(self) -> bool:
        return self.kind is not None

    @property
    def cell(self) -> tuple:
        return (self.experiment, self.model, self.mode, self.temperature, self.thinking)


def score_answer(record: dict, checklists: dict, references: dict, ted_cache: dict,
                 widened: dict | None = None) -> Answer:
    run_parts = record["run_id"].split("__")
    a = Answer(
        experiment=run_parts[0], run_id=record["run_id"], model=run_parts[1], mode=record["mode"],
        temperature=float(record["sampling"]["temperature"]), thinking=bool(record.get("thinking")),
        description=record["description_id"], level=int(record["level"]), repetition=int(record["repetition"]),
        output=record["output"], total_s=record.get("total_s") or math.nan, ttft_s=record.get("ttft_s") or math.nan,
        tokens_per_s=record.get("tokens_per_s") or math.nan, output_tokens=record.get("output_tokens") or 0,
        finish_reason=record.get("finish_reason") or "")
    strict = validate(a.output)
    a.correct = strict.valid
    # C-29: at L1 the validator keeps one issue per oneOf; count every one (every_issue.py, 17.12.)
    a.issues = tuple(i.rule for i in (every_l1_issue(strict.program) if strict.level == "L1" else strict.issues))
    a.failed_level = strict.level
    a.capped = len(strict.capped)
    a.strip_valid = validate(apply_policy(a.output, STRIP)[0]).valid
    if strict.valid:
        a.kind, a.program = "correct", strict.program
    else:
        repaired = salvage(a.output)
        if repaired.valid:
            a.kind, a.program = "repaired", repaired.program
    if a.program is not None:
        s = score(a.program, checklists[a.description])
        a.fits, a.share = s.fits, s.share
        a.fits_v11 = score(a.program, (widened or checklists)[a.description]).fits
        a.canon = canonical(a.program, strip_presentation=True)
        a.canon_masked = canonical(a.program, mask_numbers=True, strip_presentation=True)
        key = (a.description, a.canon_masked)
        if key not in ted_cache:
            ted_cache[key] = normalized_tree_edit_distance(a.program, references[a.description],
                                                           mask_numbers=True, strip_presentation=True)
        a.ted_reference = ted_cache[key]
    return a


def load_answers(runs: Path = RUNS, corpus: Path = CORPUS) -> list[Answer]:
    checklists = load_checklists(corpus / "checklists.jsonl")
    widened_path = corpus / "checklists-v1.1.jsonl"
    widened = load_checklists(widened_path) if widened_path.exists() else None
    references = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (corpus / "references").glob("*.json")}
    ted_cache: dict = {}
    answers = []
    for path in sorted(runs.glob("E*/*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                answers.append(score_answer(json.loads(line), checklists, references, ted_cache, widened))
    return answers


# --- consistency (O16) ------------------------------------------------------------------------

def identity(answers: list[Answer], masked: bool = False) -> tuple[int, int] | None:
    """(k, n): the most frequent castable form's count, and the number of castable answers; None if n < 2."""
    forms = [a.canon_masked if masked else a.canon for a in answers if a.castable]
    if len(forms) < 2:
        return None
    return Counter(forms).most_common(1)[0][1], len(forms)


_PAIR_CACHE: dict[tuple[str, str, str], float] = {}


_TREES: dict[str, tuple] = {}


def _tree(program: dict) -> tuple:
    """The program's tree (presentation stripped) and its size, built once per distinct program."""
    key = canonical(program, strip_presentation=True)
    if key not in _TREES:
        tree = _to_tree("spell", canonical_form(program, strip_presentation=True))
        _TREES[key] = (tree, _size(tree))
    return _TREES[key]


def _ted(p: dict, q: dict) -> float:
    """Normalized tree edit distance, as metrics.normalized_tree_edit_distance, with the trees cached."""
    (tp, sp), (tq, sq) = _tree(p), _tree(q)
    return APTED(tp, tq, _Costs()).compute_edit_distance() / max(sp, sq)


DISTANCES = {"ted": _ted, "jaccard": jaccard}
SAME_FORM = {"ted": 0.0, "jaccard": 1.0}  # the value for a pair of identical programs


def pairwise_mean(answers: list[Answer], distance: str) -> float | None:
    """Mean distance ("ted" or "jaccard") over all pairs of castable answers; each pair of distinct forms
    is computed once, here and across cells."""
    forms: dict[str, tuple[dict, int]] = {}
    for a in answers:
        if a.castable:
            program, count = forms.get(a.canon, (a.program, 0))
            forms[a.canon] = (program, count + 1)
    n = sum(c for _, c in forms.values())
    if n < 2:
        return None
    items = sorted(forms.items())
    total = sum(c * (c - 1) / 2 for _, (_, c) in items) * SAME_FORM[distance]
    for i, (key_p, (p, c)) in enumerate(items):
        for key_q, (q, d) in items[i + 1:]:
            cache_key = (distance, key_p, key_q)
            if cache_key not in _PAIR_CACHE:
                _PAIR_CACHE[cache_key] = DISTANCES[distance](p, q)
            total += _PAIR_CACHE[cache_key] * c * d
    return total / (n * (n - 1) / 2)


# --- per cell and level --------------------------------------------------------------------------

def _by_description(answers: list[Answer]) -> dict[str, list[Answer]]:
    groups: dict[str, list[Answer]] = defaultdict(list)
    for a in answers:
        groups[a.description].append(a)
    return groups


def _rate_row(answers: list[Answer], attr: str) -> dict:
    k = sum(bool(getattr(a, attr)) for a in answers)
    n = len(answers)
    lo, hi = stats.wilson(k, n)
    clo, chi = stats.cluster_bootstrap({d: [float(bool(getattr(a, attr))) for a in g] for d, g in _by_description(answers).items()})
    return {"k": k, "n": n, "rate": k / n if n else math.nan, "wilson": [lo, hi], "cluster": [clo, chi]}


def summarize(answers: list[Answer], with_distances: bool = True) -> dict:
    groups = _by_description(answers)
    ids, ids_masked, gaps, teds, jacs = [], [], [], [], []
    per_description = {}
    for d, g in sorted(groups.items()):
        idn, idm = identity(g), identity(g, masked=True)
        per_description[d] = {"identity": idn, "castable": sum(a.castable for a in g), "n": len(g)}
        if idn:
            ids.append(idn[0] / idn[1])
            ids_masked.append(idm[0] / idm[1])
            gaps.append(idm[0] / idm[1] - idn[0] / idn[1])
            if with_distances:
                teds.append(pairwise_mean(g, "ted"))
                jacs.append(pairwise_mean(g, "jaccard"))
    times = [a.total_s for a in answers if not math.isnan(a.total_s)]
    mean = lambda xs: sum(xs) / len(xs) if xs else math.nan
    issues = Counter(rule for a in answers if not a.correct for rule in a.issues)
    return {
        "n": len(answers),
        "correct": _rate_row(answers, "correct"),
        "castable": _rate_row(answers, "castable"),
        "strip_valid": _rate_row(answers, "strip_valid"),
        "repaired": sum(a.kind == "repaired" for a in answers),
        "fits": _rate_row(answers, "fits"),
        "fits_v11": sum(a.fits_v11 for a in answers) / len(answers) if answers else math.nan,
        "fits_changed_v11": sum(a.fits != a.fits_v11 for a in answers),
        "must_share": mean([a.share for a in answers]),
        "identity": mean(ids), "identity_masked": mean(ids_masked), "numbers_gap": mean(gaps),
        "identity_descriptions": len(ids),
        "pairwise_ted": mean([t for t in teds if t is not None]), "pairwise_jaccard": mean([j for j in jacs if j is not None]),
        "ted_reference": mean([a.ted_reference for a in answers if a.ted_reference is not None]),
        "time_median": statistics.median(times) if times else math.nan,
        "time_p95": stats.quantile(times, 0.95),
        "ttft_median": statistics.median([a.ttft_s for a in answers if not math.isnan(a.ttft_s)] or [math.nan]),
        "tokens_per_s_median": statistics.median([a.tokens_per_s for a in answers if not math.isnan(a.tokens_per_s)] or [math.nan]),
        "output_tokens_median": statistics.median([a.output_tokens for a in answers] or [0]),
        "capped": sum(a.capped for a in answers),
        "cut_off": sum(a.finish_reason == "length" for a in answers),
        "issues": dict(issues.most_common()),
        "per_description": per_description,
    }


def cells(answers: list[Answer]) -> dict[tuple, list[Answer]]:
    result: dict[tuple, list[Answer]] = defaultdict(list)
    for a in answers:
        result[a.cell].append(a)
    return dict(sorted(result.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2], kv[0][3], kv[0][4])))


# --- hypotheses (O3, O15, O17) --------------------------------------------------------------------

def _index(answers: list[Answer]) -> dict[tuple[str, int], Answer]:
    return {(a.description, a.repetition): a for a in answers}


def _per_description_rate(answers: list[Answer], attr: str) -> dict[str, float]:
    return {d: sum(bool(getattr(a, attr)) for a in g) / len(g) for d, g in _by_description(answers).items()}


def hypotheses(answers: list[Answer], game: dict | None = None) -> dict:
    by_cell = cells(answers)
    e1 = lambda model, mode: by_cell.get(("E1", model, mode, 0.7, False), [])
    models = sorted({a.model for a in answers if a.experiment == "E1"})
    tests: dict[str, dict] = {}

    for m in models:
        free, con = _index(e1(m, "free")), _index(e1(m, "constrained"))
        keys = sorted(set(free) & set(con))
        if not keys:
            continue
        # H1: validity (correct by itself), paired by description and seed
        only_con = sum(con[k].correct and not free[k].correct for k in keys)
        only_free = sum(free[k].correct and not con[k].correct for k in keys)
        rf, rc = _per_description_rate(list(free.values()), "correct"), _per_description_rate(list(con.values()), "correct")
        ds = sorted(set(rf) & set(rc))
        tests[f"H1 {MODEL_NAMES.get(m, m)}"] = {
            "claim": "constrained decoding gives higher validity than free decoding", "test": "McNemar, exact",
            "pairs": len(keys), "free": sum(free[k].correct for k in keys) / len(keys),
            "constrained": sum(con[k].correct for k in keys) / len(keys),
            "only_constrained": only_con, "only_free": only_free, "direction_ok": only_con > only_free,
            "p": stats.mcnemar(only_con, only_free),
            "robustness": {"test": "Wilcoxon signed-rank on per-description rates", "descriptions": len(ds),
                           "p": stats.wilcoxon([rf[d] for d in ds], [rc[d] for d in ds])}}
        # H2: fit doesn't drop by more than 5 points, on pairs both correct by themselves (O15)
        both = defaultdict(list)
        same_text = 0
        for k in keys:
            if free[k].correct and con[k].correct:
                both[k[0]].append((float(free[k].fits), float(con[k].fits)))
                same_text += free[k].output == con[k].output
        diff, lo, hi = stats.paired_bootstrap_diff(both)
        tests[f"H2 {MODEL_NAMES.get(m, m)}"] = {
            "claim": "constrained decoding doesn't lower fit by more than 5 points (both answers correct)",
            "test": "non-inferiority: lower end of the 95 % interval (resampling descriptions) above -0.05",
            "pairs": sum(len(v) for v in both.values()), "descriptions": len(both),
            "same_text": same_text,  # with the same seed the grammar only changes what would have left the language
            "difference": diff, "interval": [lo, hi], "holds": (lo > -0.05) if not math.isnan(lo) else None}

    # H3: Gemma 4 12B fits more often than Gemma 4 E4B, and takes longer (constrained, E1)
    small, large = _index(e1(SMALL, "constrained")), _index(e1(LARGE, "constrained"))
    keys = sorted(set(small) & set(large))
    if keys:
        only_large = sum(large[k].fits and not small[k].fits for k in keys)
        only_small = sum(small[k].fits and not large[k].fits for k in keys)
        rs, rl = _per_description_rate(list(small.values()), "fits"), _per_description_rate(list(large.values()), "fits")
        ds = sorted(set(rs) & set(rl))
        tests["H3 fit"] = {
            "claim": "Gemma 4 12B fits more often than Gemma 4 E4B", "test": "McNemar, exact", "pairs": len(keys),
            "small": sum(small[k].fits for k in keys) / len(keys), "large": sum(large[k].fits for k in keys) / len(keys),
            "only_large": only_large, "only_small": only_small, "direction_ok": only_large > only_small,
            "p": stats.mcnemar(only_large, only_small),
            "robustness": {"test": "Wilcoxon signed-rank on per-description rates", "descriptions": len(ds),
                           "p": stats.wilcoxon([rs[d] for d in ds], [rl[d] for d in ds])}}
        ts, tl = [small[k].total_s for k in keys], [large[k].total_s for k in keys]
        tests["H3 time"] = {
            "claim": "Gemma 4 12B takes longer than Gemma 4 E4B", "test": "Wilcoxon signed-rank on the total time",
            "pairs": len(keys), "small_median": statistics.median(ts), "large_median": statistics.median(tl),
            "direction_ok": statistics.median(tl) > statistics.median(ts), "p": stats.wilcoxon(ts, tl)}

    # H4: identity falls as temperature rises, 0 > 0.7 > 1.0 (constrained); at 0 all identical (checked)
    for m in sorted({a.model for a in answers if a.experiment == "E2"}):
        conditions = [by_cell.get(("E2", m, "constrained", 0.0, False), []), e1(m, "constrained"),
                      by_cell.get(("E2", m, "constrained", 1.0, False), [])]
        per = []
        for group in conditions:
            ids = {}
            for d, g in _by_description(group).items():
                idn = identity(g)
                if idn:
                    ids[d] = idn[0] / idn[1]
            per.append(ids)
        ds = sorted(set(per[0]) & set(per[1]) & set(per[2]))
        if not ds:
            continue
        means = [sum(p[d] for d in ds) / len(ds) for p in per]
        all_identical_at_0 = sum(per[0][d] == 1.0 for d in ds)
        tests[f"H4 {MODEL_NAMES.get(m, m)}"] = {
            "claim": "identity falls as temperature rises (0 > 0.7 > 1.0)", "test": "Friedman over descriptions",
            "descriptions": len(ds), "identity_t0": means[0], "identity_t07": means[1], "identity_t1": means[2],
            "direction_ok": means[0] > means[1] > means[2],
            "p": stats.friedman(*[[p[d] for d in ds] for p in per]),
            "check_t0_all_identical": f"{all_identical_at_0} of {len(ds)} descriptions"}

    tests.update(h5_tests(game))  # H5, in the game (E5)

    tested = {name: t["p"] for name, t in tests.items() if "p" in t}
    for name, p in stats.holm(tested).items():
        tests[name]["p_holm"] = p
        tests[name]["supported"] = p < 0.05 and tests[name]["direction_ok"]
    for name, t in tests.items():
        if name.startswith("H2"):
            t["supported"] = t["holds"]
    tests["note"] = ("Holm's correction runs over every test in this table, H5 included when E5 is there. "
                     "H2 is judged by its interval, not a p-value.")
    return tests


# --- side analyses --------------------------------------------------------------------------------------

def ted_against_checklist(answers: list[Answer], listed: int = 10) -> dict:
    """O1: distance to the reference against the checklist share, and the two kinds of disagreement."""
    usable = [a for a in answers if a.castable and a.ted_reference is not None]
    rho, p = stats.spearman([a.ted_reference for a in usable], [a.share for a in usable])
    by_group = {}
    for key, group in sorted(_group(usable, lambda a: (MODEL_NAMES.get(a.model, a.model), a.temperature)).items()):
        if len(group) > 10:
            r, _ = stats.spearman([a.ted_reference for a in group], [a.share for a in group])
            by_group[f"{key[0]} t{key[1]}"] = {"n": len(group), "rho": r,
                                                "ted_mean": sum(a.ted_reference for a in group) / len(group)}
    close_but_wrong = sorted((a for a in usable if not a.fits), key=lambda a: a.ted_reference)[:listed]
    far_but_right = sorted((a for a in usable if a.fits), key=lambda a: -a.ted_reference)[:listed]
    show = lambda a: {"run": a.run_id, "description": a.description, "repetition": a.repetition,
                      "ted": round(a.ted_reference, 3), "share": round(a.share, 2), "program": a.canon}
    return {"n": len(usable), "rho": rho, "p": p, "by_model_and_temperature": by_group,
            "close_but_not_fitting": [show(a) for a in close_but_wrong],
            "far_but_fitting": [show(a) for a in far_but_right]}


def _group(answers, key):
    groups = defaultdict(list)
    for a in answers:
        groups[key(a)].append(a)
    return groups


def rerun_check(answers: list[Answer]) -> dict | None:
    rerun = [a for a in answers if a.experiment == "E1-rerun"]
    if not rerun:
        return None
    first = {(a.model, a.mode, a.description, a.repetition): a for a in answers
             if a.experiment == "E1" and a.temperature == rerun[0].temperature}
    pairs = [(first[(a.model, a.mode, a.description, a.repetition)], a) for a in rerun
             if (a.model, a.mode, a.description, a.repetition) in first]
    return {"pairs": len(pairs), "same_output": sum(x.output == y.output for x, y in pairs),
            "same_program": sum(x.canon == y.canon for x, y in pairs)}


T4_SHARE = Fraction(4, 5)  # O3: fit at least 80 % of the hosted models' fit rate on the same level; a
                           # fraction, so a rate exactly on the bar meets it (0.8 * 0.9 > 0.72 in floats)


def hosted_fit(answers: list[Answer]) -> dict:
    """E4 per level: each hosted model's fit rate, and both together, the reference for T4.

    DECISION 16.12. (Claude, reading O3): "the hosted models' fit rate" is both models' answers together
    (each has 100 a level, so it's their mean). Against the better of the two is reported as the
    stricter reading next to it."""
    hosted = [a for a in answers if a.experiment == "E4"]
    if not hosted:
        return {}
    result = {}
    for level in LEVELS:
        g = [a for a in hosted if a.level == level]
        if not g:
            continue
        counts = {m: Fraction(sum(a.fits for a in g if a.model == m), sum(a.model == m for a in g))
                  for m in sorted({a.model for a in g})}
        pooled, best = Fraction(sum(a.fits for a in g), len(g)), max(counts.values())
        result[level] = {"models": {MODEL_NAMES.get(m, m): float(r) for m, r in counts.items()}, "n": len(g),
                         "fit": float(pooled), "bar": float(T4_SHARE * pooled), "best": float(best),
                         "bar_best": float(T4_SHARE * best), "_exact": (T4_SHARE * pooled, T4_SHARE * best)}
    return result


def thresholds(answers: list[Answer]) -> dict:
    """T3 (fizzle rate at most 5 %, castable) and T4 (fit against the hosted models, E4) per model and level,
    E1 constrained. T1, T2, T5 need E5."""
    rows, t4 = {}, {}
    hosted = hosted_fit(answers)
    for (exp, model, mode, temp, thinking), group in cells(answers).items():
        if exp != "E1" or mode != "constrained":
            continue
        for level in LEVELS:
            g = [a for a in group if a.level == level]
            fizzled = sum(not a.castable for a in g) / len(g) if g else math.nan
            key = f"{MODEL_NAMES.get(model, model)} level {level}"
            rows[key] = {"fizzle_rate": fizzled, "T3_met": fizzled <= 0.05}
            if level in hosted and g:
                fit, h = Fraction(sum(a.fits for a in g), len(g)), hosted[level]
                bar, bar_best = h["_exact"]
                t4[key] = {"fit": float(fit), "hosted_fit": h["fit"], "share_of_hosted": float(fit) / h["fit"] if h["fit"] else math.nan,
                           "T4_met": fit >= bar, "T4_met_best": fit >= bar_best}
    pending = "T1, T2 and T5 are in the section on the game (E5)." + ("" if hosted else " T4 needs the hosted models (E4).")
    hosted = {level: {k: v for k, v in h.items() if k != "_exact"} for level, h in hosted.items()}
    return {"T3": rows, "T4": t4, "hosted": hosted, "pending": pending}


# --- in the game (E5, FF1) ------------------------------------------------------------------------------

T1_MEDIAN_S, T1_P95_S = 5.0, 10.0      # O3: time until the spell is ready
T2_FPS, T2_SLOW, T2_CAP = 57.0, 0.01, 60  # O3: at a frame cap of 60, while building
T5_DRIFT_MB = 64.0                      # O22: shared memory must stay at its load-time level; a rise beyond
                                        # this (spill-over) would show as growth while VRAM is short


def _cap_name(cap: int) -> str:
    return "uncapped" if cap == 0 else f"cap {cap}"


def _models_in(spells: list[dict]) -> list[str]:
    present = {s["model"] for s in spells}
    return [m for m in MODEL_NAMES if m in present] + sorted(present - set(MODEL_NAMES))


def h5_tests(game: dict | None) -> dict:
    """H5: in the game, the model's tokens per second fall as the frame cap rises, 30 > 60 > uncapped.

    Friedman per model, the descriptions as blocks (each the mean of its repetitions, as O17 treats the
    repetitions of a description as one unit); the same over the single spells as a robustness line.
    """
    tests = {}
    if not game:
        return tests
    spells = game["spells"]
    for m in _models_in(spells):
        per_cap = []
        for cap in e5.CAPS:
            by_desc = defaultdict(list)
            for s in spells:
                if s["model"] == m and s["cap"] == cap:
                    by_desc[s["description"]].append(s["tokens_per_s"])
            per_cap.append({d: sum(v) / len(v) for d, v in by_desc.items()})
        ds = sorted(set.intersection(*(set(p) for p in per_cap)))
        if len(ds) < 2:
            continue
        single = [{(s["description"], s["repetition"]): s["tokens_per_s"] for s in spells if s["model"] == m and s["cap"] == cap}
                  for cap in e5.CAPS]
        ks = sorted(set.intersection(*(set(p) for p in single)))
        medians = [statistics.median(p[d] for d in ds) for p in per_cap]
        tests[f"H5 {MODEL_NAMES.get(m, m)}"] = {
            "claim": "in the game, tokens per second fall as the frame cap rises (30 > 60 > uncapped)",
            "test": "Friedman over descriptions", "descriptions": len(ds),
            "tokens_per_s_cap30": medians[0], "tokens_per_s_cap60": medians[1], "tokens_per_s_uncapped": medians[2],
            "direction_ok": medians[0] > medians[1] > medians[2],
            "p": stats.friedman(*[[p[d] for d in ds] for p in per_cap]),
            "robustness": {"test": "Friedman over single spells", "descriptions": len(ks), "unit": "spells",
                           "p": stats.friedman(*[[p[k] for k in ks] for p in single])}}
    return tests


def in_game(game: dict | None, answers: list[Answer]) -> dict | None:
    """E5: times, speed and frames per model, frame cap and level; the thresholds T1, T2, T3 and T5 (O3, O22)."""
    if not game or not game["spells"]:
        return None
    spells = game["spells"]
    models = _models_in(spells)
    e5_descriptions = {s["description"] for s in spells}
    reps = {s["repetition"] for s in spells}
    e1 = defaultdict(list)  # the same descriptions and seeds without the game
    for a in answers:
        if a.cell[:4] == ("E1", a.model, "constrained", 0.7) and not a.thinking and a.description in e5_descriptions and a.repetition in reps:
            e1[a.model].append(a)
    e1_outputs = {(a.model, a.description, a.repetition): a.output for a in answers if a.cell == ("E1", a.model, "constrained", 0.7, False)}

    rows = []
    for m in models:
        e1_speed = statistics.median(a.tokens_per_s for a in e1[m]) if e1[m] else math.nan
        for cap in e5.CAPS:
            for level in (*LEVELS, "all"):
                g = [s for s in spells if s["model"] == m and s["cap"] == cap and (level == "all" or s["level"] == level)]
                if not g:
                    continue
                times = [s["total_s"] for s in g]
                median, p95 = statistics.median(times), stats.quantile(times, 0.95)
                building = e5.frame_figures([ms for s in g for ms in s["building_ms"]])
                before = e5.frame_figures([ms for s in g for ms in s["before_ms"]])
                speed = statistics.median(s["tokens_per_s"] for s in g)
                fizzled = sum(s["verdict"] not in ("valid", "repaired") for s in g)
                row = {"model": m, "cap": cap, "level": level, "n": len(g), "time_median": median, "time_p95": p95,
                       "time_max": max(times), "T1_met": median <= T1_MEDIAN_S and p95 <= T1_P95_S,
                       "tokens_per_s": speed, "speed_share_of_e1": speed / e1_speed if e1_speed else math.nan,
                       "e1_time_median": statistics.median(a.total_s for a in e1[m] if level == "all" or a.level == level) if e1[m] else math.nan,
                       "fizzled": fizzled, "same_as_e1": sum(e1_outputs.get((m, s["description"], s["repetition"])) == s["output"] for s in g),
                       "building": building, "before": before}
                if cap == T2_CAP:
                    row["T2_met"] = building["fps_median"] >= T2_FPS and building["slow_share"] <= T2_SLOW
                rows.append(row)

    baselines = [{"model": model, "cap": cap, **e5.frame_figures(ms)} for (model, cap), ms in
                 sorted(game["baselines"].items(), key=lambda kv: (kv[0][0] != "game", models.index(kv[0][0]) if kv[0][0] in models else -1, e5.CAPS.index(kv[0][1])))]

    memory = {}
    for m, x in game["memory"].items():
        drift = x["llama_shared_max_mb"] - x["llama_shared_min_mb"]
        fits = x["card_mb"] is None or x["both_dedicated_peak_mb"] < x["card_mb"]
        memory[m] = {**x, "shared_drift_mb": drift, "T5_met": fits and drift <= T5_DRIFT_MB,
                     "T5_literal_met": x["llama_shared_max_mb"] == 0}

    same_across_caps = {}
    for m in models:
        by_cap = [{(s["description"], s["repetition"]): s["output"] for s in spells if s["model"] == m and s["cap"] == cap} for cap in e5.CAPS]
        keys = set.intersection(*(set(b) for b in by_cap))
        same_across_caps[m] = {"spells": len(keys), "identical": sum(len({b[k] for b in by_cap}) == 1 for k in keys)}

    # practical (O3): judged at cap 60, where T1 and T2 are both defined (O23); T3 from E1 (100 answers a
    # level) and E5; T4 from E1 against the hosted models (E4)
    th = thresholds(answers)
    t3, t4 = th["T3"], th["T4"]
    practical = {}
    for r in rows:
        if r["cap"] != T2_CAP or r["level"] == "all":
            continue
        e1_t3 = t3.get(f"{MODEL_NAMES.get(r['model'], r['model'])} level {r['level']}", {}).get("T3_met")
        t5 = memory.get(r["model"], {}).get("T5_met")
        t3_met = bool(e1_t3) and r["fizzled"] / r["n"] <= 0.05
        met = [r["T1_met"], r["T2_met"], t3_met, bool(t5)]
        key = f"{MODEL_NAMES.get(r['model'], r['model'])} level {r['level']}"
        t4_met = t4.get(key, {}).get("T4_met")
        practical[key] = {
            "T1": r["T1_met"], "T2": r["T2_met"], "T3": t3_met, "T5": t5, "T4": t4_met,
            "practical_without_T4": all(met), "practical": None if t4_met is None else all(met) and t4_met}
    return {"folder": game["folder"], "spells": len(spells), "rows": rows, "baselines": baselines, "memory": memory,
            "same_across_caps": same_across_caps, "practical": practical}


def hand_rating(answers: list[Answer], folder: Path = ROOT / "experiments" / "hand_rating") -> dict | None:
    ratings_path = folder / "ratings.jsonl"
    if not ratings_path.exists():
        return None
    key = {k["item"]: k for k in map(json.loads, (folder / "key.jsonl").read_text(encoding="utf-8").splitlines()) if k}
    ratings = [json.loads(l) for l in ratings_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    index = {(a.run_id, a.description, a.repetition): a for a in answers}
    human, checklist, widened, disagreements = [], [], [], []
    for r in ratings:
        k = key[r["item"]]
        a = index.get((k["run_id"], k["description_id"], k["repetition"]))
        if a is None:
            continue
        human.append(bool(r["fits"]))
        checklist.append(a.fits)
        widened.append(a.fits_v11)
        if bool(r["fits"]) != a.fits:
            disagreements.append({"item": r["item"], "description": a.description, "human": r["fits"],
                                  "checklist": a.fits, "note": r.get("note", ""), "model": MODEL_NAMES.get(a.model, a.model),
                                  "mode": a.mode})
    n = len(human)
    table = Counter((h, c) for h, c in zip(human, checklist))
    return {"rated": n, "of": len(key), "agreement": sum(h == c for h, c in zip(human, checklist)) / n if n else math.nan,
            "kappa": stats.cohen_kappa(human, checklist),
            "agreement_v11": sum(h == c for h, c in zip(human, widened)) / n if n else math.nan,
            "kappa_v11": stats.cohen_kappa(human, widened),
            "table": {"both_fit": table[(True, True)], "both_not": table[(False, False)],
                      "human_yes_checklist_no": table[(True, False)], "human_no_checklist_yes": table[(False, True)]},
            "disagreements": disagreements}


# --- output --------------------------------------------------------------------------------------------

def _pct(x) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.0f} %"


def _ci(pair) -> str:
    return "–" if any(math.isnan(v) for v in pair) else f"{100 * pair[0]:.0f}–{100 * pair[1]:.0f}"


def _num(x, digits=2) -> str:
    return "–" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.{digits}f}"


def cell_name(cell: tuple) -> str:
    exp, model, mode, temp, thinking = cell
    return f"{exp} · {MODEL_NAMES.get(model, model)} · {mode} · t{temp:g}{' · thinking' if thinking else ''}"



def grammar_steps_in(answers: list[Answer]) -> dict:
    """O19 (b): on the pairs whose free answer isn't correct by itself, the constrained answer's fit
    against the free answer's fit after repair (a fizzled answer doesn't fit). Descriptive."""
    result = {}
    by_cell = cells(answers)
    for m in sorted({a.model for a in answers if a.experiment == "E1"}):
        free = _index(by_cell.get(("E1", m, "free", 0.7, False), []))
        con = _index(by_cell.get(("E1", m, "constrained", 0.7, False), []))
        keys = [k for k in sorted(set(free) & set(con)) if not free[k].correct]
        if not keys:
            continue
        groups = defaultdict(list)
        for k in keys:
            groups[k[0]].append((float(free[k].fits), float(con[k].fits)))
        diff, lo, hi = stats.paired_bootstrap_diff(groups)
        result[MODEL_NAMES.get(m, m)] = {
            "pairs": len(keys), "free_repaired": sum(free[k].kind == "repaired" for k in keys) / len(keys),
            "free_fits_after_repair": sum(free[k].fits for k in keys) / len(keys),
            "constrained_fits": sum(con[k].fits for k in keys) / len(keys),
            "difference": diff, "interval": [lo, hi]}
    return result


def creativity(answers: list[Answer]) -> dict:
    """O19 (c): the spread of what each mode produces, on descriptions where both modes have at least
    2 castable answers (E1). Unpaired and descriptive."""
    result = {}
    by_cell = cells(answers)
    for m in sorted({a.model for a in answers if a.experiment == "E1"}):
        modes = {mode: _by_description(by_cell.get(("E1", m, mode, 0.7, False), [])) for mode in ("free", "constrained")}
        shared = [d for d in sorted(modes["free"]) if d in modes["constrained"]
                  and sum(a.castable for a in modes["free"][d]) >= 2 and sum(a.castable for a in modes["constrained"][d]) >= 2]
        if not shared:
            continue
        row = {"descriptions": len(shared)}
        pools = {}
        for mode in ("free", "constrained"):
            castable_sets = {d: [a for a in modes[mode][d] if a.castable] for d in shared}
            pools[mode] = {d: {a.canon for a in g} for d, g in castable_sets.items()}
            mean = lambda xs: sum(xs) / len(xs)
            row[mode] = {
                "castable_per_description": mean([len(g) for g in castable_sets.values()]),
                "distinct_per_description": mean([len(pools[mode][d]) for d in shared]),
                "distinct_per_castable": mean([len(pools[mode][d]) / len(castable_sets[d]) for d in shared]),
                "identity": mean([identity(castable_sets[d])[0] / identity(castable_sets[d])[1] for d in shared]),
                "pairwise_ted": mean([pairwise_mean(castable_sets[d], "ted") for d in shared]),
                "fits_among_castable": sum(a.fits for g in castable_sets.values() for a in g) / sum(len(g) for g in castable_sets.values()),
            }
        con_forms = sum(len(pools["constrained"][d]) for d in shared)
        free_forms = sum(len(pools["free"][d]) for d in shared)
        overlap = sum(len(pools["constrained"][d] & pools["free"][d]) for d in shared)
        row["constrained_forms_also_free"] = overlap / con_forms if con_forms else math.nan
        row["free_forms_also_constrained"] = overlap / free_forms if free_forms else math.nan
        result[MODEL_NAMES.get(m, m)] = row
    return result


def analyse(answers: list[Answer], game: dict | None = None) -> dict:
    table = {}
    for cell, group in cells(answers).items():
        rows = {"all": summarize(group)}
        for level in LEVELS:
            rows[f"level {level}"] = summarize([a for a in group if a.level == level])
        table[cell] = rows
    return {"cells": table, "hypotheses": hypotheses(answers, game), "in_game": in_game(game, answers), "ted_vs_checklist": ted_against_checklist(answers),
            "rerun": rerun_check(answers), "thresholds": thresholds(answers), "hand_rating": hand_rating(answers),
            "grammar_steps_in": grammar_steps_in(answers), "creativity": creativity(answers)}


def write(result: dict, out: Path = RESULTS) -> None:
    out.mkdir(parents=True, exist_ok=True)
    # cells.csv
    with (out / "cells.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["experiment", "model", "mode", "temperature", "thinking", "level", "n", "correct", "castable",
                    "strip_valid", "repaired", "fits", "fits_ci_lo", "fits_ci_hi", "must_share", "identity",
                    "identity_masked", "numbers_gap", "identity_descriptions", "pairwise_ted", "pairwise_jaccard",
                    "ted_reference", "time_median", "time_p95", "ttft_median", "tokens_per_s_median",
                    "output_tokens_median", "capped", "cut_off"])
        for cell, rows in result["cells"].items():
            for level, s in rows.items():
                w.writerow([*cell[:2], cell[2], cell[3], cell[4], level, s["n"], s["correct"]["rate"], s["castable"]["rate"],
                            s["strip_valid"]["rate"], s["repaired"], s["fits"]["rate"], *s["fits"]["cluster"], s["must_share"],
                            s["identity"], s["identity_masked"], s["numbers_gap"], s["identity_descriptions"],
                            s["pairwise_ted"], s["pairwise_jaccard"], s["ted_reference"], s["time_median"], s["time_p95"],
                            s["ttft_median"], s["tokens_per_s_median"], s["output_tokens_median"], s["capped"], s["cut_off"]])
    game = result.get("in_game")
    if game:
        with (out / "e5.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["model", "frame_cap", "level", "n", "time_median", "time_p95", "time_max", "T1_met", "e1_time_median",
                        "tokens_per_s_median", "speed_share_of_e1", "fps_building", "p99_ms_building", "slow_share_building",
                        "fps_before", "T2_met", "fizzled", "same_as_e1"])
            for r in game["rows"]:
                b, pre = r["building"], r["before"]
                w.writerow([r["model"], r["cap"] or "none", r["level"], r["n"], r["time_median"], r["time_p95"], r["time_max"],
                            r["T1_met"], r["e1_time_median"], r["tokens_per_s"], r["speed_share_of_e1"], b["fps_median"],
                            b["p99_ms"], b["slow_share"], pre["fps_median"], r.get("T2_met", ""), r["fizzled"], r["same_as_e1"]])
    (out / "hypotheses.json").write_text(json.dumps(result["hypotheses"], indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {cell_name(c): {lvl: {"correct": s["correct"]["rate"], "castable": s["castable"]["rate"], "fits": s["fits"]["rate"],
                                    "fits_ci": s["fits"]["cluster"], "identity": s["identity"], "time_median": s["time_median"]}
                              for lvl, s in rows.items()} for c, rows in result["cells"].items()}
    summary["ted_vs_checklist"] = {k: v for k, v in result["ted_vs_checklist"].items() if k in ("n", "rho", "p", "by_model_and_temperature")}
    summary["rerun"] = result["rerun"]
    if game:
        summary["E5"] = {f"{MODEL_NAMES.get(r['model'], r['model'])} {_cap_name(r['cap'])} level {r['level']}":
                         {"time_median": r["time_median"], "time_p95": r["time_p95"], "tokens_per_s": r["tokens_per_s"],
                          "fps_building": r["building"]["fps_median"], "T1_met": r["T1_met"]} for r in game["rows"]}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.md").write_text(report(result), encoding="utf-8", newline="\n")


def _slow(share: float, cap: int) -> str:
    return "–" if cap == 30 else _pct(share)


def in_game_report(g: dict | None) -> list[str]:
    L = ["", "## In the game (E5)", ""]
    if not g:
        return L + ["No E5 run yet."]
    name = lambda m: MODEL_NAMES.get(m, m)
    same = "; ".join(f"{name(m)} {x['identical']} of {x['spells']}" for m, x in g["same_across_caps"].items())
    L += [f"Run `{g['folder']}`, {g['spells']} spells. Answers identical at all three frame caps: {same}.", "",
          "**Time until the spell is ready** (T1: median ≤ 5 s and 95th percentile ≤ 10 s), median / 95th percentile in seconds; "
          "without the game = E1, same descriptions and seeds:", "",
          "| Model | Level | Without the game | Cap 30 | Cap 60 | Uncapped |", "|---|---|---|---|---|---|"]
    rows = {(r["model"], r["cap"], r["level"]): r for r in g["rows"]}
    models = list(dict.fromkeys(r["model"] for r in g["rows"]))
    cell = lambda r: f"{_num(r['time_median'], 1)} / {_num(r['time_p95'], 1)}{' ✓' if r['T1_met'] else ''}" if r else "–"
    for m in models:
        for level in (*LEVELS, "all"):
            r0 = rows.get((m, e5.CAPS[0], level))
            L.append(f"| {name(m)} | {level} | {_num(r0['e1_time_median'], 1) if r0 else '–'} | "
                     + " | ".join(cell(rows.get((m, cap, level))) for cap in e5.CAPS) + " |")
    L += ["", "✓ = T1 met.", "", "**Speed and frames while building** (all levels): tokens per second, as a share of E1's; "
          "the game's median fps while building and just before; frames slower than 33.3 ms while building:", "",
          "| Model | Frame cap | Tokens/s | Share of E1 | fps building | fps just before | 99th pct. frame ms | Slow frames |",
          "|---|---|---|---|---|---|---|---|"]
    for m in models:
        for cap in e5.CAPS:
            r = rows.get((m, cap, "all"))
            if r:
                L.append(f"| {name(m)} | {_cap_name(cap)} | {_num(r['tokens_per_s'], 1)} | {_pct(r['speed_share_of_e1'])} | "
                         f"{_num(r['building']['fps_median'], 1)} | {_num(r['before']['fps_median'], 1)} | "
                         f"{_num(r['building']['p99_ms'], 1)} | {_slow(r['building']['slow_share'], cap)} |")
    L += ["", "Slow frames: none shown at cap 30, where every frame takes 33.3 ms and timing jitter puts many a hair over the line; "
          "T2 is judged at cap 60."]
    L += ["", "**Baselines** (5 minutes each): the game alone, and the game next to a loaded, idle model:", "",
          "| Next to | Frame cap | fps | 99th pct. frame ms | Slow frames |", "|---|---|---|---|---|"]
    for b in g["baselines"]:
        L.append(f"| {'nothing (game alone)' if b['model'] == 'game' else name(b['model'])} | {_cap_name(b['cap'])} | "
                 f"{_num(b['fps_median'], 1)} | {_num(b['p99_ms'], 1)} | {_slow(b['slow_share'], b['cap'])} |")
    L += ["", "**Memory on the card** (T5, read by its aim: dedicated memory below the card's, shared memory at its load-time level; O22):", "",
          "| Model | llama-server dedicated, peak | With the game, peak | Card | llama-server shared (lowest–highest) | T5 (aim) | T5 (literal: no shared memory) |",
          "|---|---|---|---|---|---|---|"]
    for m, x in g["memory"].items():
        L.append(f"| {name(m)} | {x['llama_dedicated_peak_mb']:.0f} MB | {x['both_dedicated_peak_mb']:.0f} MB | "
                 f"{x['card_mb']:.0f} MB | {x['llama_shared_min_mb']:.0f}–{x['llama_shared_max_mb']:.0f} MB | "
                 f"{'met' if x['T5_met'] else 'not met'} | {'met' if x['T5_literal_met'] else 'not met'} |")
    L += ["", "**Practical?** (O3), judged at cap 60, where T1 and T2 are both defined; T3 from E1 (≤ 5 % fizzled) and E5; "
          "T4 from E1 against the hosted models (E4):", "",
          "| Model and level | T1 time | T2 frames | T3 fizzles | T4 fit | T5 memory | Practical |", "|---|---|---|---|---|---|---|"]
    yn = lambda v: "–" if v is None else ("met" if v else "not met")
    for k, v in g["practical"].items():
        verdict = v["practical"] if v.get("practical") is not None else v["practical_without_T4"]
        suffix = "" if v.get("practical") is not None else " (without T4)"
        L.append(f"| {k} | {yn(v['T1'])} | {yn(v['T2'])} | {yn(v['T3'])} | {yn(v['T4'])} | {yn(v['T5'])} | "
                 f"{'yes' if verdict else 'no'}{suffix} |")
    return L


def report(result: dict) -> str:
    L = ["# Results", "", "*Generated by `python -m harness.analysis` from `experiments/runs/`. Definitions: "
         "`harness/analysis.py` and `experiments/decisions.md` (O14–O18). Intervals: Wilson for validity, "
         "resampling the 30 descriptions for fit (O17).*", ""]
    L += ["## Validity and fit per cell (all levels)", "",
          "| Cell | Correct | Castable | Fits | Fits 95 % | Fits L1 / L2 / L3 | Identity | Median s |", "|---|---|---|---|---|---|---|---|"]
    for cell, rows in result["cells"].items():
        a = rows["all"]
        lv = " / ".join(_pct(rows[f"level {i}"]["fits"]["rate"]) for i in LEVELS)
        L.append(f"| {cell_name(cell)} | {_pct(a['correct']['rate'])} | {_pct(a['castable']['rate'])} | {_pct(a['fits']['rate'])} | "
                 f"{_ci(a['fits']['cluster'])} | {lv} | {_pct(a['identity'])} ({a['identity_descriptions']}) | {_num(a['time_median'], 1)} |")
    L += ["", "## Consistency, numbers and distances (all levels)", "",
          "| Cell | Identity | Identity, numbers masked | Numbers gap | Pairwise TED | Pairwise Jaccard | TED to reference | Must share |",
          "|---|---|---|---|---|---|---|---|"]
    for cell, rows in result["cells"].items():
        a = rows["all"]
        L.append(f"| {cell_name(cell)} | {_pct(a['identity'])} | {_pct(a['identity_masked'])} | {_pct(a['numbers_gap'])} | "
                 f"{_num(a['pairwise_ted'])} | {_num(a['pairwise_jaccard'])} | {_num(a['ted_reference'])} | {_pct(a['must_share'])} |")
    L += ["", "## Hypotheses", "", "| Test | Result | p | p (Holm) | Supported |", "|---|---|---|---|---|"]
    for name, t in result["hypotheses"].items():
        if name == "note":
            continue
        if name.startswith("H1"):
            res = f"free {_pct(t['free'])} → constrained {_pct(t['constrained'])} ({t['only_constrained']} vs {t['only_free']} discordant)"
        elif name.startswith("H2"):
            res = (f"difference {_num(100 * t['difference'], 1)} points, 95 % {_num(100 * t['interval'][0], 1)} to "
                   f"{_num(100 * t['interval'][1], 1)} ({t['pairs']} pairs, {t['same_text']} of them the same text)")
        elif name == "H3 fit":
            res = f"E4B {_pct(t['small'])} → 12B {_pct(t['large'])} ({t['only_large']} vs {t['only_small']} discordant)"
        elif name == "H3 time":
            res = f"median E4B {_num(t['small_median'], 2)} s → 12B {_num(t['large_median'], 2)} s"
        elif name.startswith("H5"):
            res = (f"tokens/s cap 30 {_num(t['tokens_per_s_cap30'], 1)} → cap 60 {_num(t['tokens_per_s_cap60'], 1)} → "
                   f"uncapped {_num(t['tokens_per_s_uncapped'], 1)} ({t['descriptions']} descriptions)")
        else:
            res = f"t0 {_pct(t['identity_t0'])}, t0.7 {_pct(t['identity_t07'])}, t1 {_pct(t['identity_t1'])}; all identical at t0: {t['check_t0_all_identical']}"
        p = _num(t.get("p"), 4) if "p" in t else "–"
        L.append(f"| {name} | {res} | {p} | {_num(t.get('p_holm'), 4) if 'p_holm' in t else '–'} | {'yes' if t.get('supported') else 'no'} |")
    L += ["", f"*{result['hypotheses']['note']}*", "", "**Robustness (O17), per-description rates:**", ""]
    for name, t in result["hypotheses"].items():
        if isinstance(t, dict) and "robustness" in t:
            L.append(f"- {name}: {t['robustness']['test']}, {t['robustness']['descriptions']} {t['robustness'].get('unit', 'descriptions')}, p = {_num(t['robustness']['p'], 4)}")
    tc = result["ted_vs_checklist"]
    L += ["", "## Distance to the reference against the checklist (O1)", "",
          f"Spearman's rho over {tc['n']} castable answers: **{_num(tc['rho'])}** (p = {_num(tc['p'], 4)}). "
          "Negative means: the closer to the reference, the more of the checklist is met.", "",
          "| Model, temperature | n | rho | mean TED |", "|---|---|---|---|"]
    for k, v in tc["by_model_and_temperature"].items():
        L.append(f"| {k} | {v['n']} | {_num(v['rho'])} | {_num(v['ted_mean'])} |")
    for title, key in (("Close to the reference, but not fitting", "close_but_not_fitting"), ("Far from the reference, but fitting", "far_but_fitting")):
        L += ["", f"**{title}** (to inspect by hand):", ""]
        L += [f"- `{x['description']}` ({x['run']}, rep {x['repetition']}): TED {x['ted']}, must share {x['share']}" for x in tc[key]]
    if result["rerun"]:
        r = result["rerun"]
        L += ["", "## Same-seed rerun", "", f"{r['same_output']} of {r['pairs']} outputs identical character for character; "
              f"{r['same_program']} of {r['pairs']} the same program."]
    th = result["thresholds"]
    L += ["", "## Thresholds", "", "| Model and level | Fizzle rate (constrained) | T3 met (≤ 5 %) |", "|---|---|---|"]
    L += [f"| {k} | {_pct(v['fizzle_rate'])} | {'yes' if v['T3_met'] else 'no'} |" for k, v in th["T3"].items()]
    if th["hosted"]:
        names = list(next(iter(th["hosted"].values()))["models"])
        L += ["", f"**The hosted models (E4, free mode), fit per level**, the reference for T4 (fit ≥ {float(T4_SHARE):.0%} of theirs):", "",
              "| Level | " + " | ".join(names) + " | Both together | T4 bar | Bar against the better one |",
              "|---|" + "---|" * (len(names) + 3)]
        for level, h in th["hosted"].items():
            L.append(f"| {level} | " + " | ".join(_pct(h["models"][n]) for n in names)
                     + f" | {_pct(h['fit'])} | {_pct(h['bar'])} | {_pct(h['bar_best'])} |")
        L += ["", "**T4** (E1, constrained, t0.7; fit as a share of both hosted models' fit on the same level):", "",
              "| Model and level | Fit | Hosted fit | Share | T4 met | Against the better one |", "|---|---|---|---|---|---|"]
        L += [f"| {k} | {_pct(v['fit'])} | {_pct(v['hosted_fit'])} | {_pct(v['share_of_hosted'])} | "
              f"{'yes' if v['T4_met'] else 'no'} | {'yes' if v['T4_met_best'] else 'no'} |" for k, v in th["T4"].items()]
        L += ["", "*GPT-6.2 Sol takes no temperature or top_p, so it ran at its provider's default; its cell is named t0.7 "
              "because that is what was sent. Both hosted models reasoned at their lowest setting (`low`), with up to 4096 tokens.*"]
    L += ["", f"*{th['pending']}*"]
    L += in_game_report(result.get("in_game"))
    hr = result["hand_rating"]
    L += ["", "## Hand-rated sample (O18)", ""]
    if hr:
        t = hr["table"]
        L += [f"{hr['rated']} of {hr['of']} rated. Agreement {_pct(hr['agreement'])}, Cohen's kappa {_num(hr['kappa'])}.", "",
              "| | Checklist: fits | Checklist: doesn't |", "|---|---|---|",
              f"| **Artem: fits** | {t['both_fit']} | {t['human_yes_checklist_no']} |",
              f"| **Artem: doesn't** | {t['human_no_checklist_yes']} | {t['both_not']} |", "", "Disagreements:", ""]
        L += [f"- item {d['item']}, `{d['description']}`: Artem {'fits' if d['human'] else 'no'}, checklist {'fits' if d['checklist'] else 'no'}. {d['note']}" for d in hr["disagreements"]]
    else:
        L.append("Not rated yet.")
    L += ["", "## Where the grammar steps in (O19 b, descriptive)", "",
          "Pairs (same description and seed, E1) whose free answer isn't correct by itself.", "",
          "| Model | Pairs | Free repaired | Free fits after repair | Constrained fits | Difference (95 %) |", "|---|---|---|---|---|---|"]
    for name, r in result["grammar_steps_in"].items():
        L.append(f"| {name} | {r['pairs']} | {_pct(r['free_repaired'])} | {_pct(r['free_fits_after_repair'])} | {_pct(r['constrained_fits'])} | "
                 f"{_num(100 * r['difference'], 1)} points ({_num(100 * r['interval'][0], 1)} to {_num(100 * r['interval'][1], 1)}) |")
    L += ["", "## Creativity: the spread of each mode (O19 c, descriptive)", "",
          "Descriptions where both modes have at least 2 castable answers (E1, temperature 0.7). Per mode: castable answers and different spells per description, "
          "different spells per castable answer, identity, mean pairwise tree distance, and how often the castable ones fit.", "",
          "| Model | Descriptions | Mode | Castable | Different | Different per castable | Identity | Pairwise TED | Fit among castable |",
          "|---|---|---|---|---|---|---|---|---|"]
    for name, r in result["creativity"].items():
        for mode in ("free", "constrained"):
            x = r[mode]
            L.append(f"| {name} | {r['descriptions']} | {mode} | {_num(x['castable_per_description'], 1)} | {_num(x['distinct_per_description'], 1)} | "
                     f"{_num(x['distinct_per_castable'])} | {_pct(x['identity'])} | {_num(x['pairwise_ted'])} | {_pct(x['fits_among_castable'])} |")
    L += ["", "Shared pool: " + "; ".join(f"{n}: {_pct(r['constrained_forms_also_free'])} of the constrained spells also occur free, "
                                         f"{_pct(r['free_forms_also_constrained'])} of the free ones constrained" for n, r in result["creativity"].items())]
    L += ["", "## Sensitivity: three checklist rules widened (O20)", "",
          "The frozen checklists are the main result. `checklists-v1.1.jsonl` widens three rules found too narrow by the hand rating.", "",
          "| Cell | Fits (frozen) | Fits (widened) | Answers that change |", "|---|---|---|---|"]
    for cell, rows in result["cells"].items():
        a = rows["all"]
        L.append(f"| {cell_name(cell)} | {_pct(a['fits']['rate'])} | {_pct(a['fits_v11'])} | {a['fits_changed_v11']} |")
    if hr:
        L += ["", f"Hand rating under the widened rules: agreement {_pct(hr['agreement_v11'])}, kappa {_num(hr['kappa_v11'])}."]
    L += ["", "## Failures (every issue of the failing level, free mode)", "",
          "Each rule counted once per place it is broken. At L1 the validator reports one issue per body and effect; "
          "these counts take every one (`harness/every_issue.py`), so a program with two wrong effects counts twice.", ""]
    for cell, rows in result["cells"].items():
        if cell[2] == "free" and rows["all"]["issues"]:
            top = ", ".join(f"{k} {v}" for k, v in list(rows["all"]["issues"].items())[:6])
            L.append(f"- {cell_name(cell)}: {top}")
    return "\n".join(L) + "\n"


def main(argv: list[str]) -> int:
    answers = load_answers()
    if not answers:
        print("no runs in experiments/runs")
        return 1
    folder = e5.latest_run()
    game = e5.load_run(folder) if folder else None
    result = analyse(answers, game)
    write(result)
    print(f"{len(answers)} answers analysed; wrote {RESULTS.relative_to(ROOT)}/report.md, cells.csv, hypotheses.json, summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
