"""E5, the runtime cost in the game (FF1): which descriptions the game builds.

    python -m harness.e5 draw            writes experiments/corpus/e5-descriptions.tsv
    python -m harness.e5 check <folder>  what a run (scripts/run-e5.ps1) wrote: per part how it ended,
                                         its settings and frame rate; per spell the verdict, the time,
                                         and whether the answer is E1's for the same model, words and seed

The plan asks for 10 descriptions from the corpus, a mix of all three levels (plan.md, E5).
DECISION (11.12.): drawn at random with the study's seed, 3 of level 1, 3 of level 2 and 4 of
level 3; level 3 gets the extra one because its spells are the longest, the hardest case for the
time limit T1. The file is what the game reads (-SpellE5=): id <tab> level <tab> description.
The run itself is scripts/run-e5.ps1.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / "experiments" / "corpus" / "descriptions.jsonl"
OUT = ROOT / "experiments" / "corpus" / "e5-descriptions.tsv"
SEED = 20261211
PER_LEVEL = {1: 3, 2: 3, 3: 4}


def draw(corpus: list[dict], seed: int = SEED) -> list[dict]:
    rng = random.Random(seed)
    chosen = []
    for level, count in PER_LEVEL.items():
        pool = sorted((d for d in corpus if d["level"] == level), key=lambda d: d["id"])
        chosen += sorted(rng.sample(pool, count), key=lambda d: d["id"])
    return chosen


def read_session(path: Path) -> dict:
    with path.open(encoding="utf-8", newline="") as f:
        return {row["key"]: row["value"] for row in csv.DictReader(f)}


def read_frames(path: Path, start: float, end: float) -> list[float]:
    times = []
    with path.open(encoding="utf-8") as f:
        next(f)
        for line in f:
            t, ms = line.split(",")
            if start < float(t) <= end:
                times.append(float(ms))
    return times


def e1_outputs(model_stem: str) -> dict:
    path = ROOT / "experiments" / "runs" / "E1" / f"E1__{model_stem}__constrained__t0.7.jsonl"
    if not path.exists():
        return {}
    records = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return {(r["description_id"], r["repetition"]): r["output"] for r in records}


def check(folder: Path) -> str:
    lines = []
    for session_path in sorted(folder.glob("*-session.csv")):
        label = session_path.name[: -len("-session.csv")]
        session = read_session(session_path)
        start, end = float(session.get("measure_start_s", 0) or 0), float(session.get("end_s", 0) or 0)
        frames = read_frames(folder / f"{label}-frames.csv", start, end) if start and end else []
        fps = len(frames) / (sum(frames) / 1000) if frames else 0
        slow = sum(ms > 1000 / 30 for ms in frames) / len(frames) if frames else 0
        lines.append(f"{label}: {session.get('end_reason', 'NOT FINISHED')}; cap {session.get('frame_cap')}, window {session.get('window')} "
                     f"mode {session.get('window_mode')}, vsync {session.get('vsync')}; {len(frames)} frames, {fps:.1f} fps, "
                     f"{100 * slow:.1f} % slower than 33 ms")
        spells = folder / f"{label}-spells.csv"
        if spells.exists():
            model_stem = label.split("__")[0]
            e1 = e1_outputs(model_stem)
            with spells.open(encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            same = 0
            for r in rows:
                expected = e1.get((r["description_id"], int(r["repetition"])))
                if expected is None:
                    match = "no E1 answer"
                elif expected == r["output"]:
                    match = "same as E1"
                else:
                    common = next((i for i, (a, b) in enumerate(zip(expected, r["output"])) if a != b), min(len(expected), len(r["output"])))
                    match = f"differs from E1 after {common} of {len(expected)} characters"
                same += expected == r["output"]
                lines.append(f"    {r['description_id']} rep {r['repetition']} seed {r['seed']}: {r['verdict']}, {float(r['total_s']):.1f} s, "
                             f"{float(r['tokens_per_s']):.1f} tokens/s, prompt {r['prompt_tokens']} + {r['cached_tokens']} cached, {float(r['fps']):.0f} fps while building "
                             f"({float(r['before_fps']):.0f} just before); {match}")
            if rows:
                lines.append(f"    median {statistics.median(float(r['total_s']) for r in rows):.1f} s; {same} of {len(rows)} the same as E1")
    for shared in sorted(folder.glob("usage-*-shared.csv")):
        with shared.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        peak = lambda key: max((float(r[key]) for r in rows if r[key]), default=0.0)
        lines.append(f"shared GPU memory, peak: llama-server {peak('llama_shared_mb'):.0f} MB, game {peak('game_shared_mb'):.0f} MB "
                     f"(dedicated peak {peak('llama_dedicated_mb'):.0f} and {peak('game_dedicated_mb'):.0f} MB), {len(rows)} samples")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["draw", "check"])
    parser.add_argument("folder", nargs="?", type=Path)
    args = parser.parse_args()
    if args.command == "check":
        print(check(args.folder))
        return
    corpus = [json.loads(line) for line in CORPUS.read_text(encoding="utf-8").splitlines() if line.strip()]
    chosen = draw(corpus)
    lines = [f"# E5 descriptions, drawn by harness/e5.py (seed {SEED}): id, level, description"]
    for d in chosen:
        text = " ".join(d["description"].split())  # one line, no tabs
        lines.append(f"{d['id']}\t{d['level']}\t{text}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}: " + ", ".join(d["id"] for d in chosen))


if __name__ == "__main__":
    main()
