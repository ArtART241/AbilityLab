"""Builds the chat messages for a model call (spec §2, §9).

The static part comes first and is byte-identical in every call: system instructions,
vocabulary doc, few-shot examples. Only the last message changes. That lets the server
reuse its prompt cache, which is what the cold/warm comparison for FF1 measures.

Prompting is held fixed across all configurations: few-shot, no chain of thought,
no repair loop (spec §2).
"""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = ROOT / "prompts"
FIXTURES = ROOT / "data" / "fixtures" / "valid"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def compact_json(program: dict) -> str:
    """One line, keys in their given order: the fixtures use the order the grammar enforces (CAVEATS C-12)."""
    return json.dumps(program, separators=(",", ":"), ensure_ascii=False)


@lru_cache(maxsize=1)
def _static_messages() -> tuple[tuple[str, str], ...]:
    system = _read(PROMPTS / "system.md").strip() + "\n\n" + _read(PROMPTS / "vocab_doc.md").strip()
    messages = [("system", system)]
    for example in json.loads(_read(PROMPTS / "fewshot.json")):
        program = json.loads(_read(FIXTURES / f"{example['fixture']}.json"))
        messages.append(("user", example["description"]))
        messages.append(("assistant", compact_json(program)))
    return tuple(messages)


def static_messages() -> list[dict]:
    return [{"role": role, "content": content} for role, content in _static_messages()]


def dynamic_message(description: str, game_state: dict | None = None) -> dict:
    content = description
    if game_state:
        content = f"Game state: {compact_json(game_state)}\n\n{description}"
    return {"role": "user", "content": content}


def build_messages(description: str, game_state: dict | None = None) -> list[dict]:
    return static_messages() + [dynamic_message(description, game_state)]


def hash_of(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
