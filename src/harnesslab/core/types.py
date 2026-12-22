"""Core data types shared across HarnessLab."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]
StopReason = Literal["done", "max_steps", "error"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    output: str
    is_error: bool = False


@dataclass
class Message:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_result: ToolResult | None = None


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class ModelResponse:
    content: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    ttft_s: float | None = None  # seconds to the first streamed token; None if not streamed


@dataclass
class Step:
    index: int
    response: ModelResponse
    tool_results: list[ToolResult]
    duration_s: float


@dataclass
class RunResult:
    stop_reason: StopReason
    steps: list[Step]
    messages: list[Message]
    error: str | None = None
    run_id: str = ""

    @property
    def final_message(self) -> str:
        for message in reversed(self.messages):
            if message.role == "assistant":
                return message.content
        return ""
