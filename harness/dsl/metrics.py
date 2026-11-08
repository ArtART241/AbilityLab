"""Consistency metrics between Spell DSL programs (spec §7.3, FF2).

All functions take schema-valid programs and compare their canonical forms, so
they only count real differences. strip_presentation=True ignores names and looks;
see canonical.py.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable

from apted import APTED, Config

from harness.dsl.canonical import canonical, canonical_form

# Fields whose string values are free text or looks, not vocabulary
_NOT_VOCABULARY = {"name", "color"}


# --- exact match ----------------------------------------------------------------------

def exact_match(a: dict, b: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> bool:
    return canonical(a, mask_numbers, strip_presentation) == canonical(b, mask_numbers, strip_presentation)


def identity_rate(programs: Iterable[dict], mask_numbers: bool = False, strip_presentation: bool = False) -> float:
    """Share of runs that equal the most frequent canonical form (1.0 = all identical)."""
    counts = Counter(canonical(p, mask_numbers, strip_presentation) for p in programs)
    total = sum(counts.values())
    return counts.most_common(1)[0][1] / total if total else 0.0


# --- tree edit distance -----------------------------------------------------------------

@dataclass
class _Node:
    label: str
    children: list["_Node"] = field(default_factory=list)


class _Costs(Config):
    """Insert, delete and rename all cost 1 (the package's defaults for the first two)."""

    def rename(self, node1: _Node, node2: _Node) -> int:
        return 0 if node1.label == node2.label else 1

    def children(self, node: _Node) -> list[_Node]:
        return node.children


def _to_tree(label: str, value: Any) -> _Node:
    """dict -> a node with one child per key; list -> a node with one child per item; else a leaf."""
    if isinstance(value, dict):
        return _Node(label, [_to_tree(key, value[key]) for key in sorted(value)])
    if isinstance(value, list):
        return _Node(label, [_to_tree("item", item) for item in value])
    return _Node(label, [_Node(repr(value))])


def _size(node: _Node) -> int:
    return 1 + sum(_size(child) for child in node.children)


def tree_edit_distance(a: dict, b: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> int:
    """How many node edits turn one program into the other (ordered trees, APTED)."""
    tree_a = _to_tree("spell", canonical_form(a, mask_numbers, strip_presentation))
    tree_b = _to_tree("spell", canonical_form(b, mask_numbers, strip_presentation))
    return APTED(tree_a, tree_b, _Costs()).compute_edit_distance()


def normalized_tree_edit_distance(a: dict, b: dict, mask_numbers: bool = False, strip_presentation: bool = False) -> float:
    """Tree edit distance divided by the larger tree's size: 0 = identical, 1 = nothing in common."""
    size_a = _size(_to_tree("spell", canonical_form(a, mask_numbers, strip_presentation)))
    size_b = _size(_to_tree("spell", canonical_form(b, mask_numbers, strip_presentation)))
    return tree_edit_distance(a, b, mask_numbers, strip_presentation) / max(size_a, size_b)


# --- vocabulary overlap -----------------------------------------------------------------

def vocabulary_terms(program: dict) -> set[str]:
    """The DSL words a program uses: "key=value" for words, "key" for events and wrapper actions."""
    terms: set[str] = set()

    def visit(node: Any, key: str | None) -> None:
        if isinstance(node, dict):
            for child_key, value in node.items():
                if child_key in ("spawn", "set_motion") or child_key.startswith("on_"):
                    terms.add(child_key)
                visit(value, child_key)
        elif isinstance(node, list):
            for item in node:
                visit(item, key)
        elif isinstance(node, str) and key not in _NOT_VOCABULARY:
            terms.add(f"{key}={node}")

    visit(canonical_form(program), None)
    return terms


def jaccard(a: dict, b: dict) -> float:
    """Shared vocabulary terms divided by all terms: 1 = same words, 0 = none shared."""
    terms_a, terms_b = vocabulary_terms(a), vocabulary_terms(b)
    union = terms_a | terms_b
    return len(terms_a & terms_b) / len(union) if union else 1.0
