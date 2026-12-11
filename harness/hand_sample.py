"""The hand-rated sample (experiments/decisions.md, O18): 60 castable answers from E1 for Artem to rate.

20 per level; on each level, 2 answers from every model and mode (5 models x 2 modes), each from a
different description where possible. Drawn with a fixed seed, so the draw can be repeated.

Writes into experiments/hand_rating/:
    sample.jsonl   what the rater sees: item number, description, the spell. Nothing about model,
                   mode or the checklist's verdict.
    key.jsonl      which answer each item is (run, description, repetition, level, model, mode,
                   correct by itself or repaired). For the analysis, not for the rater.
The ratings go to ratings.jsonl ({"item", "fits": true|false, "note"}), written by the rating page.

"Castable" (O14): correct by itself, else what salvage repairs, as the game does.

CLI:  python -m harness.hand_sample [--force]
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

from harness.dsl.salvage import salvage
from harness.dsl.validate import validate

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "experiments" / "runs"
CORPUS = ROOT / "experiments" / "corpus" / "descriptions.jsonl"
OUT = ROOT / "experiments" / "hand_rating"
SEED = 20261211
PER_CELL_AND_LEVEL = 2


def castable(output: str) -> tuple[dict | None, str | None]:
    """The program the game would cast, and how: "correct" by itself, "repaired" by salvage, or (None, None)."""
    result = validate(output)
    if result.valid:
        return result.program, "correct"
    repaired = salvage(output)
    if repaired.valid:
        return repaired.program, "repaired"
    return None, None


def _cell_parts(run_id: str) -> tuple[str, str]:
    _, model, mode, _ = run_id.split("__", 3)
    return model, mode


def draw(runs: Path = RUNS, corpus: Path = CORPUS, seed: int = SEED) -> tuple[list[dict], list[dict]]:
    """(sample, key): the blinded items and what each one is."""
    descriptions = {d["id"]: d for d in (json.loads(l) for l in corpus.read_text(encoding="utf-8").splitlines() if l.strip())}
    # candidates per (level, cell), in file order so the draw only depends on the seed
    candidates: dict[tuple[int, str], list[tuple[dict, dict, str]]] = defaultdict(list)
    for path in sorted((runs / "E1").glob("E1__*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            program, kind = castable(record["output"])
            if program is not None:
                candidates[(record["level"], record["run_id"])].append((record, program, kind))

    rng = random.Random(seed)
    picked: list[tuple[dict, dict, str]] = []
    for (level, run_id) in sorted(candidates):
        pool = candidates[(level, run_id)][:]
        rng.shuffle(pool)
        chosen, seen = [], set()
        for item in pool:  # different descriptions first
            if item[0]["description_id"] not in seen:
                chosen.append(item)
                seen.add(item[0]["description_id"])
            if len(chosen) == PER_CELL_AND_LEVEL:
                break
        for item in pool:  # if a cell has too few descriptions, fill up with other repetitions
            if len(chosen) == PER_CELL_AND_LEVEL:
                break
            if item not in chosen:
                chosen.append(item)
        picked += chosen
    rng.shuffle(picked)

    sample, key = [], []
    for number, (record, program, kind) in enumerate(picked, start=1):
        model, mode = _cell_parts(record["run_id"])
        sample.append({"item": number, "description": descriptions[record["description_id"]]["description"],
                       "program": program})
        key.append({"item": number, "run_id": record["run_id"], "description_id": record["description_id"],
                    "repetition": record["repetition"], "level": record["level"], "model": model, "mode": mode,
                    "castable": kind})
    return sample, key


def _write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    if (OUT / "ratings.jsonl").exists() and "--force" not in argv:
        print("ratings.jsonl exists: the sample is already being rated. Use --force to draw again anyway.")
        return 1
    sample, key = draw()
    OUT.mkdir(parents=True, exist_ok=True)
    _write(OUT / "sample.jsonl", sample)
    _write(OUT / "key.jsonl", key)
    levels = defaultdict(int)
    for k in key:
        levels[k["level"]] += 1
    print(f"drew {len(sample)} answers ({dict(sorted(levels.items()))} per level) into {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
