"""Tries the v0.3 draft on development descriptions, with the design of the first comparison of four models.

Run from the repo root:
    python drafts/dsl-v0.3/try_models.py                                only checks the examples, prints sizes
    python drafts/dsl-v0.3/try_models.py --set dev <model files...>     dev set, constrained and free
    python drafts/dsl-v0.3/try_models.py --set depth2 <model files...>  spells that need depth 2, constrained

Numbers out of range are capped before validation (cap.py) and listed in the log as "capped".
Constrained mode sends gbnf.py's grammar without whitespace (decided 08.11.); --whitespace sends the schema instead.
Logs go to runs/draft-v03-step2-<set>-<model>.jsonl. Development data for a draft. Not a measurement.
The depth2 set includes the Elden Ring-style spells, except the sword (sorcery1), which is out of scope for now.
Step 1 used build_schema(extended=False), system_step1.md, examples_step1.json, and left out all Elden Ring-style spells.
"""

import argparse
import json
import math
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

from harness.backends.llama_server import LlamaServerBackend, parse_stream  # noqa: E402
from gbnf import build_grammar  # noqa: E402
from harness.dsl.fence import split_fence  # noqa: E402
from harness.sampling import DEFAULT_SAMPLING  # noqa: E402
from cap import cap_numbers  # noqa: E402
from schema_prototype import build_schema  # noqa: E402

FEWSHOT = [
    ("A fire bolt that explodes where it hits: it hurts everything nearby, throws it away and breaks what can be broken.", "bombarda"),
    ("Pull the object I'm looking at to me.", "accio"),
    ("A blue shield right in front of me that moves with me and blocks incoming spells for four seconds.", "protego"),
    ("Breathe a short cone of fire that sets everything in front of me ablaze.", "incendio"),
    ("Throw a trap that lands and stays for ten seconds. When someone steps on it, it fires three homing sparks at enemies.", "spark_trap"),
    ("A frost sentinel floating where I aim for twenty seconds. Every two seconds it fires a homing bolt, and wherever a bolt hits it leaves an icy patch that slows anyone who walks in.", "frost_sentinel"),
]
SETS = {"dev": ROOT / "data/dev/descriptions.jsonl", "depth2": HERE / "depth2_descriptions.jsonl"}
SEEDS = (42, 43, 44)  # as harness.run does with its default seed and 3 repetitions
ENTITY_BUDGET = 32
URL = "http://127.0.0.1:8080"


def compact(program):
    return json.dumps(program, separators=(",", ":"), ensure_ascii=False)


def messages(description, examples, fewshot=FEWSHOT):
    result = [{"role": "system", "content": (HERE / "system.md").read_text(encoding="utf-8").strip()}]
    for text, name in fewshot:
        result += [{"role": "user", "content": text}, {"role": "assistant", "content": compact(examples[name])}]
    return result + [{"role": "user", "content": description}]


def generate(backend, messages_, schema, sampling, grammar=None):
    """With a grammar (gbnf.py), sends it in place of the schema: llama-server then uses it as it is."""
    if grammar is None:
        return backend.generate(messages_, schema, sampling)
    body = {"messages": messages_, "stream": True, "cache_prompt": True, "grammar": grammar, **sampling}
    started = time.perf_counter()
    with requests.post(f"{backend.url}/v1/chat/completions", json=body, stream=True, timeout=backend.timeout_s) as response:
        response.raise_for_status()
        return parse_stream(response.iter_lines(), started)


def events(body):
    """(field name, value, its actions) for every event on a body."""
    for key, value in body.items():
        if key.startswith("on_"):
            yield key, value, value if isinstance(value, list) else value.get("do", [])


def depth_of(body):
    deepest = 0
    for _, _, actions in events(body):
        for action in actions:
            if "spawn" in action:
                deepest = max(deepest, 1 + depth_of(action["spawn"]))
    return deepest


def lifespan(body):
    kind = body["type"]
    if kind == "zone":
        return body["duration"]
    if kind in ("orb", "barrier"):
        return body["lifetime"]
    if kind == "projectile":
        return body.get("lifetime", body.get("max_range", 100) / body["speed"])
    return 0


def firings(key, value, body):
    if key == "on_every":
        return math.floor(lifespan(body) / value["interval"] + 1e-9)
    if key == "on_hit" and body["type"] == "projectile":
        return 1 + body.get("pierce", 0) + body.get("bounce", 0)
    return 1


def potential_bodies(body):
    """Port of v0.2's _potential_bodies: an upper bound, `on_enter` counts once."""
    instances = body.get("formation", {}).get("count", 1)
    own = 0 if body["type"] == "self" else instances
    spawned = 0
    for key, value, actions in events(body):
        per_firing = sum(potential_bodies(a["spawn"]) for a in actions if "spawn" in a)
        spawned += firings(key, value, body) * per_firing
    return own + instances * spawned


def has_effect(body):
    """Remaining L2: a body that does nothing and shows nothing."""
    if body["type"] == "barrier" or "light" in body:
        return True
    return any(actions for _, _, actions in events(body))


def verdict(text, validator, capped=None):
    """capped: a list that receives the numbers cap_numbers changed, before validation."""
    try:
        program = json.loads(text)
    except ValueError:
        return "L0", ["parse"], None
    changes = cap_numbers(program, validator.schema)
    if capped is not None:
        capped.extend(changes)
    errors = list(validator.iter_errors(program))
    if errors:
        return "L1", sorted({e.validator for e in errors}), None
    rules = []
    if not has_effect(program["body"]):
        rules.append("no_effect")
    if potential_bodies(program["body"]) > ENTITY_BUDGET:
        rules.append("entity_budget")
    return ("L2", rules, program) if rules else ("valid", [], program)


def check_examples(schema, examples):
    validator = jsonschema.Draft202012Validator(schema)
    bad = 0
    for name, program in examples.items():
        level, rules, _ = verdict(compact(program), validator)
        if level != "valid":
            bad += 1
            print("INVALID", name, level, rules)
        elif name in ("spark_trap", "frost_sentinel"):
            print(f"{name}: depth {depth_of(program['body'])}, up to {potential_bodies(program['body'])} bodies")
    print(f"examples: {len(examples)}, invalid: {bad}")
    return validator


def run_model(model, schema, validator, examples, descriptions, modes, set_name, fewshot=FEWSHOT, tag="step2", grammar=None):
    command = [str(ROOT / "third_party/llama.cpp/b11669/llama-server.exe"), "--model", str(ROOT / "models" / model),
               "--n-gpu-layers", "99", "--ctx-size", "8192", "--parallel", "1", "--jinja", "--reasoning", "off",
               "--host", "127.0.0.1", "--port", "8080"]
    server = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            try:
                if requests.get(f"{URL}/health", timeout=2).ok:
                    break
            except requests.RequestException:
                pass
            time.sleep(1)
        backend = LlamaServerBackend(url=URL)
        log = ROOT / "runs" / f"draft-v03-{tag}-{set_name}-{model.removesuffix('.gguf')}.jsonl"
        with log.open("w", encoding="utf-8") as out:
            for mode in modes:
                for item in descriptions:
                    for seed in SEEDS:
                        done = generate(backend, messages(item["description"], examples, fewshot),
                                        schema if mode == "constrained" else None,
                                        {**DEFAULT_SAMPLING, "seed": seed},
                                        grammar if mode == "constrained" else None)
                        capped = []
                        level, rules, program = verdict(split_fence(done.text)[0], validator, capped)
                        out.write(json.dumps({
                            "model": model, "mode": mode, "id": item["id"], "level": item.get("level"), "seed": seed,
                            "text": item["description"], "path": item.get("path"), "verdict": level, "rules": rules,
                            "capped": capped,
                            "depth": depth_of(program["body"]) if program else None, "output": done.text,
                            "output_tokens": done.output_tokens, "tokens_per_s": done.tokens_per_s,
                            "total_s": done.total_s, "ttft_s": done.ttft_s, "prompt_tokens": done.prompt_tokens,
                            "cached_tokens": done.cached_tokens, "finish": done.finish_reason,
                        }, ensure_ascii=False) + "\n")
                        out.flush()
        print("done", set_name, model, flush=True)
    finally:
        server.terminate()
        server.wait(timeout=30)
        time.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--set", choices=SETS, default="dev")
    parser.add_argument("--no-examples", action="store_true", help="no few-shot examples, constrained only")
    parser.add_argument("--whitespace", action="store_true",
                        help="constrained mode sends the schema, as before 08.11.; default is gbnf.py's grammar without whitespace")
    parser.add_argument("--limit", type=int, help="only the first N descriptions, for a quick check")
    parser.add_argument("--tag", default="step2", help="names the log: runs/draft-v03-<tag>-<set>-<model>.jsonl")
    parser.add_argument("models", nargs="*")
    args = parser.parse_args()
    examples = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
    schema = build_schema()
    validator = check_examples(schema, examples)
    print("schema bytes (compact):", len(json.dumps(schema)), flush=True)
    lines = SETS[args.set].read_text(encoding="utf-8").splitlines()
    descriptions = [json.loads(line) for line in lines if line.strip()]
    descriptions = [item for item in descriptions if item["id"] != "elden_ring_sorcery1"][:args.limit]
    print("descriptions:", len(descriptions), flush=True)
    modes = ("constrained", "free") if args.set == "dev" and not args.no_examples else ("constrained",)
    fewshot = [] if args.no_examples else FEWSHOT
    for model in args.models:
        run_model(model, schema, validator, examples, descriptions, modes, args.set, fewshot,
                  args.tag + ("-noexamples" if args.no_examples else ""),
                  None if args.whitespace else build_grammar(schema))


if __name__ == "__main__":
    main()
