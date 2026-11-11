import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from harness.dsl import vocab
from harness.dsl.docs_gen import DOC_PATH, render as render_doc
from harness.dsl.grammar_gen import GRAMMAR_PATH, build_grammar
from harness.dsl.schema_gen import SCHEMA_PATH, build_schema, render

FIXTURES = Path(__file__).resolve().parents[2] / "data" / "fixtures"
VALID = sorted((FIXTURES / "valid").glob("*.json"))


@pytest.fixture(scope="module")
def validator():
    return Draft202012Validator(build_schema())


def is_valid(validator, program) -> bool:
    return not list(validator.iter_errors(program))


def test_committed_schema_is_up_to_date():
    # the schema file is generated; a stale file means vocab.py changed without regenerating
    assert SCHEMA_PATH.read_text(encoding="utf-8") == render(build_schema())


def test_schema_is_a_valid_json_schema():
    Draft202012Validator.check_schema(build_schema())


def test_schema_has_no_recursive_refs():
    defs = build_schema()["$defs"]

    def refs(node):
        if isinstance(node, dict):
            if "$ref" in node:
                yield node["$ref"].removeprefix("#/$defs/")
            for value in node.values():
                yield from refs(value)
        elif isinstance(node, list):
            for value in node:
                yield from refs(value)

    def visit(name, path):
        assert name not in path, f"recursive $ref: {' -> '.join(path + (name,))}"
        for child in refs(defs[name]):
            visit(child, path + (name,))

    for name in defs:
        visit(name, ())


def test_fixtures_exist():
    assert VALID


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixtures(validator, path):
    program = json.loads(path.read_text(encoding="utf-8"))
    errors = [e.message for e in validator.iter_errors(program)]
    assert not errors


def nested(depth: int) -> dict:
    """A spell whose spawn chain is `depth` hops long: projectiles that each release the next on impact."""
    body = {"type": "projectile", "at": {"anchor": "this"}, "speed": 10,
            "on_hit": [{"effect": "damage", "target": {"select": "subject"}, "amount": 5}]}
    for _ in range(depth):
        body = {"type": "projectile", "at": {"anchor": "this"}, "speed": 10, "on_hit": [{"spawn": body}]}
    body["at"] = {"anchor": "wand_tip"}  # the cast spell can't use `this`
    return {"name": f"Depth {depth}", "style": {"element": "neutral"}, "body": body}


@pytest.mark.parametrize("depth", range(vocab.MAX_DEPTH + 1))
def test_depth_up_to_max_is_valid(validator, depth):
    assert is_valid(validator, nested(depth))


def test_depth_beyond_max_is_invalid(validator):
    assert not is_valid(validator, nested(vocab.MAX_DEPTH + 1))


def test_effect_without_target_is_invalid(validator):
    program = nested(0)
    program["body"]["on_hit"] = [{"effect": "damage", "amount": 10}]
    assert not is_valid(validator, program)


def test_empty_action_list_is_invalid(validator):
    # "nothing happens" is written by leaving the event out (one way to say it)
    program = nested(0)
    program["body"]["on_hit"] = []
    assert not is_valid(validator, program)


def test_events_only_where_they_can_fire(validator):
    # v0.2's event_body rule is now part of the schema: a barrier can't be hit
    program = nested(0)
    program["body"] = {"type": "barrier", "at": {"anchor": "aim_point"}, "shape": {"kind": "disc", "radius": 1},
                       "lifetime": 3, "blocks": ["spells"], "on_hit": [{"effect": "damage", "target": {"select": "caster"}, "amount": 1}]}
    assert not is_valid(validator, program)


def test_subject_only_where_there_is_one(validator):
    # v0.2's subject_unavailable rule: on_start has no subject
    program = nested(0)
    program["body"]["on_start"] = [{"effect": "damage", "target": {"select": "subject"}, "amount": 1}]
    assert not is_valid(validator, program)


def test_occupants_only_on_zones_and_bursts(validator):
    # v0.2's occupants_without_zone rule, the most common failure when played by hand (C-37)
    program = nested(0)
    program["body"]["on_hit"] = [{"effect": "damage", "target": {"select": "occupants"}, "amount": 1}]
    assert not is_valid(validator, program)
    program["body"]["on_hit"] = [{"effect": "damage", "target": {"select": "area", "radius": 3}, "amount": 1}]
    assert is_valid(validator, program)


def test_cast_spell_cant_be_placed_at_this(validator):
    program = nested(0)
    program["body"]["at"] = {"anchor": "this"}
    assert not is_valid(validator, program)


def test_generated_prompt_doc_and_grammar_are_up_to_date():
    # run python -m harness.dsl.docs_gen and python -m harness.dsl.grammar_gen after changing vocab.py
    assert DOC_PATH.read_text(encoding="utf-8") == render_doc()
    assert GRAMMAR_PATH.read_text(encoding="utf-8") == build_grammar()


def test_grammar_allows_no_whitespace():
    assert "space ::= \"\"" in build_grammar()


def test_prompt_doc_names_every_word():
    doc = render_doc()
    for words in (vocab.ELEMENTS, vocab.TAGS, vocab.STATES, vocab.LOOKS, vocab.EFFECTS):
        for word in words:
            assert word in doc, word


@pytest.fixture(scope="module")
def grammar():
    from harness.tests.gbnf_match import Grammar
    return Grammar(build_grammar())


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_constrained_decoding_can_write_every_fixture(grammar, path):
    # key order included: the few-shot answers show the model what the grammar lets it write (v0.3.1)
    from harness.prompt import compact_json
    assert grammar.accepts(compact_json(json.loads(path.read_text(encoding="utf-8"))))


def test_grammar_rejects_what_it_should(grammar):
    from harness.prompt import compact_json
    program = json.loads((FIXTURES / "valid" / "spark_trap.json").read_text(encoding="utf-8"))
    assert not grammar.accepts(compact_json(program) + " ")  # no whitespace
    assert not grammar.accepts(json.dumps(program))
    enter = program["body"]["on_hit"][0]["spawn"]["on_enter"]
    program["body"]["on_hit"][0]["spawn"]["on_enter"] = {"do": enter["do"], "filter": enter["filter"]}
    assert not grammar.accepts(compact_json(program))  # v0.3.1: the filter comes before `do`


def test_thinking_grammar_lets_the_model_think_then_write_the_spell():
    from harness.dsl.grammar_gen import with_thinking
    from harness.prompt import compact_json
    from harness.tests.gbnf_match import Grammar
    thinking = Grammar(with_thinking(build_grammar()))
    spell = compact_json(json.loads((FIXTURES / "valid" / "spark_trap.json").read_text(encoding="utf-8")))
    assert thinking.accepts("A trap that <fires> sparks: a projectile, then a zone.</think>\n\n" + spell)
    assert thinking.accepts("</think>" + spell)  # no thinking at all is allowed too
    assert not thinking.accepts("thinking about </b> tags</think>" + spell)  # "</" closes the thinking only as "</think>"
    assert not thinking.accepts("no end tag " + spell)
    assert not thinking.accepts("done</think>\n\nHere it is: " + spell)  # after the thinking only the spell
