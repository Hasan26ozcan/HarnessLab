"""Run tasks end to end and summarize the results.

One run is: materialize the task into a fresh workspace, let the agent work, then verify with
the hidden tests. Infrastructure failures (`SandboxError`) are not task results; they propagate
so a broken sandbox can never show up as a failed task.
"""

from __future__ import annotations

import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from harnesslab.bench.task import SandboxFactory, Task, VerifyResult, materialize, verify
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ModelAdapter
from harnesslab.core.tenancy import DEFAULT_TENANT, validate_tenant_id
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import RunResult
from harnesslab.observe.metrics import mean_ttft_s
from harnesslab.observe.trace import TraceWriter
from harnesslab.sandbox.local import LocalSandbox

ModelFactory = Callable[[Task], ModelAdapter]


@dataclass(frozen=True)
class TaskResult:
    """One row of a results file. Plain data, written as one JSON line."""

    task_id: str
    category: str
    difficulty: int
    split: str
    repeat: int
    tenant_id: str
    model: str
    sandbox: str
    passed: bool
    stop_reason: str
    error: str | None
    steps: int
    tool_errors: int
    input_tokens: int
    output_tokens: int
    agent_s: float
    verify_s: float
    tests_run: int | None
    trace: str | None
    run_id: str = ""
    ttft_s: float | None = None  # mean time to first token over the run's streamed model calls
    mutants_killed: int | None = None  # test-writing tasks only
    mutants_total: int | None = None


@dataclass
class TaskOutcome:
    result: TaskResult
    run: RunResult
    verdict: VerifyResult


def run_task(
    task: Task,
    model_factory: ModelFactory,
    *,
    model_label: str,
    sandbox_factory: SandboxFactory = LocalSandbox,
    sandbox_label: str = "host",
    tenant_id: str = DEFAULT_TENANT,
    repeat: int = 1,
    trace_path: Path | None = None,
) -> TaskOutcome:
    tenant_id = validate_tenant_id(tenant_id)
    if trace_path is not None and trace_path.exists():
        trace_path.unlink()  # one trace file per run

    with tempfile.TemporaryDirectory(prefix="harnesslab-") as tmp:
        workspace = Workspace(Path(tmp))
        materialize(task, workspace.root)
        started = time.perf_counter()
        run = run_agent(
            model_factory(task),
            default_tools(workspace, sandbox=sandbox_factory(workspace.root)),
            task.prompt,
            max_steps=task.max_steps,
            trace=TraceWriter(trace_path),
            tenant_id=tenant_id,
            attrs={
                "task_id": task.id,
                "category": task.category,
                "split": task.split,
                "model": model_label,
                "sandbox": sandbox_label,
                "repeat": str(repeat),
            },
        )
        agent_s = time.perf_counter() - started
        started = time.perf_counter()
        verdict = verify(task, workspace.root, sandbox_factory=sandbox_factory)
        verify_s = time.perf_counter() - started

    result = TaskResult(
        task_id=task.id,
        category=task.category,
        difficulty=task.difficulty,
        split=task.split,
        repeat=repeat,
        tenant_id=tenant_id,
        model=model_label,
        sandbox=sandbox_label,
        passed=verdict.passed,
        stop_reason=run.stop_reason,
        error=run.error,
        steps=len(run.steps),
        tool_errors=sum(r.is_error for step in run.steps for r in step.tool_results),
        input_tokens=sum(step.response.usage.input_tokens for step in run.steps),
        output_tokens=sum(step.response.usage.output_tokens for step in run.steps),
        agent_s=round(agent_s, 3),
        verify_s=round(verify_s, 3),
        tests_run=verdict.tests_run,
        trace=str(trace_path) if trace_path else None,
        run_id=run.run_id,
        ttft_s=_mean_ttft(run),
        mutants_killed=verdict.mutants_killed,
        mutants_total=verdict.mutants_total,
    )
    return TaskOutcome(result, run, verdict)


def _mean_ttft(run: RunResult) -> float | None:
    value = mean_ttft_s(step.response for step in run.steps)
    return None if value is None else round(value, 4)


def result_to_dict(result: TaskResult) -> dict[str, Any]:
    return asdict(result)


def _mean_of(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 4) if present else None


def summarize(results: Iterable[TaskResult]) -> dict[str, Any]:
    """Aggregate results. Model errors are counted apart from failures.

    A run that stops with `error` (for example, the model server was unreachable) says nothing
    about the model's coding ability, so the summary reports those runs separately instead of
    folding them silently into the failure count.
    """
    rows = list(results)
    total = len(rows)
    passed = sum(r.passed for r in rows)
    stops = Counter(r.stop_reason for r in rows)
    per_task: dict[str, list[bool]] = {}
    per_category: dict[str, list[bool]] = {}
    per_difficulty: dict[str, list[bool]] = {}
    per_split: dict[str, list[bool]] = {}
    for r in rows:
        per_task.setdefault(r.task_id, []).append(r.passed)
        per_category.setdefault(r.category, []).append(r.passed)
        per_difficulty.setdefault(str(r.difficulty), []).append(r.passed)
        per_split.setdefault(r.split, []).append(r.passed)

    def ratios(groups: dict[str, list[bool]]) -> dict[str, str]:
        return {key: f"{sum(v)}/{len(v)}" for key, v in sorted(groups.items())}

    return {
        "runs": total,
        "passed": passed,
        "pass_rate": passed / total if total else 0.0,
        "stop_reasons": dict(sorted(stops.items())),
        "model_error_runs": stops.get("error", 0),
        "mean_steps": sum(r.steps for r in rows) / total if total else 0.0,
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
        "tool_errors": sum(r.tool_errors for r in rows),
        "agent_s": round(sum(r.agent_s for r in rows), 3),
        "per_task": ratios(per_task),
        "per_category": ratios(per_category),
        "per_difficulty": ratios(per_difficulty),
        "per_split": ratios(per_split),
        "mean_ttft_s": _mean_of([r.ttft_s for r in rows]),
        "mutants_killed": sum(r.mutants_killed or 0 for r in rows),
        "mutants_total": sum(r.mutants_total or 0 for r in rows),
    }
