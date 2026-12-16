"""What every model backend returns."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Completion:
    text: str
    finish_reason: str | None
    ttft_s: float | None
    total_s: float
    prompt_tokens: int | None  # prompt tokens actually processed; the rest came from the cache
    cached_tokens: int | None
    output_tokens: int | None
    tokens_per_s: float | None
    prompt_ms: float | None
    reasoning_chars: int = 0  # thinking the model did before answering; 0 unless a run asks for thinking
    reasoning: str = ""  # that thinking as text, kept for reading, never validated
    reasoning_tokens: int | None = None  # hosted models report how much they thought without the text
    api: dict | None = None  # hosted models only: who served the call, what it cost, its id at the provider
