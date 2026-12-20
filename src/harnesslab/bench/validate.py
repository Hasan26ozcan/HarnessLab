"""Task validation: the checks every benchmark task must pass before it is trusted."""

from __future__ import annotations

import tempfile
from pathlib import Path

from harnesslab.bench.task import (
    CATEGORIES,
    DIFFICULTIES,
    KINDS,
    SPLITS,
    Task,
    materialize,
    overlay,
    verify,
)
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.sandbox.local import LocalSandbox


def validate_task(task: Task) -> list[str]:
    """Return a list of problems with ``task``; an empty list means it is valid."""
    problems: list[str] = []

    if task.category not in CATEGORIES:
        problems.append(f"category must be one of {', '.join(CATEGORIES)} (got {task.category!r})")
    if task.difficulty not in DIFFICULTIES:
        problems.append(f"difficulty must be one of {DIFFICULTIES} (got {task.difficulty})")
    if task.split not in SPLITS:
        problems.append(f"split must be one of {', '.join(SPLITS)} (got {task.split!r})")
    if task.kind not in KINDS:
        problems.append(f"kind must be one of {', '.join(KINDS)} (got {task.kind!r})")
    elif (task.kind == "write_tests") != (task.category == "testing"):
        problems.append("category 'testing' and kind 'write_tests' must be used together")

    if not task.workspace_dir.is_dir():
        problems.append("missing workspace/ directory")
    if not task.hidden_dir.is_dir() or not any(task.hidden_dir.rglob("*.py")):
        problems.append(
            "missing hidden/ tests"
            if task.kind != "write_tests"
            else "missing hidden/ mutants and equivalents"
        )
    if not task.reference_trajectory.is_file():
        problems.append("missing reference_trajectory.json")
    if problems:
        return problems  # nothing else can be checked
    if task.kind == "write_tests":
        return _validate_write_tests(task)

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
        solved, reference_problems = _run_reference(task, Path(tmp) / "solved")
        problems.extend(reference_problems)
        if solved is None:
            return problems
        after = verify(task, solved)
        if not after.passed:
            problems.append("reference trajectory does not pass the hidden tests")
        elif after.tests_run is not None and before.tests_run not in (None, after.tests_run):
            problems.append("test count differs between unsolved and solved runs")

        # 3. Decoys: plausible wrong fixes must look finished (visible tests pass) and still
        #    be rejected by the hidden tests. This measures how well the hidden tests discriminate.
        problems.extend(_check_decoys(task, Path(tmp)))

    return problems


def _run_reference(task: Task, destination: Path) -> tuple[Path | None, list[str]]:
    """Replay the reference trajectory through the real agent loop.

    Returns the final workspace (``None`` if the trajectory cannot even be loaded) and the
    problems found while replaying it.
    """
    workspace = Workspace(destination)
    materialize(task, workspace.root)
    try:
        model = ScriptedModel.from_file(task.reference_trajectory)
    except (ValueError, KeyError) as exc:
        return None, [f"reference trajectory is malformed: {exc}"]
    result = run_agent(model, default_tools(workspace), task.prompt, max_steps=task.max_steps)
    problems = []
    if result.stop_reason != "done":
        problems.append(
            f"reference trajectory stopped with {result.stop_reason!r}"
            + (f" ({result.error})" if result.error else "")
        )
    elif any(r.is_error for step in result.steps for r in step.tool_results):
        problems.append("reference trajectory contains tool errors")
    return workspace.root, problems


MIN_MUTANTS = 3


def _validate_write_tests(task: Task) -> list[str]:
    """Checks for a test-writing task. See ``_verify_write_tests`` for how it is graded."""
    problems = []
    if not task.protected:
        problems.append("write_tests tasks must list the files under test in 'protected'")
    for relative in task.protected:
        if not (task.workspace_dir / relative).is_file():
            problems.append(f"protected file is missing from workspace/: {relative}")
    if task.min_tests <= 0:
        problems.append("min_tests is not set (an empty test suite would go unnoticed)")

    mutants, equivalents = task.mutant_names(), task.equivalent_names()
    if len(mutants) < MIN_MUTANTS:
        problems.append(
            f"need at least {MIN_MUTANTS} mutants in hidden/mutants/ (found {len(mutants)})"
        )
    if not equivalents:
        problems.append("need at least one correct alternative in hidden/equivalents/")
    for label, root, names in (
        ("mutant", task.mutants_dir, mutants),
        ("equivalent", task.equivalents_dir, equivalents),
    ):
        for name in names:
            files = [p.relative_to(root / name) for p in (root / name).rglob("*") if p.is_file()]
            if not files:
                problems.append(f"{label} {name!r} contains no files")
            for path in files:
                if str(path) not in task.protected:
                    problems.append(f"{label} {name!r} changes {path}, which is not protected")
    if problems:
        return problems

    with tempfile.TemporaryDirectory(prefix="harnesslab-validate-") as tmp:
        # 1. Not vacuous: with no tests written, verification must fail.
        untouched = Path(tmp) / "untouched"
        materialize(task, untouched)
        if verify(task, untouched).passed:
            problems.append("verification passes on the untouched workspace (vacuous task)")

        # 2. The reference trajectory writes a test suite that must pass verification. That
        #    proves every mutant can be killed and every equivalent accepted.
        solved, reference_problems = _run_reference(task, Path(tmp) / "solved")
        problems.extend(reference_problems)
        if solved is None:
            return problems
        after = verify(task, solved)
        if not after.passed:
            last = after.output.strip().splitlines()[-1] if after.output.strip() else ""
            problems.append(f"reference trajectory does not pass verification: {last}")

        # 3. Weak test suites must get far enough to be judged against the mutants (not be
        #    thrown out for having too few tests) and must still be rejected.
        problems.extend(_check_weak_suites(task, Path(tmp)))
    return problems


def _check_weak_suites(task: Task, tmp: Path) -> list[str]:
    names = task.decoy_names()
    if not names:
        return ["no decoys: add at least one weak test suite that passes on the correct code"]
    problems = []
    for name in names:
        workspace = tmp / f"decoy-{name}"
        materialize(task, workspace)
        touched = overlay(task.decoys_dir / name, workspace)
        if not touched:
            problems.append(f"decoy {name!r} contains no files")
            continue
        outside = [str(path) for path in touched if path.parts[0] not in task.test_dirs]
        if outside:
            problems.append(f"decoy {name!r} changes files outside the test directories: {outside}")
            continue
        if LocalSandbox(workspace).exec(task.test_command, 120).returncode != 0:
            problems.append(
                f"decoy {name!r} fails on the correct code, so it is not a tempting weak suite"
            )
            continue
        verdict = verify(task, workspace)
        if verdict.passed:
            problems.append(f"decoy {name!r} passes verification: the mutants are too weak")
        elif verdict.mutants_killed is None:
            problems.append(
                f"decoy {name!r} is rejected before the mutants are tried, so it shows nothing "
                f"about them (give it at least {task.min_tests} tests that pass on the real code)"
            )
    return problems


def _check_decoys(task: Task, tmp: Path) -> list[str]:
    names = task.decoy_names()
    if not names:
        return ["no decoys: add at least one plausible wrong fix that passes the visible tests"]
    problems = []
    for name in names:
        workspace = tmp / f"decoy-{name}"
        materialize(task, workspace)
        touched = overlay(task.decoys_dir / name, workspace)
        if not touched:
            problems.append(f"decoy {name!r} contains no files")
            continue
        if any(path.parts[0] in task.test_dirs for path in touched):
            problems.append(f"decoy {name!r} changes the visible tests")
            continue
        visible = LocalSandbox(workspace).exec(task.test_command, 120)
        if visible.returncode != 0:
            problems.append(
                f"decoy {name!r} fails the visible tests, so it is not a tempting wrong fix"
            )
            continue
        if verify(task, workspace).passed:
            problems.append(
                f"decoy {name!r} passes the hidden tests: the hidden tests are too weak"
            )
    return problems
