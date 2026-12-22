"""The agent loop. See docs/specs/001-agent-loop.md."""

from __future__ import annotations

import time

from harnesslab.core.models import ModelAdapter, ModelError
from harnesslab.core.tenancy import DEFAULT_TENANT, validate_tenant_id
from harnesslab.core.tools import ToolRegistry
from harnesslab.core.types import Message, RunResult, Step, StopReason
from harnesslab.observe.trace import TraceWriter

DEFAULT_SYSTEM_PROMPT = (
    "You are a coding agent working in a project directory. Use the tools to inspect "
    "the code, make changes, and run commands. When the task is complete, reply "
    "without calling any tool."
)


def run_agent(
    model: ModelAdapter,
    tools: ToolRegistry,
    prompt: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    max_steps: int = 20,
    trace: TraceWriter | None = None,
    tenant_id: str = DEFAULT_TENANT,
    attrs: dict[str, str] | None = None,
) -> RunResult:
    tenant_id = validate_tenant_id(tenant_id)
    trace = trace or TraceWriter(None)
    messages = [Message("system", system_prompt), Message("user", prompt)]
    steps: list[Step] = []
    stop_reason: StopReason = "max_steps"
    error: str | None = None

    specs = tools.specs()
    run_started = time.perf_counter()
    trace.emit(
        "run_start",
        tenant_id=tenant_id,
        prompt=prompt,
        system_prompt=system_prompt,
        max_steps=max_steps,
        tools=[spec["name"] for spec in specs],
        attrs=dict(attrs or {}),
    )

    for index in range(max_steps):
        started = time.perf_counter()
        try:
            response = model.complete(messages, specs)
        except ModelError as exc:
            stop_reason, error = "error", str(exc)
            break
        model_s = time.perf_counter() - started

        trace.emit(
            "model_call",
            step=index,
            content=response.content,
            tool_calls=[
                {"id": c.id, "name": c.name, "arguments": c.arguments} for c in response.tool_calls
            ],
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            duration_s=model_s,
            ttft_s=response.ttft_s,
        )
        messages.append(Message("assistant", response.content, list(response.tool_calls)))

        results = []
        for call in response.tool_calls:
            trace.emit(
                "tool_call", step=index, id=call.id, name=call.name, arguments=call.arguments
            )
            tool_started = time.perf_counter()
            result = tools.execute(call)
            for side_event in tools.take_events():
                kind = side_event.pop("type")
                trace.emit(kind, step=index, call_id=call.id, **side_event)
            trace.emit(
                "tool_result",
                step=index,
                call_id=result.call_id,
                is_error=result.is_error,
                output=result.output,
                duration_s=time.perf_counter() - tool_started,
            )
            results.append(result)
            messages.append(Message("tool", result.output, tool_result=result))

        steps.append(Step(index, response, results, time.perf_counter() - started))
        if not response.tool_calls:
            stop_reason = "done"
            break

    trace.emit(
        "run_end",
        stop_reason=stop_reason,
        steps=len(steps),
        error=error,
        duration_s=time.perf_counter() - run_started,
    )
    return RunResult(stop_reason, steps, messages, error, trace.run_id)
