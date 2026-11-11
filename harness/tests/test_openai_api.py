import io
import json
from pathlib import Path

import pytest

from harness.backends import openai_api
from harness.backends.openai_api import OpenAiApiBackend, parse_stream
from harness.prompt import compact_json
from harness.run import CONSTRAINED, FREE, load_descriptions, run

ROOT = Path(__file__).resolve().parents[2]
DEV = load_descriptions(ROOT / "data" / "dev" / "descriptions.jsonl")
GLACIUS = compact_json(json.loads((ROOT / "data/fixtures/valid/glacius.json").read_text(encoding="utf-8")))


def sse(*chunks: dict) -> list[bytes]:
    return [b"data: " + json.dumps(c).encode() for c in chunks] + [b"data: [DONE]"]


def test_parse_stream_reads_text_and_the_usage_report():
    times = iter([0.5, 2.5])
    lines = sse(
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"content": '{"a":'}}]},
        {"choices": [{"delta": {"content": "1}"}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 3000, "completion_tokens": 40,
                                  "prompt_tokens_details": {"cached_tokens": 2944},
                                  "completion_tokens_details": {"reasoning_tokens": 12}}},
    )
    completion = parse_stream(lines, started=0.0, clock=lambda: next(times))
    assert completion.text == '{"a":1}'
    assert completion.finish_reason == "stop"
    assert completion.ttft_s == 0.5 and completion.total_s == 2.5
    # processed and cached prompt tokens mean the same as with llama-server
    assert completion.prompt_tokens == 56 and completion.cached_tokens == 2944
    assert completion.output_tokens == 40 and completion.tokens_per_s == 20.0
    assert completion.reasoning_tokens == 12 and completion.reasoning_chars == 0


def test_parse_stream_keeps_streamed_thoughts_out_of_the_text():
    lines = sse({"choices": [{"delta": {"reasoning": "let me see"}}]},
                {"choices": [{"delta": {"content": "{}"}, "finish_reason": "stop"}]})
    completion = parse_stream(lines, started=0.0, clock=lambda: 1.0)
    assert completion.text == "{}" and completion.reasoning == "let me see"


def test_an_error_in_the_stream_stops_the_call():
    with pytest.raises(RuntimeError, match="rate limit"):
        parse_stream(sse({"error": {"message": "rate limit"}}), started=0.0, clock=lambda: 1.0)


class Recorder:
    """Stands in for requests.post and answers with a fixed program."""

    def __init__(self, answer: str, status: int = 200):
        self.answer, self.status = answer, status
        self.calls = []

    def __call__(self, url, json, headers, stream, timeout):
        self.calls.append({"url": url, "body": json, "headers": headers})
        recorder = self

        class Response:
            status_code = recorder.status
            text = '{"error": "bad model"}'
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def iter_lines(self):
                return sse({"choices": [{"delta": {"content": recorder.answer}, "finish_reason": "stop"}]},
                           {"choices": [], "usage": {"prompt_tokens": 10, "completion_tokens": 5}})
        return Response()


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("TEST_SPELL_API_KEY", "sk-secret-value")
    recorder = Recorder(GLACIUS)
    monkeypatch.setattr(openai_api.requests, "post", recorder)
    backend = OpenAiApiBackend("https://example.invalid/v1/", "provider/model-2026-01", key_variable="TEST_SPELL_API_KEY")
    return backend, recorder


def test_a_run_against_the_api_sends_the_schema_not_the_grammar(api):
    backend, recorder = api
    out = io.StringIO()
    records = run(backend, DEV[:1], [FREE, CONSTRAINED], 1, {"temperature": 0.7}, 42, "test", out)

    free, constrained = (call["body"] for call in recorder.calls)
    assert recorder.calls[0]["url"] == "https://example.invalid/v1/chat/completions"
    assert free["model"] == "provider/model-2026-01" and free["seed"] == 42 and free["stream"] is True
    assert "response_format" not in free and "grammar" not in free
    schema_format = constrained["response_format"]["json_schema"]
    assert schema_format["strict"] is False and schema_format["schema"]["title"] == "Spell"
    assert "grammar" not in constrained

    assert all(r["validity"]["valid"] for r in records)
    assert records[0]["constraint"] is None and records[1]["constraint"] == "json_schema"
    assert records[1]["grammar_hash"] is None
    assert records[1]["api_host"] == "example.invalid"


def test_the_key_is_sent_but_never_logged(api):
    backend, recorder = api
    out = io.StringIO()
    run(backend, DEV[:1], [FREE], 1, {}, 1, "test", out)
    assert recorder.calls[0]["headers"]["Authorization"] == "Bearer sk-secret-value"
    assert "sk-secret-value" not in out.getvalue()
    assert "sk-secret-value" not in json.dumps(backend.info()) and "sk-secret-value" not in repr(backend)


def test_thinking_asks_for_reasoning_effort(api):
    backend, recorder = api
    backend.generate([{"role": "user", "content": "x"}], None, {}, thinking=True)
    backend.generate([{"role": "user", "content": "x"}], None, {})
    assert recorder.calls[0]["body"]["reasoning_effort"] == "medium"
    assert "reasoning_effort" not in recorder.calls[1]["body"]


def test_an_http_error_says_why(monkeypatch):
    monkeypatch.setattr(openai_api.requests, "post", Recorder("", status=404))
    backend = OpenAiApiBackend("https://example.invalid/v1", "nope")
    with pytest.raises(RuntimeError, match="404.*bad model"):
        backend.generate([{"role": "user", "content": "x"}], None, {})
