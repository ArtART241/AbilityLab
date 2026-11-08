"""Turns the draft schema into a llama.cpp grammar (GBNF), with or without whitespace between JSON tokens.

Why: given a JSON schema, llama.cpp builds a grammar whose `space` rule allows spaces and line breaks
between tokens, and models use them: without few-shot examples, about half of what they write is
indentation. With `compact=True`, `space` is empty, so the only possible output is one line of compact JSON.

Covers the subset the draft schema uses: objects with fixed keys (required first, then optional, in
order, as llama.cpp emits them), arrays, enum, const, oneOf, $ref, strings (the name, hex colours),
numbers and integer ranges. Like llama.cpp, it doesn't enforce decimal ranges or uniqueItems.
The output is still validated against the schema afterwards.

Usage: python drafts/dsl-v0.3/gbnf.py   writes spell.compact.gbnf next to this file
"""

import json
from pathlib import Path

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
        required = [k for k in props if k in schema.get("required", [])]
        optional = [k for k in props if k not in required]
        pair = {k: f'{literal(json.dumps(k))} space ":" space ({self.value(props[k], f"{hint}-{k}")})' for k in props}
        parts = [pair[k] for k in required]
        body = ' "," space '.join(parts)
        if optional:
            # optional keys in order, each may be left out; after a required key each needs a comma
            if required:
                body += "".join(f' ("," space {pair[k]})?' for k in optional)
            else:
                # no required key: the first key written has no comma before it
                tails = []
                for i, k in enumerate(optional):
                    rest = "".join(f' ("," space {pair[j]})?' for j in optional[i + 1:])
                    tails.append(f"({pair[k]}{rest})")
                body = "(" + " | ".join(tails) + ")?"
        return f'"{{" space {body} "}}" space'

    def build(self):
        root = self.value(self.root_schema, "spell")
        self.rules["root"] = root
        order = ["root"] + sorted(k for k in self.rules if k != "root")
        return "\n".join(f"{name} ::= {self.rules[name]}" for name in order) + "\n"


def build_grammar(schema, compact=True):
    return Grammar(schema, compact).build()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from schema_prototype import build_schema
    text = build_grammar(build_schema())
    (Path(__file__).parent / "spell.compact.gbnf").write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(text)} bytes, {text.count(' ::= ')} rules")
