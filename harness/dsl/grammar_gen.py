"""Turns the spell schema into a llama.cpp grammar (GBNF), with or without whitespace between JSON tokens.

Why: given a JSON schema, llama.cpp builds a grammar whose `space` rule allows spaces and line breaks
between tokens, and models use them: without few-shot examples, about half of what they write is
indentation. With `compact=True`, `space` is empty, so the only possible output is one line of compact JSON.

Covers the subset the schema uses: objects with fixed keys, written in the schema's order, where any
key may be optional (since v0.3.1 an optional key can come before a required one), arrays, enum, const, oneOf, $ref, strings (the name, hex colours),
numbers and integer ranges. Like llama.cpp, it doesn't enforce decimal ranges or uniqueItems.
The output is still validated against the schema afterwards.

Decided by Artem (08.11.2026): constrained decoding uses this grammar, sent instead of the schema.

Usage:
    python -m harness.dsl.grammar_gen           write schema/spell.gbnf
    python -m harness.dsl.grammar_gen --check   exit 1 if the file is out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

GRAMMAR_PATH = Path(__file__).resolve().parents[2] / "schema" / "spell.gbnf"

SPACE_COMPACT = '""'
SPACE_LLAMA = '| " " | "\\n" [ \\t]{0,20}'  # roughly llama.cpp's own rule, for comparison

PRIMITIVES = {
    "number": '("-"? ([0-9] | [1-9] [0-9]{0,15})) ("." [0-9]{1,16})? ([eE] [-+]? [0-9]{1,15})? space',
    "char": '[^"\\\\\\x7F\\x00-\\x1F] | "\\\\" (["\\\\/bfnrt] | "u" [0-9a-fA-F]{4})',
}


def literal(text):
    return json.dumps(text)  # a GBNF string literal uses the same escapes as JSON


class Grammar:
    def __init__(self, schema, compact=True):
        self.root_schema = schema
        self.rules = {"space": SPACE_COMPACT if compact else SPACE_LLAMA, **PRIMITIVES}

    def rule(self, name, make):
        name = name.replace("_", "-")
        if name not in self.rules:
            self.rules[name] = None  # placeholder against recursion
            self.rules[name] = make()
        return name

    def value(self, schema, hint):
        if "$ref" in schema:
            name = schema["$ref"].split("/")[-1]
            return self.rule(f"d-{name}", lambda: self.value(self.root_schema["$defs"][name], name))
        if "oneOf" in schema:
            return " | ".join(f"({self.value(branch, f'{hint}-{i}')})" for i, branch in enumerate(schema["oneOf"]))
        if "const" in schema:
            return f"{literal(json.dumps(schema['const']))} space"
        if "enum" in schema:
            return "(" + " | ".join(literal(json.dumps(v)) for v in schema["enum"]) + ") space"
        kind = schema.get("type")
        if kind == "object":
            return self.object(schema, hint)
        if kind == "array":
            item = self.rule(f"{hint}-item", lambda: self.value(schema["items"], f"{hint}-item"))
            more = schema["maxItems"] - 1
            return f'"[" space {item} ("," space {item}){{0,{more}}} "]" space'
        if kind == "integer":
            return "(" + " | ".join(literal(str(n)) for n in range(schema["minimum"], schema["maximum"] + 1)) + ") space"
        if kind == "number":
            return "number"
        if kind == "string":
            if schema.get("pattern") == "^#[0-9A-Fa-f]{6}$":
                return '"\\"#" [0-9A-Fa-f]{6} "\\"" space'
            return f'"\\"" char{{{schema.get("minLength", 0)},{schema.get("maxLength", 100)}}} "\\"" space'
        raise ValueError(f"not covered: {schema}")

    def object(self, schema, hint):
        props = schema["properties"]
        required = set(schema.get("required", []))
        keys = list(props)  # the schema's order, which is the order the model writes
        pair = {k: f'{literal(json.dumps(k))} space ":" space ({self.value(props[k], f"{hint}-{k}")})' for k in props}
        if not required:
            # every key optional: the first key written has no comma before it
            tails = []
            for i, k in enumerate(keys):
                rest = "".join(f' ("," space {pair[j]})?' for j in keys[i + 1:])
                tails.append(f"({pair[k]}{rest})")
            body = "(" + " | ".join(tails) + ")?"
        else:
            # optional keys before the first required one carry their comma after them, all others before
            first = next(i for i, k in enumerate(keys) if k in required)
            parts = [f'({pair[k]} "," space)?' for k in keys[:first]] + [pair[keys[first]]]
            for k in keys[first + 1:]:
                parts.append(f'"," space {pair[k]}' if k in required else f'("," space {pair[k]})?')
            body = " ".join(parts)
        return f'"{{" space {body} "}}" space'

    def build(self):
        root = self.value(self.root_schema, "spell")
        self.rules["root"] = root
        order = ["root"] + sorted(k for k in self.rules if k != "root")
        return "\n".join(f"{name} ::= {self.rules[name]}" for name in order) + "\n"


def build_grammar(schema: dict | None = None, compact: bool = True) -> str:
    if schema is None:
        from harness.dsl.schema_gen import build_schema
        schema = build_schema()
    return Grammar(schema, compact).build()


THINKING_END = "</think>"  # how Qwen, Nemotron and DeepSeek-style templates close their thinking


def with_thinking(grammar: str, end: str = THINKING_END) -> str:
    """The grammar for a model that thinks first: free text up to `end`, then the spell as before.

    Why: with thinking on, the chat template opens the thinking block itself, and a grammar applies
    from the first token on. With the plain grammar, the model writes the spell inside its thinking
    and the answer stays empty (tried with Qwen3.5-9B on 11.11.2026). llama.cpp's own grammar from
    the schema handles thinking, but it puts required keys first and allows whitespace, so thinking
    runs would differ from the others in two ways. A lazy grammar that starts at `end` made the model
    close its thinking at once.

    The thinking may contain anything except the first two characters of `end` in a row, so for
    "</think>" it can't write "</" before it's done. llama.cpp then splits the thinking from the
    answer as usual (reasoning_content). The tag depends on the model's chat template.
    """
    assert len(end) >= 2, end
    first, second = (c.replace("\\", "\\\\").replace("]", "\\]").replace("^", "\\^").replace("-", "\\-") for c in end[:2])
    spell = grammar.replace("root ::= ", "spell ::= ", 1)
    return (f"root ::= thought {literal(end)} [ \\n]* spell\n"
            f"thought ::= ([^{first}] | {literal(end[0])} [^{second}])*\n" + spell)


def main(argv: list[str]) -> int:
    text = build_grammar()
    if argv == ["--check"]:
        if not GRAMMAR_PATH.exists() or GRAMMAR_PATH.read_text(encoding="utf-8") != text:
            print(f"{GRAMMAR_PATH} is out of date; run python -m harness.dsl.grammar_gen", file=sys.stderr)
            return 1
        return 0
    if argv:
        print("usage: python -m harness.dsl.grammar_gen [--check]", file=sys.stderr)
        return 2
    GRAMMAR_PATH.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {GRAMMAR_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
