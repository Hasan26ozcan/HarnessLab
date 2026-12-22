"""The typed trace schema (version 1).

A trace is a list of events. Each event type is a frozen dataclass, and ``parse_event`` accepts
a raw dict only if every field is present, has the right type, and nothing unknown is attached.
``validate_trace`` then checks the relations between events (every tool result answers a tool
call, ``seq`` is strictly increasing, one ``run_start`` first and one ``run_end`` last).

Entities and relations follow docs/ONTOLOGY.md:

    Run    --hasStep-->     step number on every event
    Step   --invokes-->     ToolCall (``id``)
    ToolCall --produces-->  ToolResult (``call_id``) and SandboxExec (``call_id``)
    Run    --ownedBy-->     tenant (``tenant_id`` on run_start)

``harnesslab.observe.reconstruct`` rebuilds the conversation from these events alone.
"""

from __future__ import annotations

import json
from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path
from typing import Any

from harnesslab.observe.trace import SCHEMA_VERSION


class TraceError(ValueError):
    """A trace (or one of its events) does not follow the schema."""


@dataclass(frozen=True)
class Event:
    schema_version: int
    seq: int
    ts: float
    type: str
    run_id: str


@dataclass(frozen=True)
class RunStart(Event):
    tenant_id: str
    prompt: str
    system_prompt: str
    max_steps: int
    tools: list
    attrs: dict = field(default_factory=dict)  # task_id, model, sandbox, repeat, ...


@dataclass(frozen=True)
class ModelCall(Event):
    step: int
    content: str
    tool_calls: list
    input_tokens: int
    output_tokens: int
    duration_s: float
    ttft_s: float | None = None


@dataclass(frozen=True)
class ToolCall(Event):
    step: int
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ToolResult(Event):
    step: int
    call_id: str
    is_error: bool
    output: str
    duration_s: float


@dataclass(frozen=True)
class SandboxExec(Event):
    step: int
    call_id: str
    command: str
    returncode: int
    timed_out: bool
    output_truncated: bool
    quota_exceeded: bool
    isolated: bool
    duration_s: float


@dataclass(frozen=True)
class GpuSample(Event):
    gpu: int
    mem_used_mb: float
    mem_total_mb: float
    util_pct: float | None = None
    power_w: float | None = None
    temp_c: float | None = None


@dataclass(frozen=True)
class RunEnd(Event):
    stop_reason: str
    steps: int
    duration_s: float
    error: str | None = None
    gpu: dict | None = None  # summary of the GPU samples, see observe/gpu.py


EVENT_TYPES: dict[str, type[Event]] = {
    "run_start": RunStart,
    "model_call": ModelCall,
    "tool_call": ToolCall,
    "tool_result": ToolResult,
    "sandbox_exec": SandboxExec,
    "gpu_sample": GpuSample,
    "run_end": RunEnd,
}

# Value kinds per field. "num?" means a number or null.
_KINDS: dict[str, str] = {
    "schema_version": "int", "seq": "int", "ts": "num", "type": "str", "run_id": "str",
    "tenant_id": "str", "prompt": "str", "system_prompt": "str", "max_steps": "int",
    "tools": "list", "attrs": "dict", "step": "int", "content": "str", "tool_calls": "list",
    "input_tokens": "int", "output_tokens": "int", "duration_s": "num", "ttft_s": "num?",
    "id": "str", "name": "str", "arguments": "dict", "call_id": "str", "is_error": "bool",
    "output": "str", "command": "str", "returncode": "int", "timed_out": "bool",
    "output_truncated": "bool", "quota_exceeded": "bool", "isolated": "bool", "gpu": "dict?",
    "mem_used_mb": "num", "mem_total_mb": "num", "util_pct": "num?", "power_w": "num?",
    "temp_c": "num?", "stop_reason": "str", "steps": "int", "error": "str?",
}  # fmt: skip
# `gpu` is an int index on gpu_sample and a dict summary on run_end.
_KIND_OVERRIDES = {("gpu_sample", "gpu"): "int"}


def _kind_ok(value: Any, kind: str) -> bool:
    if kind.endswith("?"):
        if value is None:
            return True
        kind = kind[:-1]
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "num":
        return isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, {"str": str, "list": list, "dict": dict}[kind])


def parse_event(raw: Any) -> Event:
    """Validate one raw event and return its typed form. Raises ``TraceError``."""
    if not isinstance(raw, dict):
        raise TraceError(f"an event must be an object, got {type(raw).__name__}")
    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        raise TraceError(f"unsupported schema_version {version!r} (expected {SCHEMA_VERSION})")
    event_type = raw.get("type")
    cls = EVENT_TYPES.get(event_type) if isinstance(event_type, str) else None
    if cls is None:
        raise TraceError(f"unknown event type {event_type!r}")

    known = {f.name for f in fields(cls)}
    extra = sorted(set(raw) - known)
    if extra:
        raise TraceError(f"{event_type}: unknown field(s): {', '.join(extra)}")
    for f in fields(cls):
        required = f.default is MISSING and f.default_factory is MISSING
        if f.name not in raw:
            if required:
                raise TraceError(f"{event_type}: missing field {f.name!r}")
            continue
        kind = _KIND_OVERRIDES.get((event_type, f.name), _KINDS[f.name])
        if not _kind_ok(raw[f.name], kind):
            raise TraceError(
                f"{event_type}: field {f.name!r} must be {kind}, got {type(raw[f.name]).__name__}"
            )
    return cls(**raw)


def validate_trace(events: list[Event]) -> None:
    """Check the relations between events of one run. Raises ``TraceError``."""
    if not events:
        raise TraceError("empty trace")
    if events[0].type != "run_start":
        raise TraceError(f"the first event must be run_start, got {events[0].type}")
    if events[-1].type != "run_end":
        raise TraceError("truncated trace: the last event is not run_end")
    run_id = events[0].run_id
    calls: set[str] = set()
    answered: set[str] = set()
    previous_seq = 0
    last = len(events) - 1
    for index, event in enumerate(events):
        if event.run_id != run_id:
            raise TraceError(f"event {event.seq} belongs to run {event.run_id}, not {run_id}")
        if event.seq <= previous_seq:
            raise TraceError(f"seq must increase: {event.seq} after {previous_seq}")
        previous_seq = event.seq
        if (event.type == "run_start" and index != 0) or (
            event.type == "run_end" and index != last
        ):
            raise TraceError(f"unexpected {event.type} in the middle of the trace")
        if isinstance(event, ToolCall):
            if event.id in calls:
                raise TraceError(f"duplicate tool call id {event.id!r}")
            calls.add(event.id)
        elif isinstance(event, ToolResult | SandboxExec):
            if event.call_id not in calls:
                raise TraceError(f"{event.type} answers unknown tool call {event.call_id!r}")
            if isinstance(event, ToolResult):
                if event.call_id in answered:
                    raise TraceError(f"tool call {event.call_id!r} has two results")
                answered.add(event.call_id)
    if calls != answered:
        raise TraceError(f"tool call(s) without a result: {', '.join(sorted(calls - answered))}")


def parse_trace(raw_events: list[Any]) -> list[Event]:
    """Parse and validate a whole trace."""
    events = [parse_event(raw) for raw in raw_events]
    validate_trace(events)
    return events


def load_trace(path: Path) -> list[Event]:
    """Read a JSONL trace file and return typed, validated events."""
    raw_events = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw_events.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise TraceError(f"line {number} is not valid JSON: {exc.msg}") from None
    return parse_trace(raw_events)
