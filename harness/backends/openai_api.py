"""Backend for hosted models behind an OpenAI-style chat completions API: the frontier baseline.

Any provider with `POST <base>/chat/completions` and server-sent events works: OpenAI itself,
OpenRouter, and others with an OpenAI-compatible endpoint. llama-server speaks the same protocol,
so the tests and a local check need no API key.

What is the same as for local models: the prompt (static prefix, few-shot, description), the
sampling settings and the seed, streaming for the time to the first token, and the log record.

What differs, and has to be reported (thesis context, "frontier-model comparison"):
- **No grammar.** Constrained decoding sends the schema as structured output
  (`response_format: json_schema`). DECISION: `strict: false` by default. OpenAI's strict mode
  accepts no `oneOf` and wants every key required, which the spell schema isn't, so the provider
  only takes the schema as guidance. `strict=True` asks for enforcement where a provider supports
  it. Either way the output is validated afterwards, like every other.
- **The seed is a request,** not a guarantee: providers call it best effort.
- **Prompt caching is the provider's.** `cached_tokens` is what the provider reports, and
  `prompt_tokens` the rest, so both mean the same as with llama-server.
- **Thinking:** `thinking=True` sends `reasoning_effort: medium`. Hosted reasoning models usually
  don't stream their thoughts, so the log records `reasoning_tokens` from the usage report, and
  `reasoning_chars` only for providers that send the text.
- **FF1 doesn't apply:** inference runs off the machine, so only the end-to-end time, network
  included, compares with local models.

The API key comes from an environment variable and is never logged or written anywhere.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Iterable
from urllib.parse import urlparse

import requests

from harness.backends.base import Completion

DEFAULT_KEY_VARIABLE = "OPENAI_API_KEY"


def parse_stream(lines: Iterable[bytes], started: float, clock=time.perf_counter) -> Completion:
    """Reads the server-sent events of one answer from an OpenAI-style API."""
    text: list[str] = []
    reasoning: list[str] = []
    ttft = None
    finish_reason = None
    usage: dict = {}

    for raw in lines:
        if not raw.startswith(b"data: "):
            continue
        payload = raw[len(b"data: "):].strip()
        if payload == b"[DONE]":
            break
        chunk = json.loads(payload)
        if chunk.get("error"):
            raise RuntimeError(f"the API reported an error: {chunk['error']}")
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices", []):
            delta = choice.get("delta") or {}
            # providers that stream thoughts use one of these two names
            reasoning.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
            content = delta.get("content")
            if content:
                if ttft is None:
                    ttft = clock() - started
                text.append(content)
            finish_reason = choice.get("finish_reason") or finish_reason

    total = clock() - started
    prompt = usage.get("prompt_tokens")
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    output = usage.get("completion_tokens")
    generating = total - (ttft or 0.0)
    return Completion(
        text="".join(text),
        finish_reason=finish_reason,
        ttft_s=ttft,
        total_s=total,
        prompt_tokens=None if prompt is None else prompt - (cached or 0),  # processed, as with llama-server
        cached_tokens=cached,
        output_tokens=output,
        tokens_per_s=output / generating if output and generating > 0 else None,
        prompt_ms=None,  # the provider doesn't say how long the prompt took
        reasoning_chars=len("".join(reasoning)),
        reasoning="".join(reasoning),
        reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
    )


@dataclass
class OpenAiApiBackend:
    url: str  # the API's base URL, e.g. https://api.openai.com/v1
    model: str  # the provider's model name, e.g. a dated snapshot
    key_variable: str = DEFAULT_KEY_VARIABLE
    strict: bool = False
    name: str = "openai-api"
    timeout_s: float = 600.0
    _key: str | None = field(default=None, repr=False)

    def __post_init__(self):
        self.url = self.url.rstrip("/")
        self._key = os.environ.get(self.key_variable)

    def info(self) -> dict:
        """What the log records about the model. Never the key."""
        return {
            "model_file": self.model,
            "model_sha256": None,
            "quantisation": None,
            "context_size": None,
            "server_build": None,
            "api_host": urlparse(self.url).netloc,
            "api_strict": self.strict,
        }

    def generate(self, messages: list[dict], schema: dict | None, sampling: dict, grammar: str | None = None,
                 thinking: bool = False) -> Completion:
        """grammar is ignored: APIs take no GBNF, only the schema (see the module's docstring)."""
        body = {
            "model": self.model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            **sampling,
        }
        if schema is not None:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "spell", "schema": schema, "strict": self.strict}}
        if thinking:
            body["reasoning_effort"] = "medium"

        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        started = time.perf_counter()
        with requests.post(f"{self.url}/chat/completions", json=body, headers=headers, stream=True,
                           timeout=self.timeout_s) as response:
            if response.status_code >= 400:
                # the body explains why (wrong model name, schema rejected); it holds no secrets
                raise RuntimeError(f"the API answered {response.status_code}: {response.text[:500]}")
            return parse_stream(response.iter_lines(), started)
