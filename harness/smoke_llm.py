"""Smoke test: model -> ability program -> validator, end to end.

Sends a few ability descriptions to a running llama-server, once without and
once with the JSON Schema as decoding constraint, validates every answer and
prints validity, latency and generation speed. Raw answers go to
results/smoke/ for inspection.

This is a pipeline check, not a measurement: no corpus, no repetitions,
no few-shot examples yet.

Usage: python -m harness.smoke_llm [--url http://127.0.0.1:8080]
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import requests

from harness.dsl.validate import load_schema, validate

DESCRIPTIONS = [
    "A fireball that flies forward and sets the first enemy it hits on fire.",
    "A healing aura around me that heals all allies nearby every second for a few seconds.",
    "A fireball that splits into three smaller fireballs when it hits something.",
]

SYSTEM_PROMPT = """You translate a player's description of a magic ability into a program for the game's ability language.
Answer with exactly one JSON object that conforms to this JSON Schema, and nothing else:

{schema}"""

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results" / "smoke"


def generate(url: str, description: str, constrained: bool, seed: int) -> dict:
    schema = load_schema()
    body = {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT.format(schema=json.dumps(schema))},
            {"role": "user", "content": description},
        ],
        "temperature": 0,
        "seed": seed,
        "max_tokens": 1024,
    }
    if constrained:
        body["response_format"] = {"type": "json_schema", "json_schema": {"name": "ability", "schema": schema}}

    start = time.perf_counter()
    response = requests.post(f"{url}/v1/chat/completions", json=body, timeout=300)
    latency = time.perf_counter() - start
    response.raise_for_status()
    data = response.json()

    choice = data["choices"][0]
    timings = data.get("timings", {})
    return {
        "description": description,
        "mode": "schema" if constrained else "free",
        "output": choice["message"]["content"],
        "finish_reason": choice.get("finish_reason"),
        "latency_s": round(latency, 3),
        "prompt_tokens": timings.get("prompt_n"),
        "output_tokens": timings.get("predicted_n"),
        "tokens_per_s": round(timings.get("predicted_per_second", 0), 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    requests.get(f"{args.url}/health", timeout=5).raise_for_status()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"smoke-{datetime.now():%Y%m%d-%H%M%S}.jsonl"

    print(f"{'mode':<7} {'valid':<6} {'layer':<9} {'latency':>8} {'tokens':>7} {'tok/s':>6}  description")
    with out_path.open("w", encoding="utf-8") as out:
        for description in DESCRIPTIONS:
            for constrained in (False, True):
                record = generate(args.url, description, constrained, args.seed)
                result = validate(record["output"])
                record["validation"] = result.to_dict()
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                print(
                    f"{record['mode']:<7} {str(result.valid):<6} {result.layer or '-':<9} "
                    f"{record['latency_s']:>7.2f}s {record['output_tokens'] or 0:>7} {record['tokens_per_s']:>6}  "
                    f"{description[:45]}"
                )
                for issue in result.issues:
                    print(f"        -> {issue.path}: {issue.message}")
    print(f"\nraw answers: {out_path}")


if __name__ == "__main__":
    main()
