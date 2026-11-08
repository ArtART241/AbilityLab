"""Following a program through the schema: which alternative of a oneOf does it mean?

Used by capping (cap.py), salvage (salvage.py) and the validator's error messages
(validate.py), so all three agree on what a part of a program is.

A oneOf branch is recognised by its discriminators:
- its constant fields, e.g. "type": "zone", "effect": "damage", "select": "area";
- without those, its required fields with a word list, e.g. "anchor": wand_tip|caster|aim_point
  for a placement, against "anchor": "nearest" for the other kind;
- without those, its single required key, for the wrapped actions {"spawn": ...} and {"set_motion": ...}.
A part means a branch if it has every discriminator with an allowed value. Other keys don't
count, so a part with one wrong key still means its branch, and the error can point inside it.
"""

from __future__ import annotations

from typing import Any


def resolve(schema: dict, root: dict) -> dict:
    while "$ref" in schema:
        schema = root["$defs"][schema["$ref"].split("/")[-1]]
    return schema


def discriminators(branch: dict, root: dict) -> list[tuple[str, list | None]]:
    """(key, allowed values) pairs that identify a branch; None means "the key is there"."""
    branch = resolve(branch, root)
    props = branch.get("properties", {})
    found = [(k, [resolve(p, root)["const"]]) for k, p in props.items() if "const" in resolve(p, root)]
    if found:
        return found
    found = [(k, list(resolve(props[k], root)["enum"])) for k in branch.get("required", [])
             if "enum" in resolve(props[k], root)]
    if found:
        return found
    required = branch.get("required", [])
    return [(required[0], None)] if required else []


def means(branch: dict, value: Any, root: dict) -> bool:
    if not isinstance(value, dict):
        return False
    keys = discriminators(branch, root)
    return bool(keys) and all(k in value and (allowed is None or value[k] in allowed) for k, allowed in keys)


def meant_branch(schema: dict, value: Any, root: dict) -> dict | None:
    """The branch of a oneOf that the value means, resolved; None if it means none."""
    for branch in schema["oneOf"]:
        if means(branch, value, root):
            return resolve(branch, root)
    return None
