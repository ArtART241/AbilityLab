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
from pathlib import Path

from harness import stats
from harness.checklist import CORPUS, load_checklists, score
from apted import APTED

from harness.dsl.canonical import canonical, canonical_form
from harness.dsl.fence import STRIP, apply_policy
from harness.dsl.metrics import _Costs, _size, _to_tree, jaccard, normalized_tree_edit_distance
from harness.dsl.salvage import salvage
from harness.dsl.validate import validate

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
    issues: tuple[str, ...] = ()      # every issue of the failing level (C-29)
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
    a.issues = tuple(i.rule for i in strict.issues)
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


def hypotheses(answers: list[Answer]) -> dict:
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

    tested = {name: t["p"] for name, t in tests.items() if "p" in t}
    for name, p in stats.holm(tested).items():
        tests[name]["p_holm"] = p
        tests[name]["supported"] = p < 0.05 and tests[name]["direction_ok"]
    for name, t in tests.items():
        if name.startswith("H2"):
            t["supported"] = t["holds"]
    tests["note"] = ("Holm's correction runs over the tests available so far; H5 (in the game, E5) joins the family "
                     "later, which can only raise the adjusted p-values. H2 is judged by its interval, not a p-value.")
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


def thresholds(answers: list[Answer]) -> dict:
    """T3 (fizzle rate at most 5 %, castable) per model and level, E1 constrained. T1, T2, T5 need E5; T4 needs E4."""
    rows = {}
    for (exp, model, mode, temp, thinking), group in cells(answers).items():
        if exp != "E1" or mode != "constrained":
            continue
        for level in LEVELS:
            g = [a for a in group if a.level == level]
            fizzled = sum(not a.castable for a in g) / len(g) if g else math.nan
            rows[f"{MODEL_NAMES.get(model, model)} level {level}"] = {"fizzle_rate": fizzled, "T3_met": fizzled <= 0.05}
    return {"T3": rows, "pending": "T1, T2 and T5 come from E5 (in the game); T4 needs the hosted models (E4)."}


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


def analyse(answers: list[Answer]) -> dict:
    table = {}
    for cell, group in cells(answers).items():
        rows = {"all": summarize(group)}
        for level in LEVELS:
            rows[f"level {level}"] = summarize([a for a in group if a.level == level])
        table[cell] = rows
    return {"cells": table, "hypotheses": hypotheses(answers), "ted_vs_checklist": ted_against_checklist(answers),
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
    (out / "hypotheses.json").write_text(json.dumps(result["hypotheses"], indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {cell_name(c): {lvl: {"correct": s["correct"]["rate"], "castable": s["castable"]["rate"], "fits": s["fits"]["rate"],
                                    "fits_ci": s["fits"]["cluster"], "identity": s["identity"], "time_median": s["time_median"]}
                              for lvl, s in rows.items()} for c, rows in result["cells"].items()}
    summary["ted_vs_checklist"] = {k: v for k, v in result["ted_vs_checklist"].items() if k in ("n", "rho", "p", "by_model_and_temperature")}
    summary["rerun"] = result["rerun"]
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "report.md").write_text(report(result), encoding="utf-8", newline="\n")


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
        else:
            res = f"t0 {_pct(t['identity_t0'])}, t0.7 {_pct(t['identity_t07'])}, t1 {_pct(t['identity_t1'])}; all identical at t0: {t['check_t0_all_identical']}"
        p = _num(t.get("p"), 4) if "p" in t else "–"
        L.append(f"| {name} | {res} | {p} | {_num(t.get('p_holm'), 4) if 'p_holm' in t else '–'} | {'yes' if t.get('supported') else 'no'} |")
    L += ["", f"*{result['hypotheses']['note']}*", "", "**Robustness (O17), per-description rates:**", ""]
    for name, t in result["hypotheses"].items():
        if isinstance(t, dict) and "robustness" in t:
            L.append(f"- {name}: {t['robustness']['test']}, {t['robustness']['descriptions']} descriptions, p = {_num(t['robustness']['p'], 4)}")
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
    L += ["", f"*{th['pending']}*"]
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
    L += ["", "## Failures (every issue of the failing level, free mode)", ""]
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
    result = analyse(answers)
    write(result)
    print(f"{len(answers)} answers analysed; wrote {RESULTS.relative_to(ROOT)}/report.md, cells.csv, hypotheses.json, summary.json")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
