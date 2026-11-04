"""Generate the vocabulary doc for the prompt (prompts/vocab_doc.md) from vocab.py.

Compact on purpose: this text is part of every prompt, so every word costs tokens and
latency. The field order is the order the grammar enforces (see vocab.py).

Usage:
    python -m harness.dsl.docs_gen           write prompts/vocab_doc.md
    python -m harness.dsl.docs_gen --check   exit 1 if the file is out of date
"""

from __future__ import annotations

import sys
from pathlib import Path

from harness.dsl import vocab
from harness.dsl.vocab import Bool, Enum, Field, Int, ListOf, Num, Ref, Struct, Text, Union, ValueType

DOC_PATH = Path(__file__).resolve().parents[2] / "prompts" / "vocab_doc.md"


def _type(t: ValueType) -> str:
    if isinstance(t, Num):
        return f"number {t.min:g}..{t.max:g}"
    if isinstance(t, Int):
        return f"integer {t.min}..{t.max}"
    if isinstance(t, Enum):
        return "|".join(t.values)
    if isinstance(t, Bool):
        return "true|false"
    if isinstance(t, Text):
        return "hex color like #FF7A1A" if t.pattern else f"text, up to {t.max_len} characters"
    if isinstance(t, Ref):
        return t.name
    if isinstance(t, ListOf):
        return f"list of ({_type(t.item)}), up to {t.max_items}"
    raise TypeError(f"unknown value type: {t!r}")


def _field(field: Field) -> str:
    text = f"{field.name}{'' if field.required else '?'}: {_type(field.type)}"
    notes = []
    if field.default is not None:
        default = str(field.default).lower() if isinstance(field.default, bool) else field.default
        notes.append(f"default {default}")
    if field.doc:
        notes.append(field.doc)
    return f"{text} ({'; '.join(notes)})" if notes else text


def _fields(struct: Struct) -> str:
    return "{ " + ", ".join(_field(f) for f in struct.fields) + " }" if struct.fields else ""


def _struct(struct: Struct) -> str:
    doc = f"  // {struct.doc}" if struct.doc else ""
    return f"**{struct.name}**: {_fields(struct)}{doc}"


def _union(union: Union) -> list[str]:
    doc = f" {union.doc}" if union.doc else ""
    lines = [f"**{union.name}**: an object whose `{union.tag}` is one of:{doc}"]
    for variant in union.variants:
        note = f"  // {variant.doc}" if variant.doc else ""
        lines.append(f"- `{variant.name}` {_fields(variant)}{note}".rstrip())
    return lines


def render() -> str:
    lines = [
        "# Spell language",
        "",
        "`field?` means optional. Leave optional fields out unless you need them. Units: metres, seconds, m/s, degrees.",
        "",
        _struct(vocab.SPELL),
        "",
        _struct(vocab.TRIGGER),
        "",
        "**action**: one of: an effect; `{ \"set_motion\": motion }`; `{ \"spawn\": { \"spell\": spell } }`",
        "",
    ]
    for definition in (vocab.BODY, vocab.EFFECT, vocab.EVENT, vocab.SHAPE, vocab.FORMATION, vocab.MOTION, vocab.PROPERTY):
        lines += _union(definition) + [""]
    for definition in (vocab.STYLE, vocab.PLACEMENT, vocab.OFFSET, vocab.SELECTOR, vocab.FILTER, vocab.MODIFIERS):
        lines += [_struct(definition)]
    return "\n".join(lines) + "\n"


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
    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOC_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {DOC_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
