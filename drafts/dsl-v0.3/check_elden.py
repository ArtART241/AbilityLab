"""Checks the Elden Ring-style programs against the draft schema, with and without the extra vocabulary.

Run from the repo root: python drafts/dsl-v0.3/check_elden.py [model file]
With a model file: also starts llama-server and makes one constrained call per spell with the extended schema,
only to see that the grammar compiles and how fast it runs. The prompt doesn't describe the new words yet.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

import jsonschema
import requests

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

from harness.backends.llama_server import LlamaServerBackend  # noqa: E402
from harness.dsl.fence import split_fence  # noqa: E402
from harness.sampling import DEFAULT_SAMPLING  # noqa: E402
from schema_prototype import build_schema  # noqa: E402
from try_models import depth_of, has_effect, messages, potential_bodies  # noqa: E402


def check(program, validator):
    errors = list(validator.iter_errors(program))
    if errors:
        return "schema"
    if not has_effect(program["body"]):
        return "no_effect"
    return "budget" if potential_bodies(program["body"]) > 32 else "valid"


def main():
    base = build_schema(extended=False)
    wide = build_schema()
    print(f"schema: base {len(json.dumps(base))} bytes, {len(base['$defs'])} defs; extended {len(json.dumps(wide))} bytes, {len(wide['$defs'])} defs")
    base_check = jsonschema.Draft202012Validator(base)
    wide_check = jsonschema.Draft202012Validator(wide)
    spells = json.loads((HERE / "elden_breakdown.json").read_text(encoding="utf-8"))
    for name, pair in spells.items():
        print(f"{name}: today {check(pair['today'], base_check)}, depth {depth_of(pair['today']['body'])}; "
              f"extended {check(pair['extended'], wide_check)}, depth {depth_of(pair['extended']['body'])}, "
              f"bodies up to {potential_bodies(pair['extended']['body'])}; extended passes base schema: {check(pair['extended'], base_check) == 'valid'}")
    examples = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
    broken = [n for n, p in examples.items() if check(p, wide_check) != "valid"]
    print("examples invalid:", broken)

    if len(sys.argv) < 2:
        return
    model = sys.argv[1]
    command = [str(ROOT / "third_party/llama.cpp/b11669/llama-server.exe"), "--model", str(ROOT / "models" / model),
               "--n-gpu-layers", "99", "--ctx-size", "8192", "--parallel", "1", "--jinja", "--reasoning", "off",
               "--host", "127.0.0.1", "--port", "8080"]
    server = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            try:
                if requests.get("http://127.0.0.1:8080/health", timeout=2).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(1)
        backend = LlamaServerBackend()
        lines = (HERE / "depth2_descriptions.jsonl").read_text(encoding="utf-8").splitlines()
        items = [json.loads(line) for line in lines if line.strip()]
        for item in items:
            if item["id"] in spells:
                done = backend.generate(messages(item["description"], examples), wide, {**DEFAULT_SAMPLING, "seed": 42})
                try:
                    program = json.loads(split_fence(done.text)[0])
                except ValueError:
                    print(f"{item['id']}: NOT JSON, finish {done.finish_reason}, {done.total_s:.1f} s, {done.output_tokens} tokens: {done.text[:300]!r} ... {done.text[-200:]!r}", flush=True)
                    continue
                print(f"{item['id']}: {check(program, wide_check)}, {done.total_s:.1f} s, {done.output_tokens} tokens, {done.tokens_per_s:.0f} tok/s, depth {depth_of(program['body'])}", flush=True)
    finally:
        server.terminate()
        server.wait(timeout=30)


if __name__ == "__main__":
    main()
