"""Model adapter interface and a deterministic scripted model.

Real LLM adapters (API and local GPU models) implement the same ``ModelAdapter`` protocol.
Adapters return a ``ModelResponse`` so token usage is available for cost and latency metrics.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol

from harnesslab.core.types import Message, ModelResponse, ToolCall


class ModelError(Exception):
    """The model adapter could not produce a response."""


class ScriptExhaustedError(ModelError):
    """The scripted model was asked for more turns than it has."""


class ModelAdapter(Protocol):
    def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> ModelResponse:
        """Return the next assistant response for the conversation so far."""
        ...


class ScriptedModel:
    """Replays a fixed list of responses.

    A deterministic stand-in for a real model, used for tests and the zero-setup demo. It does
    not solve anything on its own: it replays a recorded trajectory.
    """

    def __init__(self, responses: list[ModelResponse]) -> None:
        self._responses = list(responses)
        self._cursor = 0

    @classmethod
    def from_file(cls, path: Path) -> ScriptedModel:
        """Load a reference trajectory: a JSON list of ``{content, tool_calls}`` turns."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        responses: list[ModelResponse] = []
        call_number = 0
        for turn in raw:
            calls = []
            for call in turn.get("tool_calls", []):
                call_number += 1
                calls.append(ToolCall(f"call_{call_number}", call["name"], call["arguments"]))
            responses.append(ModelResponse(content=turn.get("content", ""), tool_calls=calls))
        return cls(responses)

    def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> ModelResponse:
        if self._cursor >= len(self._responses):
            raise ScriptExhaustedError("scripted model has no more turns")
        response = self._responses[self._cursor]
        self._cursor += 1
        return response
