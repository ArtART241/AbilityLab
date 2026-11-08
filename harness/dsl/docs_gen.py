"""Generate the prompt's language section (prompts/vocab_doc.md) from its template and vocab.py.

The prose is written by hand in prompts/vocab_doc.template.md, because it explains the language
to a model and has to read well. Every word list and number range in it is a placeholder,
filled in from vocab.py, so the prompt can't name a word or a range the schema doesn't have:
    <<ELEMENTS>>     a word list from vocab.py, written a|b|c
    <<speed>>        a range from vocab.NUMBERS, written 1..80, or "whole 2..8" for whole numbers
    <<MAX_ACTIONS>>  a number from vocab.py
The doc is part of every prompt, so every word costs tokens and time.

Usage:
    python -m harness.dsl.docs_gen           write prompts/vocab_doc.md
    python -m harness.dsl.docs_gen --check   exit 1 if the file is out of date
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from harness.dsl import vocab
from harness.dsl.vocab import Int

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
TEMPLATE_PATH = PROMPTS / "vocab_doc.template.md"
DOC_PATH = PROMPTS / "vocab_doc.md"
PLACEHOLDER = re.compile(r"<<([A-Za-z_]+)>>")


def describe_number(name: str) -> str:
    t = vocab.NUMBERS[name]
    span = f"{t.min:g}..{t.max:g}"
    return f"whole {span}" if isinstance(t, Int) else span


def describe(name: str) -> str:
    if name in vocab.NUMBERS:
        return describe_number(name)
    value = getattr(vocab, name, None)
    if name == "INCLUDES_CASTER":
        words = [f"`{w}`" for w in value]
        return ", ".join(words[:-1]) + " and " + words[-1]
    if isinstance(value, tuple) and all(isinstance(v, str) for v in value):
        return "|".join(value)
    if isinstance(value, int):
        return str(value)
    raise KeyError(f"unknown placeholder <<{name}>> in {TEMPLATE_PATH.name}")


def render() -> str:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    return PLACEHOLDER.sub(lambda m: describe(m.group(1)), template)


def main(argv: list[str]) -> int:
    text = render()
    if argv == ["--check"]:
        if not DOC_PATH.exists() or DOC_PATH.read_text(encoding="utf-8") != text:
            print(f"{DOC_PATH} is out of date; run python -m harness.dsl.docs_gen", file=sys.stderr)
            return 1
        return 0
    if argv:
        print("usage: python -m harness.dsl.docs_gen [--check]", file=sys.stderr)
        return 2
    DOC_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {DOC_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
