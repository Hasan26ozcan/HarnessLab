"""Task validation: the checks every benchmark task must pass before it is trusted."""

from __future__ import annotations

import tempfile
from pathlib import Path

from harnesslab.bench.task import Task, materialize, verify
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import Workspace, default_tools


def validate_task(task: Task) -> list[str]:
    """Return a list of problems with ``task``; an empty list means it is valid."""
    problems: list[str] = []

    if not task.workspace_dir.is_dir():
        problems.append("missing workspace/ directory")
    if not task.hidden_dir.is_dir() or not any(task.hidden_dir.rglob("*.py")):
        problems.append("missing hidden/ tests")
    if not task.reference_trajectory.is_file():
        problems.append("missing reference_trajectory.json")
    if problems:
        return problems  # nothing else can be checked

    def files(root: Path) -> set[Path]:
        return {p.relative_to(root) for p in root.rglob("*") if p.is_file()}

    visible, hidden = files(task.workspace_dir), files(task.hidden_dir)
    for clash in sorted(visible & hidden):
        problems.append(f"hidden file also exists in workspace: {clash}")
    if not any(task.workspace_dir.joinpath(d).is_dir() for d in task.test_dirs):
        problems.append("workspace has no visible test directory")
    if task.min_tests <= 0:
        problems.append("min_tests is not set (a deleted test would go unnoticed)")

    with tempfile.TemporaryDirectory(prefix="harnesslab-validate-") as tmp:
        # 1. The verifier must not be vacuous: the untouched workspace must fail.
        untouched = Path(tmp) / "untouched"
        materialize(task, untouched)
        before = verify(task, untouched)
        if before.passed:
            problems.append("hidden tests pass on the untouched workspace (vacuous task)")
        elif before.tests_run is not None and task.min_tests and before.tests_run != task.min_tests:
            problems.append(
                f"min_tests is {task.min_tests} but {before.tests_run} tests run; keep them equal"
            )

        # 2. The reference trajectory must solve the task through the real loop.
        solved = Path(tmp) / "solved"
        workspace = Workspace(solved)
        materialize(task, workspace.root)
        try:
            model = ScriptedModel.from_file(task.reference_trajectory)
        except (ValueError, KeyError) as exc:
            problems.append(f"reference trajectory is malformed: {exc}")
            return problems
        result = run_agent(model, default_tools(workspace), task.prompt, max_steps=task.max_steps)
        if result.stop_reason != "done":
            problems.append(
                f"reference trajectory stopped with {result.stop_reason!r}"
                + (f" ({result.error})" if result.error else "")
            )
        elif any(r.is_error for step in result.steps for r in step.tool_results):
            problems.append("reference trajectory contains tool errors")
        after = verify(task, workspace.root)
        if not after.passed:
            problems.append("reference trajectory does not pass the hidden tests")
        elif after.tests_run is not None and before.tests_run not in (None, after.tests_run):
            problems.append("test count differs between unsolved and solved runs")

    return problems
