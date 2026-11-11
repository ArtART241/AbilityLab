"""Backend for a running llama-server (OpenAI-compatible chat endpoint).

Streams the answer, because the time to the first token (TTFT, FF1) is only visible
that way. Inference runs in a separate process, not inside the game (spec §2).
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import requests

from harness.backends.base import Completion

HASH_CACHE = Path(__file__).resolve().parents[2] / "runs" / "model_hashes.json"


def parse_stream(lines: Iterable[bytes], started: float, clock=time.perf_counter) -> Completion:
    """Reads the server-sent events of one answer."""
    text: list[str] = []
    ttft = None
    finish_reason = None
    reasoning: list[str] = []
    timings: dict = {}

    for raw in lines:
        if not raw.startswith(b"data: "):
            continue
        payload = raw[len(b"data: "):].strip()
        if payload == b"[DONE]":
            break
        chunk = json.loads(payload)
        timings = chunk.get("timings", timings)
        for choice in chunk.get("choices", []):
            reasoning.append(choice.get("delta", {}).get("reasoning_content") or "")
            content = choice.get("delta", {}).get("content")
            if content:
                if ttft is None:
                    ttft = clock() - started
                text.append(content)
            finish_reason = choice.get("finish_reason") or finish_reason

    return Completion(
        text="".join(text),
        finish_reason=finish_reason,
        ttft_s=ttft,
        total_s=clock() - started,
        prompt_tokens=timings.get("prompt_n"),
        cached_tokens=timings.get("cache_n"),
        output_tokens=timings.get("predicted_n"),
        tokens_per_s=timings.get("predicted_per_second"),
        prompt_ms=timings.get("prompt_ms"),
        reasoning_chars=len("".join(reasoning)),
        reasoning="".join(reasoning),
    )


def quantisation_of(file_name: str) -> str | None:
    match = re.search(r"Q\d+(?:_[0-9A-Z]+)*|BF16|F16", file_name)
    return match.group(0) if match else None


def file_hash(path: Path) -> str:
    """SHA-256 of a model file. Hashing gigabytes takes a while, so results are kept in runs/."""
    stat = path.stat()
    key = f"{path.name}:{stat.st_size}:{int(stat.st_mtime)}"
    cache = json.loads(HASH_CACHE.read_text(encoding="utf-8")) if HASH_CACHE.exists() else {}
    if key not in cache:
        digest = hashlib.sha256()
        with path.open("rb") as model:
            while chunk := model.read(8 * 1024 * 1024):
                digest.update(chunk)
        cache[key] = digest.hexdigest()
        HASH_CACHE.parent.mkdir(parents=True, exist_ok=True)
        HASH_CACHE.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return cache[key]


@dataclass
class LlamaServerBackend:
    url: str = "http://127.0.0.1:8080"
    name: str = "llama-server"
    uses_grammar = True  # constrained decoding sends our GBNF (grammar_gen.py)
    timeout_s: float = 600.0
    _info: dict = field(default_factory=dict)

    def info(self) -> dict:
        """What is loaded right now, for the log."""
        if not self._info:
            requests.get(f"{self.url}/health", timeout=5).raise_for_status()
            props = requests.get(f"{self.url}/props", timeout=5).json()
            model_path = Path(props.get("model_path", ""))
            self._info = {
                "model_file": model_path.name,
                "model_sha256": file_hash(model_path) if model_path.is_file() else None,
                "quantisation": quantisation_of(model_path.name),
                "context_size": props.get("default_generation_settings", {}).get("n_ctx"),
                "server_build": props.get("build_info"),
            }
        return self._info

    def generate(self, messages: list[dict], schema: dict | None, sampling: dict, grammar: str | None = None,
                 thinking: bool = False) -> Completion:
        """Free decoding without schema and grammar. With a grammar (grammar_gen.py), it constrains
        the output and the schema isn't sent; with only a schema, llama.cpp builds its own grammar
        from it, which allows whitespace.

        thinking: asks the chat template to let the model think before answering (enable_thinking).
        The server's own --reasoning setting may still override it, so the log records what the
        model actually did (reasoning_chars), not only what was asked (CAVEATS C-31)."""
        body = {
            "messages": messages,
            "stream": True,
            "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": thinking},
            **sampling,
        }
        if grammar is not None:
            body["grammar"] = grammar
        elif schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "spell", "schema": schema}}

        started = time.perf_counter()
        with requests.post(f"{self.url}/v1/chat/completions", json=body, stream=True, timeout=self.timeout_s) as response:
            response.raise_for_status()
            return parse_stream(response.iter_lines(), started)
