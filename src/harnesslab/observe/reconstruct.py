"""Rebuild a run from its trace alone.

This is decision gate 1 of the ontology plan (docs/ONTOLOGY.md): if the typed trace is
complete, the conversation the agent saw can be recovered exactly, without the live run. The
test-suite checks that for every benchmark task.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from harnesslab.core.types import Message
from harnesslab.core.types import ToolCall as CoreToolCall
from harnesslab.core.types import ToolResult as CoreToolResult
from harnesslab.observe.schema import (
    Event,
    GpuSample,
    ModelCall,
    RunEnd,
    RunStart,
    SandboxExec,
    ToolResult,
    validate_trace,
)


@dataclass
class ReconstructedRun:
    run_id: str
    tenant_id: str
    attrs: dict[str, str]
    stop_reason: str
    error: str | None
    messages: list[Message]
    model_calls: list[ModelCall] = field(default_factory=list)
    sandbox_execs: list[SandboxExec] = field(default_factory=list)
    gpu_samples: list[GpuSample] = field(default_factory=list)
    duration_s: float = 0.0
    gpu_summary: dict | None = None

    @property
    def steps(self) -> int:
        return len(self.model_calls)

    @property
    def input_tokens(self) -> int:
        return sum(call.input_tokens for call in self.model_calls)

    @property
    def output_tokens(self) -> int:
        return sum(call.output_tokens for call in self.model_calls)


def reconstruct(events: list[Event]) -> ReconstructedRun:
    """Rebuild the messages and counters of a run from its typed events."""
    validate_trace(events)
    start, end = events[0], events[-1]
    assert isinstance(start, RunStart) and isinstance(end, RunEnd)  # validate_trace guarantees it
    run = ReconstructedRun(
        run_id=start.run_id,
        tenant_id=start.tenant_id,
        attrs=dict(start.attrs),
        stop_reason=end.stop_reason,
        error=end.error,
        messages=[Message("system", start.system_prompt), Message("user", start.prompt)],
        duration_s=end.duration_s,
        gpu_summary=end.gpu,
    )
    for event in events:
        if isinstance(event, ModelCall):
            run.model_calls.append(event)
            calls = [CoreToolCall(c["id"], c["name"], c["arguments"]) for c in event.tool_calls]
            run.messages.append(Message("assistant", event.content, calls))
        elif isinstance(event, ToolResult):
            result = CoreToolResult(event.call_id, event.output, event.is_error)
            run.messages.append(Message("tool", event.output, tool_result=result))
        elif isinstance(event, SandboxExec):
            run.sandbox_execs.append(event)
        elif isinstance(event, GpuSample):
            run.gpu_samples.append(event)
    return run
