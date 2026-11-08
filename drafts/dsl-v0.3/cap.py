"""Caps numbers to their limits instead of rejecting the program (decided by Artem, 07.11.2026).

llama.cpp doesn't enforce decimal ranges (CAVEATS C-01), so a model can write `radius: 200`. Before
validation, every number outside its field's range is set to the nearest limit, and the change is
reported, so logs show it happened. Only numbers change: anything else that's wrong stays wrong.

The walk follows the schema to find each number's field. Where the schema offers alternatives
(oneOf), it takes the one the program names: same `type`, `kind`, `effect` or `select`, and all
required keys present. If none matches, that part is left alone and validation will reject it.
"""


def _resolve(schema, root):
    while "$ref" in schema:
        schema = root["$defs"][schema["$ref"].split("/")[-1]]
    return schema


def _matches(branch, value, root):
    branch = _resolve(branch, root)
    if not isinstance(value, dict) or branch.get("type") != "object":
        return False
    if any(key not in value for key in branch.get("required", [])):
        return False
    for key, sub in branch.get("properties", {}).items():
        sub = _resolve(sub, root)
        if key in value and "const" in sub and value[key] != sub["const"]:
            return False
        if key in value and "enum" in sub and value[key] not in sub["enum"]:
            return False
    if branch.get("additionalProperties") is False and not set(value) <= set(branch.get("properties", {})):
        return False
    return True


def _walk(value, schema, root, path, changes):
    schema = _resolve(schema, root)
    if "oneOf" in schema:
        for branch in schema["oneOf"]:
            if _matches(branch, value, root):
                return _walk(value, branch, root, path, changes)
        return value
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and schema.get("type") in ("number", "integer"):
        low, high = schema.get("minimum"), schema.get("maximum")
        capped = value
        if low is not None and value < low:
            capped = low
        if high is not None and value > high:
            capped = high
        if capped != value:
            changes.append({"path": path, "from": value, "to": capped})
        return capped
    if isinstance(value, dict) and "properties" in schema:
        for key, sub in schema["properties"].items():
            if key in value:
                value[key] = _walk(value[key], sub, root, f"{path}.{key}" if path else key, changes)
        return value
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            value[index] = _walk(item, schema["items"], root, f"{path}[{index}]", changes)
    return value


def cap_numbers(program, schema):
    """Caps out-of-range numbers in place. Returns the list of changes."""
    changes = []
    if isinstance(program, dict):
        _walk(program, schema, schema, "", changes)
    return changes
