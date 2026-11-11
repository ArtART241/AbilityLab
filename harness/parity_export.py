"""Test data that keeps the C++ validator in the game equal to this one (spec §2.7).

Each line of data/validator_parity.jsonl holds one text and what the Python validator says
about it: the failing level, the issues (rule and path), the numbers it capped (path and new
value), the L3 verdict, its repairs, and the inside of a code fence. The automation test AbilityLab.Spell.Validator.Parity checks the C++
port against every line. Messages aren't compared; they only explain.

The texts come from three sources:
- every raw output in runs/ (real model mistakes),
- the valid fixtures after seeded random damage (mistakes models haven't made yet),
- hand-written edge cases of the JSON syntax.

The fixtures are development data, so none of this touches the evaluation corpus.

Usage:
    python -m harness.parity_export             write the file (needs runs/ for the real outputs)
"""

from __future__ import annotations

import copy
import json
import random
import sys
from pathlib import Path

from harness.dsl.fence import split_fence
from harness.dsl.salvage import salvage
from harness.dsl.validate import validate

ROOT = Path(__file__).resolve().parents[1]
PARITY_PATH = ROOT / "data" / "validator_parity.jsonl"
SEED = 20261105
DAMAGED_PER_FIXTURE = 40

EDGE_CASES = [
    "", " ", "null", "true", "12", "[]", "{}", '"text"', "{", "}", "[{}]",
    "NaN", "Infinity", "-Infinity", '{"name": NaN}', '{"a": -Infinity}',
    "01", "-", "1.", ".5", "1e", "1e5", "-0", "1E+2", "1e999",
    '{"a":1,}', "[1,]", '{"a" 1}', '{a:1}', "{'a':1}", '{"a":1} trailing', '{"a":1}}', 'x{"a":1}',
    '"unterminated', '"bad\\q"', '"\\u12"', '"\\ud83d\\ude00"', '"\\ud800"', '"line\nbreak"', '"tab\t"', '"\\u0041"',
    "﻿{}", "\t\r\n {} \n", "{}{}", "{} {}", "```json\n{}\n```", "```\n{}\n```\n", "text ```json\n{}\n```",
    '{"name":"a","name":"b"}', '{"Name":"a"}', '{"name":"a","Name":"b"}',
]

# the spell name is a free string, so this is where the length rules can be seen
NAME_TEMPLATE = '{"name":%s,"style":{"element":"fire"},"body":{"type":"self"}}'
NAME_CASES = ['""', '"a"', '"' + "x" * 40 + '"', '"' + "x" * 41 + '"', '"\\ud83d\\ude00"', '"' + "\U0001F600" * 40 + '"',
              '"' + "\U0001F600" * 41 + '"', "null", "5", "true", '["a"]']


def record(text: str) -> dict:
    result = validate(text)
    salvaged = salvage(text)
    body, had_fence = split_fence(text)
    return {
        "text": text,
        "level": result.level,
        "issues": sorted([i.rule, i.path] for i in result.issues),
        "capped": sorted([c.path, c.capped] for c in result.capped),
        "bodies": result.bodies,
        "l3": salvaged.valid,
        "l3_issues": sorted([i.rule, i.path] for i in salvaged.issues),
        "repairs": sorted([r.kind, r.path] for r in salvaged.repairs),
        "fence": body if had_fence else None,
    }


def _places(node, places=None) -> list[tuple]:
    """Every (container, key or index) in a program."""
    places = [] if places is None else places
    if isinstance(node, dict):
        for key, value in node.items():
            places.append((node, key))
            _places(value, places)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            places.append((node, index))
            _places(value, places)
    return places


def _damage(program: dict, rng: random.Random) -> None:
    container, key = rng.choice(_places(program))
    value = container[key]
    kind = rng.choice(["number", "delete", "unknown_key", "word", "empty_list", "empty_object", "null", "bool",
                       "case", "wrap", "repeat", "string", "tag", "event"])
    if kind == "number":
        container[key] = rng.choice([-1000, -0.5, 0, 0.05, 1000, 3.5, 1e6])
    elif kind == "delete":
        del container[key]
    elif kind == "unknown_key" and isinstance(container, dict):
        container["extra_" + rng.choice("abc")] = rng.choice([1, "x", [], {}])
    elif kind == "word":
        container[key] = rng.choice(["bogus", "FIRE", "hit", "zone", "start", "#12345", "#ABCDEF"])
    elif kind == "empty_list":
        container[key] = []
    elif kind == "empty_object":
        container[key] = {}
    elif kind == "null":
        container[key] = None
    elif kind == "bool":
        container[key] = rng.choice([True, False])
    elif kind == "case" and isinstance(container, dict):
        container[key.capitalize()] = container.pop(key)
    elif kind == "wrap":
        container[key] = [value]
    elif kind == "repeat" and isinstance(value, list) and value:
        container[key] = value + copy.deepcopy(value) * rng.randint(1, 8)
    elif kind == "string":
        container[key] = str(value)
    elif kind == "tag" and isinstance(value, dict):
        for tag in ("type", "effect", "kind", "select", "anchor"):
            if tag in value:
                value[tag] = rng.choice(["ray", "zone", "orb", "self", "burst", "damage", "kill", "ring", "cone",
                                         "occupants", "subject", "area", "nearest", "this", "seek", "projectile", "barrier"])
    elif kind == "event" and isinstance(container, dict) and str(key).startswith("on_"):
        # an event on a body that doesn't have it, the v0.3 form of v0.2's event_body
        new_key = rng.choice(["on_hit", "on_enter", "on_start", "on_every", "on_near", "on_stop", "on_recast"])
        if new_key not in container:
            container[new_key] = container.pop(key)


def _damaged_texts() -> list[str]:
    rng = random.Random(SEED)
    texts = []
    for path in sorted((ROOT / "data" / "fixtures").glob("*/*.json")):
        try:
            original = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            texts.append(path.read_text(encoding="utf-8"))
            continue
        texts.append(json.dumps(original, ensure_ascii=False))
        for _ in range(DAMAGED_PER_FIXTURE):
            program = copy.deepcopy(original)
            for _ in range(rng.randint(1, 3)):
                if program:
                    _damage(program, rng)
            text = json.dumps(program, ensure_ascii=False)
            wrapping = rng.random()
            if wrapping < 0.05:
                text = f"Here is your spell:\n{text}\nEnjoy!"
            elif wrapping < 0.1:
                text = f"```json\n{text}\n```"
            elif wrapping < 0.15:
                text = text[:rng.randrange(1, len(text))]
            texts.append(text)
    return texts


def _real_outputs() -> list[str]:
    texts = []
    for path in sorted((ROOT / "runs").glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                output = json.loads(line).get("output")
                if output is not None:
                    texts.append(output)
    return texts


def main() -> int:
    texts = EDGE_CASES + [NAME_TEMPLATE % name for name in NAME_CASES] + _real_outputs() + _damaged_texts()
    unique = list(dict.fromkeys(texts))
    with PARITY_PATH.open("w", encoding="utf-8", newline="\n") as out:
        for text in unique:
            out.write(json.dumps(record(text), ensure_ascii=True) + "\n")

    records = [json.loads(line) for line in PARITY_PATH.read_text(encoding="utf-8").splitlines()]
    rules = sorted({rule for r in records for rule, _ in r["issues"]})
    print(f"wrote {PARITY_PATH}: {len(records)} texts")
    print("valid:", sum(r["level"] is None for r in records), " L3 valid:", sum(r["l3"] for r in records))
    print("by level:", {level: sum(r["level"] == level for r in records) for level in ("L0", "L1", "L2")})
    print("rules seen:", rules)
    return 0


if __name__ == "__main__":
    sys.exit(main())
