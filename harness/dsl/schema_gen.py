"""Generate the Spell DSL JSON Schema from vocab.py.

The depth limit is enforced structurally: every definition on the spawn path
(spell, trigger, action, spawn) exists once per level (spell_1, spell_2, ...),
and the deepest level's actions have no spawn. The schema therefore has no
recursive $ref, which both the depth guarantee and the grammar need.

Usage:
    python -m harness.dsl.schema_gen           write schema/spell.schema.json
    python -m harness.dsl.schema_gen --check   exit 1 if the file is out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from harness.dsl import vocab
from harness.dsl.vocab import (
    Bool, Enum, Field, Int, ListOf, Num, Ref, Struct, Text, Union, ValueType,
)

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "schema" / "spell.schema.json"


class _Generator:
    def __init__(self, max_depth: int):
        self.max_depth = max_depth
        self.defs: dict[str, Any] = {}

    # --- names --------------------------------------------------------------------

    def _def_name(self, name: str, level: int) -> str:
        return f"{name}_{level}" if name in vocab.DEPTH_SCOPED else name

    def ref(self, name: str, level: int) -> dict:
        def_name = self._def_name(name, level)
        if def_name not in self.defs:
            self.defs[def_name] = {}  # placeholder, guards against re-entry
            self.defs[def_name] = self._definition(name, level)
        return {"$ref": f"#/$defs/{def_name}"}

    # --- definitions ------------------------------------------------------------

    def _definition(self, name: str, level: int) -> dict:
        if name == "action":
            return self._action(level)
        item = vocab.DEFINITIONS[name]
        if isinstance(item, Union):
            return self._union(item)
        return self.struct(item, level)

    def _action(self, level: int) -> dict:
        variants = [self._variant_ref(vocab.EFFECT, v) for v in vocab.EFFECT.variants]
        variants.append(self.ref("set_motion_action", level))
        if level < self.max_depth:
            variants.append(self.ref("spawn_action", level))
        return {"oneOf": variants}

    def _union(self, union: Union) -> dict:
        schema: dict[str, Any] = {}
        if union.doc:
            schema["description"] = union.doc
        schema["oneOf"] = [self._variant_ref(union, v) for v in union.variants]
        return schema

    def _variant_ref(self, union: Union, variant: Struct) -> dict:
        def_name = f"{union.name}_{variant.name}"
        if def_name not in self.defs:
            self.defs[def_name] = self.struct(variant, level=0, tag=(union.tag, variant.name))
        return {"$ref": f"#/$defs/{def_name}"}

    def struct(self, struct: Struct, level: int, tag: tuple[str, str] | None = None) -> dict:
        properties: dict[str, Any] = {}
        required: list[str] = []
        if tag:
            properties[tag[0]] = {"const": tag[1]}
            required.append(tag[0])
        for field in struct.fields:
            properties[field.name] = self._field(field, level)
            if field.required:
                required.append(field.name)
        schema: dict[str, Any] = {"type": "object"}
        if struct.doc:
            schema["description"] = struct.doc
        schema["properties"] = properties
        schema["required"] = required
        schema["additionalProperties"] = False
        return schema

    def _field(self, field: Field, level: int) -> dict:
        schema = self.value(field.type, level)
        if field.doc:
            schema = {**schema, "description": field.doc}
        if field.default is not None:
            schema = {**schema, "default": field.default}
        return schema

    def value(self, t: ValueType, level: int) -> dict:
        if isinstance(t, Num):
            return {"type": "number", "minimum": t.min, "maximum": t.max}
        if isinstance(t, Int):
            return {"type": "integer", "minimum": t.min, "maximum": t.max}
        if isinstance(t, Enum):
            return {"enum": list(t.values)}
        if isinstance(t, Bool):
            return {"type": "boolean"}
        if isinstance(t, Text):
            schema = {"type": "string", "minLength": t.min_len, "maxLength": t.max_len}
            if t.pattern:
                schema["pattern"] = t.pattern
            return schema
        if isinstance(t, Ref):
            return self.ref(t.name, level + 1 if t.deeper else level)
        if isinstance(t, ListOf):
            schema = {"type": "array", "items": self.value(t.item, level),
                      "minItems": 1, "maxItems": t.max_items}
            if t.unique:
                schema["uniqueItems"] = True
            return schema
        raise TypeError(f"unknown value type: {t!r}")


def build_schema(max_depth: int = vocab.MAX_DEPTH) -> dict:
    """The full schema; the root is spell level 0, written inline."""
    gen = _Generator(max_depth)
    root = gen.struct(vocab.SPELL, level=0)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Spell",
        "description": (
            "Spell DSL v0.1, generated from harness/dsl/vocab.py - do not edit by hand. "
            f"Max nesting depth {max_depth}. Units: metres, seconds, m/s, degrees."
        ),
        **root,
        "$defs": dict(sorted(gen.defs.items())),
    }


def render(schema: dict) -> str:
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    text = render(build_schema())
    if argv == ["--check"]:
        if not SCHEMA_PATH.exists() or SCHEMA_PATH.read_text(encoding="utf-8") != text:
            print(f"{SCHEMA_PATH} is out of date; run python -m harness.dsl.schema_gen", file=sys.stderr)
            return 1
        return 0
    if argv:
        print("usage: python -m harness.dsl.schema_gen [--check]", file=sys.stderr)
        return 2
    SCHEMA_PATH.write_text(text, encoding="utf-8", newline="\n")  # LF, as .gitattributes stores JSON
    print(f"wrote {SCHEMA_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
