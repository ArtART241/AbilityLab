"""Placeholder for the frontier API baseline (not part of Iteration 0)."""

from __future__ import annotations

from harness.backends.base import Completion


class ApiBackend:
    name = "api"

    def info(self) -> dict:
        raise NotImplementedError("the API baseline comes after Iteration 0")

    def generate(self, messages: list[dict], schema: dict | None, sampling: dict) -> Completion:
        raise NotImplementedError("the API baseline comes after Iteration 0")
