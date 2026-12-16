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

The API key comes from an environment variable, or from the git-ignored `.env` at the top of the
repository when the variable isn't set; it is never logged or written anywhere.

**Extra request fields** (`request`) go into every request body as they are, for settings that
only some providers know: on OpenRouter, `reasoning` (the effort; the lowest a model offers, O7)
and `provider` (which provider serves the model, without fallbacks). The log records them.
**What the provider says about each call** goes into the log as `api`: the provider that served it,
the model name it reports, the generation id, and the cost in US dollars, where the response has them
(OpenRouter sends all four), and `waits`, how often the call waited out a rate limit or an overloaded
provider (429, 5xx) first; the time measured starts with the attempt that answered.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field, replace
from typing import Iterable
from pathlib import Path
from urllib.parse import urlparse

import requests

from harness.backends.base import Completion

DEFAULT_KEY_VARIABLE = "OPENAI_API_KEY"
RETRY_STATUS = {429, 500, 502, 503, 504}
DOTENV = Path(__file__).resolve().parents[2] / ".env"


def read_dotenv(path: Path = DOTENV) -> dict[str, str]:
    """NAME=value lines of a .env file; comments, blank lines and a missing file give nothing."""
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip().removeprefix("export ").strip()] = value.strip().strip('"').strip("'")
    return values


def parse_stream(lines: Iterable[bytes], started: float, clock=time.perf_counter) -> Completion:
    """Reads the server-sent events of one answer from an OpenAI-style API."""
    text: list[str] = []
    reasoning: list[str] = []
    ttft = None
    finish_reason = None
    usage: dict = {}
    api: dict = {}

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
        for key, name in (("provider", "provider"), ("model", "model"), ("id", "generation_id")):
            if chunk.get(key):
                api[name] = chunk[key]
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
        api={**api, "cost_usd": usage.get("cost")},
    )


@dataclass
class OpenAiApiBackend:
    url: str  # the API's base URL, e.g. https://api.openai.com/v1
    model: str  # the provider's model name, e.g. a dated snapshot
    key_variable: str = DEFAULT_KEY_VARIABLE
    strict: bool = False
    request: dict = field(default_factory=dict)  # extra body fields, e.g. OpenRouter's reasoning and provider
    name: str = "openai-api"
    timeout_s: float = 600.0
    # DECISION 15.12. (Claude): on 429 or 5xx before the answer starts, wait and ask again, up to 5 times
    # (about 6 minutes in all); then the runner's own retries take over. The log records the waits.
    backoff_s: tuple = (10.0, 30.0, 60.0, 120.0, 180.0)
    sleep: object = field(default=time.sleep, repr=False)
    _key: str | None = field(default=None, repr=False)

    def __post_init__(self):
        self.url = self.url.rstrip("/")
        self._key = os.environ.get(self.key_variable) or read_dotenv(DOTENV).get(self.key_variable)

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
            "api_request": self.request or None,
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
        body.update(self.request)

        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        for waited, pause in enumerate([*self.backoff_s, None]):
            started = time.perf_counter()  # per attempt: waiting for a rate limit isn't the model's time
            with requests.post(f"{self.url}/chat/completions", json=body, headers=headers, stream=True,
                               timeout=self.timeout_s) as response:
                if response.status_code in RETRY_STATUS and pause is not None:
                    self.sleep(pause)  # rate-limited or overloaded upstream: wait and ask again
                    continue
                if response.status_code >= 400:
                    # the body explains why (wrong model name, schema rejected); it holds no secrets
                    raise RuntimeError(f"the API answered {response.status_code}: {response.text[:500]}")
                completion = parse_stream(response.iter_lines(), started)
                return replace(completion, api={**(completion.api or {}), "waits": waited})
