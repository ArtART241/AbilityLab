"""Code fences around model output: the optional, deterministic fix before L0.

Chat models tend to wrap JSON in ```json ... ```, even when told not to (CAVEATS C-26). Whether
that counts as a failure is a question of evaluation, not of what the model generated, so it
is a parameter of the harness:

    REJECT  the output must be pure JSON (strict L0, spec §7.1)
    STRIP   one fence around the whole output is removed first

STRIP changes nothing else: text before or after the fence, or several fences, stay failures.
Those are the job of L3 (salvage). Stripping happens after generation, so one run can be
evaluated under both policies without calling the model again.
"""

from __future__ import annotations

import re

REJECT, STRIP = "reject", "strip"
FENCE_POLICIES = (REJECT, STRIP)

_FENCE = re.compile(r"\A\s*```[A-Za-z]*[ \t]*\r?\n(?P<body>.*?)\r?\n?[ \t]*```\s*\Z", re.DOTALL)


def split_fence(text: str) -> tuple[str, bool]:
    """(the text inside one enclosing fence, True), or (the text unchanged, False)."""
    match = _FENCE.match(text)
    if match is None or "```" in match.group("body"):
        return text, False
    return match.group("body"), True


def apply_policy(text: str, policy: str) -> tuple[str, bool]:
    """The text to validate under this policy, and whether the output had a fence at all."""
    body, had_fence = split_fence(text)
    return (body if policy == STRIP else text), had_fence
