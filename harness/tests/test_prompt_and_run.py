import io
import json
from pathlib import Path

import pytest

from harness.backends.base import Completion
from harness.backends.llama_server import parse_stream, quantisation_of
from harness.dsl import docs_gen
from harness.dsl.validate import validate
from harness.prompt import PROMPTS, build_messages, compact_json, dynamic_message, hash_of, static_messages
from harness.run import CONSTRAINED, FREE, load_descriptions, run, summarize

ROOT = Path(__file__).resolve().parents[2]
FEWSHOT = json.loads((PROMPTS / "fewshot.json").read_text(encoding="utf-8"))
DEV = load_descriptions(ROOT / "data" / "dev" / "descriptions.jsonl")


def test_committed_vocab_doc_is_up_to_date():
    assert docs_gen.DOC_PATH.read_text(encoding="utf-8") == docs_gen.render()


def test_static_prefix_is_byte_identical_between_calls():
    a = build_messages("A fireball.")
    b = build_messages("Something else entirely.", {"health": 10})
    assert hash_of(a[:-1]) == hash_of(b[:-1])
    assert a[-1] != b[-1]


def test_dynamic_part_comes_last():
    messages = build_messages("A fireball.")
    assert messages[0]["role"] == "system"
    assert messages[-1] == {"role": "user", "content": "A fireball."}


def test_game_state_goes_before_the_description():
    content = dynamic_message("A fireball.", {"health": 10})["content"]
    assert content.index("health") < content.index("A fireball.")


def test_few_shot_answers_are_valid_programs():
    answers = [m["content"] for m in static_messages() if m["role"] == "assistant"]
    assert len(answers) == len(FEWSHOT)
    for answer in answers:
        result = validate(answer)
        assert result.valid, result.issues


def test_no_dev_description_repeats_a_few_shot_example():
    few_shot = {e["description"] for e in FEWSHOT}
    assert not few_shot & {d["description"] for d in DEV}


def test_dev_ids_are_unique():
    assert len({d["id"] for d in DEV}) == len(DEV)


def sse(*chunks: dict) -> list[bytes]:
    return [b"data: " + json.dumps(c).encode() for c in chunks] + [b"data: [DONE]"]


def test_parse_stream_joins_text_and_reads_timings():
    ticks = iter([2.0, 5.0])
    lines = sse(
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"content": "{\"a\""}}]},
        {"choices": [{"delta": {"content": ":1}"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}],
         "timings": {"prompt_n": 12, "cache_n": 800, "predicted_n": 5, "predicted_per_second": 50.0, "prompt_ms": 90.0}},
    )
    completion = parse_stream(lines, started=0.0, clock=lambda: next(ticks))
    assert completion.text == '{"a":1}'
    assert completion.finish_reason == "stop"
    assert completion.ttft_s == 2.0  # time of the first text, not of the first chunk
    assert completion.total_s == 5.0
    assert (completion.prompt_tokens, completion.cached_tokens, completion.output_tokens) == (12, 800, 5)
    assert completion.reasoning_chars == 0


def test_parse_stream_counts_hidden_reasoning_and_keeps_it_out_of_the_text():
    lines = sse(
        {"choices": [{"delta": {"reasoning_content": "let me think"}}]},
        {"choices": [{"delta": {"content": "{}"}, "finish_reason": "stop"}]},
    )
    completion = parse_stream(lines, started=0.0, clock=lambda: 1.0)
    assert completion.text == "{}"
    assert completion.reasoning_chars == len("let me think")
    assert completion.reasoning == "let me think"


@pytest.mark.parametrize("name, expected", [
    ("gemma-3-4b-it-Q4_K_M.gguf", "Q4_K_M"),
    ("Qwen3-8B-Q8_0.gguf", "Q8_0"),
    ("model.gguf", None),
])
def test_quantisation_from_file_name(name, expected):
    found = quantisation_of(name)
    assert found == expected or (found or "").startswith(expected or "\0")


class FakeBackend:
    """Answers from a list, so run.py can be tested without a model."""
    name = "fake"
    uses_grammar = True  # like llama-server

    def __init__(self, answers):
        self.answers = iter(answers)
        self.schemas = []
        self.grammars = []
        self.thinking = []

    def info(self):
        return {"model_file": "fake.gguf", "model_sha256": "abc", "quantisation": None, "context_size": 8192, "server_build": "x"}

    def generate(self, messages, schema, sampling, grammar=None, thinking=False):
        self.schemas.append(schema)
        self.grammars.append(grammar)
        self.thinking.append(thinking)
        reasoning = "hmm" if thinking else ""
        return Completion(next(self.answers), "stop", 0.1, 1.0, 20, 2000, 50, 40.0, 5.0, len(reasoning), reasoning)


def test_run_logs_one_line_per_call_with_all_levels_and_forms():
    program = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))
    backend = FakeBackend([program, "not json"])
    out = io.StringIO()

    records = run(backend, DEV[:1], [FREE, CONSTRAINED], 1, {"temperature": 0.7}, 42, "test", out)

    lines = [json.loads(line) for line in out.getvalue().splitlines()]
    assert lines == records and len(lines) == 2

    valid, broken = lines
    assert valid["validity"]["valid"] and valid["mode"] == FREE
    assert set(valid["canonical"]) == {"full", "stripped", "masked"}
    assert '"name"' in valid["canonical"]["full"] and '"name"' not in valid["canonical"]["stripped"]
    assert valid["sampling"]["seed"] == 42
    assert not valid["cold"]

    assert broken["mode"] == CONSTRAINED and broken["validity"]["level"] == "L0"
    assert broken["canonical"] is None

    # only the constrained call is constrained, by the grammar without whitespace
    assert backend.grammars[0] is None and backend.grammars[1] is not None
    assert 'space ::= ""' in backend.grammars[1]
    assert valid["grammar_hash"] is None and broken["grammar_hash"] is not None


def test_repetitions_use_different_seeds():
    program = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))
    records = run(FakeBackend([program] * 3), DEV[:1], [FREE], 3, {}, 7, "test", io.StringIO())
    assert [r["sampling"]["seed"] for r in records] == [7, 8, 9]


def test_summary_reports_validity_and_identity():
    program = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))
    records = run(FakeBackend([program, program]), DEV[:1], [FREE], 2, {}, 1, "test", io.StringIO())
    text = summarize(records)
    assert "L2 100%" in text and "identity (stripped): mean 100%" in text


def test_thinking_is_asked_for_and_logged():
    program = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))
    backend = FakeBackend([program, program])
    off = run(backend, DEV[:1], [FREE], 1, {}, 1, "test", io.StringIO())
    on = run(backend, DEV[:1], [FREE], 1, {}, 1, "test", io.StringIO(), thinking=True)
    assert backend.thinking == [False, True]
    assert off[0]["thinking"] is False and off[0]["reasoning_chars"] == 0
    assert on[0]["thinking"] is True and on[0]["reasoning"] == "hmm"
    assert "thinking on: 1 of 1 calls thought" in summarize(on)
    assert "thinking" not in summarize(off)


def test_a_model_that_thinks_without_being_asked_is_flagged():
    record = run(FakeBackend(["{}"]), DEV[:1], [FREE], 1, {}, 1, "test", io.StringIO(), thinking=True)[0]
    record["thinking"] = False  # as if the server thought although the run said off
    assert "check the server" in summarize([record])


def test_llama_server_request_carries_the_thinking_switch(monkeypatch):
    from harness.backends import llama_server
    sent = {}

    class Response:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_lines(self): return sse({"choices": [{"delta": {"content": "{}"}, "finish_reason": "stop"}]})

    def post(url, json, stream, timeout):
        sent.update(json)
        return Response()

    monkeypatch.setattr(llama_server.requests, "post", post)
    backend = llama_server.LlamaServerBackend()
    backend.generate([{"role": "user", "content": "x"}], None, {"temperature": 0.7}, thinking=True)
    assert sent["chat_template_kwargs"] == {"enable_thinking": True}
    backend.generate([{"role": "user", "content": "x"}], None, {})
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}


def test_thinking_runs_get_the_grammar_with_room_to_think():
    program = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))
    backend = FakeBackend([program, program])
    off = run(backend, DEV[:1], [CONSTRAINED], 1, {}, 1, "test", io.StringIO())
    on = run(backend, DEV[:1], [CONSTRAINED], 1, {}, 1, "test", io.StringIO(), thinking=True)
    assert backend.grammars[0].startswith("root ::= ") and "thought" not in backend.grammars[0]
    assert backend.grammars[1].startswith('root ::= thought "</think>"')
    assert off[0]["thinking_end"] is None and on[0]["thinking_end"] == "</think>"
    assert off[0]["grammar_hash"] != on[0]["grammar_hash"]


def test_summary_survives_calls_with_no_visible_answer():
    record = run(FakeBackend([""]), DEV[:1], [CONSTRAINED], 1, {}, 1, "test", io.StringIO())[0]
    record["ttft_s"] = None
    assert "L0 0%" in summarize([record])
