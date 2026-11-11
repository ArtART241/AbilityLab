"""A small matcher for the GBNF that grammar_gen.py writes, for tests only.

It answers one question: could the grammar produce exactly this text? With that, a test can
check that every fixture and few-shot answer is something constrained decoding can write, key
order included (v0.3.1). llama.cpp ships no grammar checker in our build, so this covers the
subset grammar_gen.py uses: literals, character classes, rule names, groups, alternatives, and
the suffixes ?, *, + and {m,n}. It is not a full GBNF parser.

Matching returns every position a part of the grammar can end at, memoised per position, so
alternatives don't need backtracking by hand.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache

TOKEN = re.compile(r'\s*(::=|"(?:[^"\\]|\\.)*"|\[(?:[^\]\\]|\\.)*\]|[A-Za-z0-9-]+|[()|?*+]|\{\d*,?\d*\})')


def _tokens(text: str) -> list[str]:
    tokens, pos = [], 0
    text = text.rstrip()
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise ValueError(f"can't read the grammar at: {text[pos:pos + 30]!r}")
        tokens.append(match.group(1))
        pos = match.end()
    return tokens


def _char_class(token: str):
    body = token[1:-1]
    negate = body.startswith("^")
    body = body[1:] if negate else body
    chars, i = [], 0
    while i < len(body):
        if body[i] == "\\":
            nxt = body[i + 1]
            if nxt == "x":
                chars.append(chr(int(body[i + 2:i + 4], 16)))
                i += 4
                continue
            chars.append({"t": "\t", "n": "\n", "r": "\r"}.get(nxt, nxt))
            i += 2
        else:
            chars.append(body[i])
            i += 1
    ranges, i = [], 0
    while i < len(chars):
        if i + 2 < len(chars) and chars[i + 1] == "-":
            ranges.append((chars[i], chars[i + 2]))
            i += 3
        else:
            ranges.append((chars[i], chars[i]))
            i += 1
    return ("class", negate, tuple(ranges))


class _Parser:
    def __init__(self, tokens: list[str]):
        self.tokens, self.pos = tokens, 0

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def alternatives(self):
        options = [self.sequence()]
        while self.peek() == "|":
            self.pos += 1
            options.append(self.sequence())
        return ("alt", tuple(options))

    def sequence(self):
        items = []
        while self.peek() not in (None, "|", ")"):
            items.append(self.item())
        return ("seq", tuple(items))

    def item(self):
        token = self.tokens[self.pos]
        self.pos += 1
        if token == "(":
            node = self.alternatives()
            assert self.tokens[self.pos] == ")"
            self.pos += 1
        elif token.startswith('"'):
            node = ("lit", json.loads(token))
        elif token.startswith("["):
            node = _char_class(token)
        else:
            node = ("ref", token)
        while self.peek() and (self.peek() in "?*+" or self.peek().startswith("{")):
            suffix = self.tokens[self.pos]
            self.pos += 1
            if suffix == "?":
                low, high = 0, 1
            elif suffix == "*":
                low, high = 0, None
            elif suffix == "+":
                low, high = 1, None
            else:
                parts = suffix[1:-1].split(",")
                low = int(parts[0] or 0)
                high = low if len(parts) == 1 else (int(parts[1]) if parts[1] else None)
            node = ("rep", node, low, high)
        return node


class Grammar:
    def __init__(self, text: str):
        self.rules = {}
        for line in text.splitlines():
            if line.strip():
                name, _, expr = line.partition(" ::= ")
                parser = _Parser(_tokens(expr))
                self.rules[name.strip()] = parser.alternatives()
                assert parser.peek() is None, line

    def accepts(self, text: str) -> bool:
        rules = self.rules

        @lru_cache(maxsize=None)
        def ends(node, pos: int) -> frozenset[int]:
            kind = node[0]
            if kind == "lit":
                return frozenset([pos + len(node[1])]) if text.startswith(node[1], pos) else frozenset()
            if kind == "class":
                if pos >= len(text):
                    return frozenset()
                inside = any(low <= text[pos] <= high for low, high in node[2])
                return frozenset([pos + 1]) if inside != node[1] else frozenset()
            if kind == "ref":
                return ends(rules[node[1]], pos)
            if kind == "alt":
                return frozenset().union(*(ends(option, pos) for option in node[1]))
            if kind == "seq":
                current = frozenset([pos])
                for item in node[1]:
                    current = frozenset().union(*(ends(item, p) for p in current)) if current else current
                return current
            if kind == "rep":
                _, inner, low, high = node
                result, current, count = set(), frozenset([pos]), 0
                if low == 0:
                    result |= current
                while current and (high is None or count < high):
                    current = frozenset().union(*(ends(inner, p) for p in current)) - (result if count >= low else set())
                    count += 1
                    if count >= low:
                        result |= current
                return frozenset(result)
            raise ValueError(kind)

        return len(text) in ends(rules["root"], 0)
