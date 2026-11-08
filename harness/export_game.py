"""Writes the files the game reads at runtime into AbilityLab/Content/SpellData.

The packaged game can't reach schema/ or prompts/, so it gets generated copies inside the
Unreal project, staged as loose files (DefaultGame.ini). The same schema and prompt as in the
harness, so the game asks the model exactly what the experiments ask (spec §2).

    spell.schema.json  the generated schema, for L1
    spell.gbnf         the grammar for constrained decoding, without whitespace (decided 08.11.2026)
    runtime.json       the static prompt messages, sampling and the entity budget

Usage:
    python -m harness.export_game           write the files
    python -m harness.export_game --check   exit 1 if they are out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from harness.dsl import vocab
from harness.dsl.grammar_gen import build_grammar
from harness.dsl.schema_gen import build_schema, render
from harness.prompt import hash_of, static_messages
from harness.sampling import DEFAULT_SAMPLING

GAME_DATA = Path(__file__).resolve().parents[1] / "AbilityLab" / "Content" / "SpellData"


def game_files() -> dict[str, str]:
    static = static_messages()
    runtime = {
        "prompt_hash_static": hash_of(static),
        "entity_budget": vocab.ENTITY_BUDGET,
        "includes_caster": list(vocab.INCLUDES_CASTER),  # decision 8, an engine rule
        "sampling": DEFAULT_SAMPLING,
        "messages": static,
    }
    return {
        "spell.schema.json": render(build_schema()),
        "spell.gbnf": build_grammar(),
        "runtime.json": json.dumps(runtime, indent=2, ensure_ascii=False) + "\n",
    }


def stale_files() -> list[str]:
    return [name for name, text in game_files().items()
            if not (GAME_DATA / name).exists() or (GAME_DATA / name).read_text(encoding="utf-8") != text]


def main(argv: list[str]) -> int:
    if argv == ["--check"]:
        stale = stale_files()
        if stale:
            print(f"out of date in {GAME_DATA}: {stale}; run python -m harness.export_game", file=sys.stderr)
            return 1
        return 0
    if argv:
        print("usage: python -m harness.export_game [--check]", file=sys.stderr)
        return 2
    GAME_DATA.mkdir(parents=True, exist_ok=True)
    for name, text in game_files().items():
        (GAME_DATA / name).write_text(text, encoding="utf-8", newline="\n")  # LF, as .gitattributes stores JSON
        print(f"wrote {GAME_DATA / name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
