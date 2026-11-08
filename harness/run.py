"""Runs descriptions through a model and logs every call as one JSONL line.

    descriptions x backend x decoding mode x repetitions -> runs/<run id>.jsonl

Each line holds what the later analysis needs (spec §9): configuration, prompt hashes,
raw output, timings, validity per level and the canonical forms. Lines are written right
after each call, so a run that dies keeps what it had.

Usage:
    python -m harness.run data/dev/descriptions.jsonl --mode constrained --reps 3
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, TextIO

from harness.backends.api_stub import ApiBackend
from harness.backends.llama_server import LlamaServerBackend
from harness.dsl.canonical import canonical
from harness.dsl.fence import FENCE_POLICIES, REJECT, apply_policy
from harness.dsl.metrics import identity_rate
from harness.dsl.salvage import salvage
from harness.dsl.grammar_gen import GRAMMAR_PATH
from harness.dsl.validate import L1, load_schema, validate
from harness.prompt import dynamic_message, hash_of, static_messages

RUNS_DIR = Path(__file__).resolve().parents[1] / "runs"
FREE, CONSTRAINED = "free", "constrained"
from harness.sampling import DEFAULT_SAMPLING  # noqa: E402  (the game uses the same, export_game.py)


def load_descriptions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(output: str, fence_policy: str) -> dict:
    """The parts of a log record that follow from the raw output. Needs no model, so old logs can be re-evaluated."""
    text, had_fence = apply_policy(output, fence_policy)
    result = validate(text)
    salvaged = salvage(output)

    validity = result.to_dict()
    validity["levels"]["L3"] = salvaged.valid
    return {
        "fence_policy": fence_policy,
        "had_fence": had_fence,
        "validity": validity,
        "canonical": canonical_forms(result.program) if result.levels[L1] else None,  # they need a schema-valid program
        "salvage": {
            **salvaged.to_dict(),
            "canonical": canonical_forms(salvaged.program) if salvaged.valid else None,
        },
    }


def canonical_forms(program: dict) -> dict:
    return {
        "full": canonical(program),
        "stripped": canonical(program, strip_presentation=True),  # the main identity measure (spec §7.3)
        "masked": canonical(program, mask_numbers=True, strip_presentation=True),
    }


def run_one(backend, description: dict, mode: str, repetition: int, sampling: dict, run_id: str, fence_policy: str) -> dict:
    """One model call as a log record."""
    static = static_messages()
    dynamic = dynamic_message(description["description"], description.get("game_state"))
    # constrained: the grammar without whitespace (decided 08.11.2026); the schema only for L1
    grammar = GRAMMAR_PATH.read_text(encoding="utf-8") if mode == CONSTRAINED else None
    schema = load_schema() if mode == CONSTRAINED else None

    completion = backend.generate(static + [dynamic], schema, sampling, grammar=grammar)

    return {
        "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "backend": backend.name,
        **backend.info(),
        "mode": mode,
        "description_id": description["id"],
        "level": description.get("level"),
        "repetition": repetition,
        "sampling": sampling,
        "prompt_hash_static": hash_of(static),
        "prompt_hash_dynamic": hash_of(dynamic),
        "grammar_hash": hash_of(grammar) if grammar else None,
        "output": completion.text,
        "finish_reason": completion.finish_reason,
        "ttft_s": completion.ttft_s,
        "total_s": completion.total_s,
        "prompt_tokens": completion.prompt_tokens,
        "cached_tokens": completion.cached_tokens,
        "output_tokens": completion.output_tokens,
        "tokens_per_s": completion.tokens_per_s,
        "prompt_ms": completion.prompt_ms,
        "reasoning_chars": completion.reasoning_chars,
        # cold: the static prefix had to be processed; warm: it came from the prompt cache
        "cold": not completion.cached_tokens,
        **evaluate(completion.text, fence_policy),
    }


def run(backend, descriptions: Iterable[dict], modes: list[str], reps: int, sampling: dict, seed: int, run_id: str, out: TextIO, fence_policy: str = REJECT) -> list[dict]:
    """All combinations, in the order: description, mode, repetition."""
    records = []
    for description in descriptions:
        for mode in modes:
            for repetition in range(reps):
                call_sampling = {**sampling, "seed": seed + repetition}
                record = run_one(backend, description, mode, repetition, call_sampling, run_id, fence_policy)
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
                records.append(record)
                print(
                    f"{description['id']:<14} {mode:<11} rep {repetition}  "
                    f"{_verdict(record):<28} {record['total_s']:>6.1f} s  {record['output_tokens'] or 0:>5} tok",
                    flush=True,
                )
    return records


def _verdict(record: dict) -> str:
    validity = record["validity"]
    if validity["valid"]:
        return "valid"
    return f"{validity['level']} {validity['issues'][0]['rule']}"[:28]


def summarize(records: list[dict]) -> str:
    lines = []
    for mode in sorted({r["mode"] for r in records}):
        subset = [r for r in records if r["mode"] == mode]
        share = lambda level: sum(1 for r in subset if r["validity"]["levels"][level]) / len(subset)
        warm = [r for r in subset if not r["cold"]]
        fenced = sum(1 for r in subset if r.get("had_fence"))
        policy = subset[0].get("fence_policy", REJECT)
        lines.append(
            f"{mode} (fence {policy}, {fenced} fenced): {len(subset)} calls  L0 {share('L0'):.0%}  L1 {share('L1'):.0%}  L2 {share('L2'):.0%}  L3 {share('L3'):.0%}  "
            f"median {statistics.median(r['total_s'] for r in subset):.1f} s "
            f"(warm TTFT {statistics.median(r['ttft_s'] for r in warm if r['ttft_s'] is not None) if warm else 0:.2f} s), "
            f"{statistics.median(r['output_tokens'] or 0 for r in subset):.0f} output tokens, "
            f"prompt {max((r['prompt_tokens'] or 0) + (r['cached_tokens'] or 0) for r in subset)} tokens"
        )
        # how consistent are repeated runs of one description, among the schema-valid ones
        groups = defaultdict(list)
        for record in subset:
            if record["validity"]["levels"]["L1"]:
                groups[record["description_id"]].append(json.loads(record["canonical"]["stripped"]))
        if groups:
            rates = [identity_rate(programs) for programs in groups.values() if len(programs) > 1]
            if rates:
                lines.append(f"  identity (stripped): mean {statistics.mean(rates):.0%} over {len(rates)} descriptions")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("descriptions", type=Path)
    parser.add_argument("--backend", choices=["llama", "api"], default="llama")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--mode", choices=[FREE, CONSTRAINED, "both"], default="both")
    parser.add_argument("--fence", choices=FENCE_POLICIES, default=REJECT,
                        help="reject: output must be pure JSON; strip: remove one code fence around it first")
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--temperature", type=float, default=DEFAULT_SAMPLING["temperature"])
    parser.add_argument("--top-p", type=float, default=DEFAULT_SAMPLING["top_p"])
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_SAMPLING["max_tokens"])
    args = parser.parse_args(argv)

    backend = LlamaServerBackend(args.url) if args.backend == "llama" else ApiBackend()
    info = backend.info()
    print(f"model: {info.get('model_file')} ({info.get('quantisation')}), context {info.get('context_size')}", flush=True)

    modes = [FREE, CONSTRAINED] if args.mode == "both" else [args.mode]
    sampling = {"temperature": args.temperature, "top_p": args.top_p, "max_tokens": args.max_tokens}
    model_name = Path(info.get("model_file") or "model").stem
    run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{model_name}"

    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RUNS_DIR / f"{run_id}.jsonl"
    started = time.perf_counter()
    with out_path.open("w", encoding="utf-8") as out:
        records = run(backend, load_descriptions(args.descriptions), modes, args.reps, sampling, args.seed, run_id, out, args.fence)

    print(f"\n{summarize(records)}\n\n{len(records)} calls in {time.perf_counter() - started:.0f} s, log: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
