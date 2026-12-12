"""E5, the runtime cost in the game (FF1): which descriptions the game builds.

    python -m harness.e5 draw            writes experiments/corpus/e5-descriptions.tsv
    python -m harness.e5 check <folder>  what a run (scripts/run-e5.ps1) wrote: per part how it ended,
                                         its settings and frame rate; per spell the verdict, the time,
                                         and whether the answer is E1's for the same model, words and seed

The plan asks for 10 descriptions from the corpus, a mix of all three levels (plan.md, E5).
DECISION (11.12.): drawn at random with the study's seed, 3 of level 1, 3 of level 2 and 4 of
level 3; level 3 gets the extra one because its spells are the longest, the hardest case for the
time limit T1. The file is what the game reads (-SpellE5=): id <tab> level <tab> description.
The run itself is scripts/run-e5.ps1. `load_run` and `frame_figures` read a run for the analysis
(`harness.analysis`: times, speed, frames, memory, thresholds T1, T2, T3, T5 and hypothesis H5).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
from collections import defaultdict
from datetime import datetime, timedelta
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


# --- the analysis of a run (used by harness.analysis) ------------------------------------------------

CAPS = (30, 60, 0)  # 0 = uncapped; H5's order: tokens per second fall from left to right
SLOW_MS = 1000 / 30  # "slower than 33 ms" (O3, T2): over two frames at 60 fps. Meaningless at cap 30,
                     # where every frame takes 33.3 ms and jitter puts many a hair over the line;
                     # T2 is judged at cap 60 only, and the report shows no share for cap 30.


def latest_run(runs: Path = ROOT / "experiments" / "runs" / "E5") -> Path | None:
    """The newest run folder with spells in it (scripts/run-e5.ps1 makes one per start)."""
    folders = sorted(p for p in runs.glob("*") if p.is_dir() and any(p.glob("*-spells.csv"))) if runs.exists() else []
    return folders[-1] if folders else None


def _label(label: str) -> tuple[str, int, str]:
    model, cap, kind = label.split("__")
    return model, 0 if cap == "capnone" else int(cap[3:]), kind


def _frames(path: Path) -> list[tuple[float, float]]:
    with path.open(encoding="utf-8") as f:
        next(f)
        return [(float(t), float(ms)) for t, ms in (line.split(",") for line in f if line.strip())]


def _window(frames: list[tuple[float, float]], start: float, end: float) -> list[float]:
    return [ms for t, ms in frames if start < t <= end]


def frame_figures(ms: list[float]) -> dict:
    """Median fps (1000 / median frame time), 99th percentile frame time, share of frames over SLOW_MS."""
    if not ms:
        return {"frames": 0, "fps_median": math.nan, "p99_ms": math.nan, "slow_share": math.nan}
    s = sorted(ms)
    return {"frames": len(s), "fps_median": 1000 / statistics.median(s), "p99_ms": s[min(len(s) - 1, int(0.99 * len(s)))],
            "slow_share": sum(x > SLOW_MS for x in s) / len(s)}


def load_run(folder: Path) -> dict:
    """Everything the analysis needs from one E5 run.

    spells:    one dict per spell (model, cap, level, description, repetition, seed, total_s,
               tokens_per_s, output_tokens, verdict, output, and the frame times while building
               and just before)
    baselines: (model or "game", cap) -> frame times of the idle part (the game alone, or next to
               a loaded, idle model)
    memory:    per model: peak dedicated memory of llama-server and of the game at the same moment,
               llama-server's shared memory (lowest and highest), the card's total (O10, O22)
    """
    spells, baselines, windows = [], {}, defaultdict(list)
    for session_path in sorted(folder.glob("*-session.csv")):
        label = session_path.name[: -len("-session.csv")]
        model, cap, kind = _label(label)
        session = read_session(session_path)
        if session.get("end_reason") not in ("baseline done", "all spells done"):
            continue
        frames = _frames(folder / f"{label}-frames.csv")
        start, end = float(session["measure_start_s"]), float(session["end_s"])
        local = datetime.strptime(session["measure_start_local"], "%Y-%m-%d %H:%M:%S.%f")
        windows[model].append((local, local + timedelta(seconds=end - start)))
        if kind == "idle":
            baselines[(model, cap)] = _window(frames, start, end)
            continue
        with (folder / f"{label}-spells.csv").open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                b0, b1, before = float(r["build_start_s"]), float(r["build_end_s"]), float(r["before_start_s"])
                spells.append({"model": model, "cap": cap, "level": int(r["level"]), "description": r["description_id"],
                               "repetition": int(r["repetition"]), "seed": int(r["seed"]), "total_s": float(r["total_s"]),
                               "tokens_per_s": float(r["tokens_per_s"]), "output_tokens": int(r["output_tokens"]),
                               "verdict": r["verdict"], "output": r["output"],
                               "building_ms": _window(frames, b0, b1), "before_ms": _window(frames, before, b0)})
    return {"folder": folder.name, "spells": spells, "baselines": baselines, "memory": _memory(folder, windows)}


def _memory(folder: Path, windows: dict) -> dict:
    shared = next(iter(sorted(folder.glob("usage-*-shared.csv"))), None)
    gpu = next(iter(sorted(folder.glob("usage-*-gpu.csv"))), None)
    if shared is None:
        return {}
    total = None
    if gpu is not None:
        with gpu.open(encoding="utf-8-sig", newline="") as f:
            row = next(csv.DictReader(f, skipinitialspace=True), None)
            total = float(row["memory.total [MiB]"]) if row else None
    with shared.open(encoding="utf-8", newline="") as f:
        rows = [(datetime.strptime(r["timestamp"], "%Y-%m-%d %H:%M:%S.%f"), r) for r in csv.DictReader(f)]
    out = {}
    for model, spans in windows.items():
        if model == "game":
            continue
        inside = [r for t, r in rows if any(a <= t <= b for a, b in spans) and r["llama_dedicated_mb"]]
        if not inside:
            continue
        num = lambda r, k: float(r[k]) if r[k] else 0.0
        out[model] = {"samples": len(inside), "card_mb": total,
                      "llama_dedicated_peak_mb": max(num(r, "llama_dedicated_mb") for r in inside),
                      "both_dedicated_peak_mb": max(num(r, "llama_dedicated_mb") + num(r, "game_dedicated_mb") for r in inside),
                      "llama_shared_min_mb": min(num(r, "llama_shared_mb") for r in inside),
                      "llama_shared_max_mb": max(num(r, "llama_shared_mb") for r in inside)}
    return out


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
