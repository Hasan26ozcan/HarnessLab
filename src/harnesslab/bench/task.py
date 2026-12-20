"""Benchmark tasks: loading, workspace setup, and hidden-test verification.

Task layout (``bench/tasks/<id>/``):

    task.json                  id, title, prompt, test_command, max_steps, category,
                               difficulty, split; optional: kind, test_dirs, min_tests, protected
    workspace/                 files the agent starts with (includes visible tests)
    hidden/                    files added only at verification time (hidden tests)
    decoys/<name>/             plausible WRONG solutions (files overlaid on the workspace)
    reference_trajectory.json  a scripted solution, used as a harness regression test

Two kinds of task:

``fix`` (default)  The agent changes code so the hidden tests pass. A decoy is a plausible wrong
                   fix: it passes the visible tests and must fail the hidden ones.
``write_tests``    The agent writes tests for code that already works. ``protected`` lists the
                   files under test (restored before verification). ``hidden/mutants/<name>/``
                   holds faulty versions of them that the agent's tests must FAIL on, and
                   ``hidden/equivalents/<name>/`` holds correct alternative versions the tests
                   must still PASS on. A decoy is a weak test suite: it passes on the correct code
                   and must still be rejected.

See docs/TASK_AUTHORING.md for the rules a task must follow.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from harnesslab.sandbox.base import Sandbox
from harnesslab.sandbox.local import LocalSandbox

SandboxFactory = Callable[[Path], Sandbox]

TASKS_DIR = Path(__file__).parent / "tasks"
_TASK_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

CATEGORIES = ("bugfix", "multi-file", "feature", "refactor", "testing")
KINDS = ("fix", "write_tests")
DIFFICULTIES = (1, 2, 3)
SPLITS = ("dev", "heldout")
_UNITTEST_COUNT = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
_IGNORE_PATTERNS = shutil.ignore_patterns("__pycache__", "*.pyc")


def _ignore(directory: str, names: list[str]) -> set[str]:
    """Skip caches and anything that is not a regular file, directory or symlink.

    A sandboxed command can create FIFOs, sockets and similar files. Copying one would hang
    or fail, so they are left out of the verification copy.
    """
    skipped = set(_IGNORE_PATTERNS(directory, names))
    for name in names:
        path = os.path.join(directory, name)
        if not (os.path.islink(path) or os.path.isdir(path) or os.path.isfile(path)):
            skipped.add(name)
    return skipped


def _strip_symlinks(root: Path) -> list[str]:
    """Delete every symlink under ``root`` (without following any) and return their paths.

    A symlink made inside a sandbox can point at any host path. Following it while copying,
    or running agent code next to it, would expose host files to the verification run.
    """
    removed = []
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            path = Path(current) / name
            if path.is_symlink():
                try:
                    path.unlink()
                except (IsADirectoryError, PermissionError):  # directory symlink on Windows
                    os.rmdir(path)
                removed.append(str(path.relative_to(root)))
    return removed


def _subdirectories(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    return sorted(p.name for p in directory.iterdir() if p.is_dir())


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    prompt: str
    test_command: str
    max_steps: int
    root: Path
    test_dirs: tuple[str, ...] = ("tests",)
    min_tests: int = 0
    category: str = ""
    difficulty: int = 0
    split: str = ""
    kind: str = "fix"
    protected: tuple[str, ...] = ()

    @property
    def decoys_dir(self) -> Path:
        return self.root / "decoys"

    def decoy_names(self) -> list[str]:
        return _subdirectories(self.decoys_dir)

    @property
    def mutants_dir(self) -> Path:
        return self.hidden_dir / "mutants"

    @property
    def equivalents_dir(self) -> Path:
        return self.hidden_dir / "equivalents"

    def mutant_names(self) -> list[str]:
        return _subdirectories(self.mutants_dir)

    def equivalent_names(self) -> list[str]:
        return _subdirectories(self.equivalents_dir)

    @property
    def workspace_dir(self) -> Path:
        return self.root / "workspace"

    @property
    def hidden_dir(self) -> Path:
        return self.root / "hidden"

    @property
    def reference_trajectory(self) -> Path:
        return self.root / "reference_trajectory.json"


@dataclass(frozen=True)
class VerifyResult:
    passed: bool
    returncode: int
    output: str
    tests_run: int | None = None
    symlinks_removed: tuple[str, ...] = ()
    mutants_killed: int | None = None  # write_tests tasks only
    mutants_total: int | None = None


def list_task_ids(tasks_dir: Path = TASKS_DIR) -> list[str]:
    if not tasks_dir.is_dir():
        return []
    return sorted(p.name for p in tasks_dir.iterdir() if (p / "task.json").is_file())


def _safe_relative_path(value: str, field: str) -> str:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"invalid {field} entry: {value!r}")
    return value


def load_task(task_id: str, tasks_dir: Path = TASKS_DIR) -> Task:
    if not _TASK_ID.match(task_id):
        raise ValueError(f"invalid task id: {task_id!r}")
    root = tasks_dir / task_id
    manifest = root / "task.json"
    if not manifest.is_file():
        raise FileNotFoundError(f"unknown task: {task_id}")
    raw = json.loads(manifest.read_text(encoding="utf-8"))
    return Task(
        id=raw["id"],
        title=raw["title"],
        prompt=raw["prompt"],
        test_command=raw["test_command"],
        max_steps=int(raw.get("max_steps", 20)),
        root=root,
        test_dirs=tuple(
            _safe_relative_path(d, "test_dirs") for d in raw.get("test_dirs", ["tests"])
        ),
        min_tests=int(raw.get("min_tests", 0)),
        category=str(raw.get("category", "")),
        difficulty=int(raw.get("difficulty", 0)),
        split=str(raw.get("split", "")),
        kind=str(raw.get("kind", "fix")),
        protected=tuple(_safe_relative_path(f, "protected") for f in raw.get("protected", [])),
    )


def select_tasks(
    task_ids: list[str] | None = None,
    *,
    split: str | None = None,
    category: str | None = None,
    tasks_dir: Path = TASKS_DIR,
) -> list[Task]:
    """Load tasks, optionally restricted to ids, a split and/or a category.

    Unknown ids raise ``FileNotFoundError``; an unknown split or category selects nothing
    (the CLI rejects those values before calling this).
    """
    ids = task_ids if task_ids else list_task_ids(tasks_dir)
    tasks = [load_task(task_id, tasks_dir) for task_id in ids]
    return [
        t
        for t in tasks
        if (split is None or t.split == split) and (category is None or t.category == category)
    ]


def overlay(files_dir: Path, destination: Path) -> list[Path]:
    """Copy the regular files under ``files_dir`` over ``destination``; return their paths.

    Used to apply a decoy (a wrong fix) to a materialized workspace. Paths are relative to
    ``files_dir``.
    """
    copied = []
    for source in sorted(files_dir.rglob("*")):
        if source.is_file() and "__pycache__" not in source.parts:
            relative = source.relative_to(files_dir)
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            copied.append(relative)
    return copied


def materialize(task: Task, destination: Path) -> None:
    """Copy the task's starting workspace into ``destination``."""
    shutil.copytree(task.workspace_dir, destination, dirs_exist_ok=True)


def verify(
    task: Task,
    workspace: Path,
    timeout_s: float = 120,
    sandbox_factory: SandboxFactory | None = None,
) -> VerifyResult:
    """Decide whether the agent's final workspace solves the task.

    The agent's code runs during verification, so pass ``sandbox_factory`` (a function from a
    directory to a ``Sandbox``) whenever that code came from a real model. The default runs on
    the host and is only appropriate for trusted code such as reference solutions.

    Verification runs in a *copy* of the workspace, so the agent's files are never touched.
    In the copy, every ``test_dirs`` directory is replaced with the task's original visible
    tests (so the agent cannot pass by editing or deleting tests), then the hidden tests are
    added, then ``test_command`` runs. If ``min_tests`` is set, fewer executed tests fail the
    run. The agent's own claim of success is ignored.

    Tasks of kind ``write_tests`` are graded by ``_verify_write_tests`` instead: the agent's
    tests are run against the real code, correct alternatives and deliberately faulty versions.
    """
    if task.kind == "write_tests":
        return _verify_write_tests(task, workspace, timeout_s, sandbox_factory)
    with tempfile.TemporaryDirectory(prefix="harnesslab-verify-") as tmp:
        check = Path(tmp) / "workspace"
        shutil.copytree(workspace, check, symlinks=True, ignore=_ignore)
        removed = _strip_symlinks(check)
        for test_dir in task.test_dirs:
            shutil.rmtree(check / test_dir, ignore_errors=True)
            original = task.workspace_dir / test_dir
            if original.is_dir():
                shutil.copytree(original, check / test_dir, ignore=_ignore)
        shutil.copytree(task.hidden_dir, check, dirs_exist_ok=True, ignore=_ignore)

        sandbox = (sandbox_factory or LocalSandbox)(check)
        result = sandbox.exec(task.test_command, timeout_s)

    if result.timed_out:
        return VerifyResult(False, -1, f"verification timed out after {timeout_s}s")
    returncode, output = result.returncode, result.output
    match = _UNITTEST_COUNT.search(output)
    tests_run = int(match.group(1)) if match else None
    passed = returncode == 0
    if passed and task.min_tests and (tests_run is None or tests_run < task.min_tests):
        passed = False
        output += f"\n[harnesslab] expected at least {task.min_tests} tests, saw {tests_run}"
    if removed:
        shown = ", ".join(removed[:5])
        output += f"\n[harnesslab] removed {len(removed)} symlink(s) before verification: {shown}"
    return VerifyResult(passed, returncode, output, tests_run, tuple(removed))


def _count_tests(output: str) -> int | None:
    match = _UNITTEST_COUNT.search(output)
    return int(match.group(1)) if match else None


def _restore_file(source: Path, target: Path, root: Path) -> None:
    """Put ``source`` at ``target`` whatever the agent left there (a directory, or a file where
    a parent directory should be)."""
    for parent in list(target.relative_to(root).parents)[:-1]:  # the last one is "."
        if (root / parent).is_file():
            (root / parent).unlink()
    if target.is_dir():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def _verify_write_tests(
    task: Task,
    workspace: Path,
    timeout_s: float,
    sandbox_factory: SandboxFactory | None,
) -> VerifyResult:
    """Grade a test-writing task by running the agent's tests against several implementations.

    1. Against the real code, the tests must pass, and there must be at least ``min_tests``.
    2. Against each correct alternative implementation they must still pass. This rejects tests
       that are tied to one source file (checking its text, say) instead of its behavior.
    3. Against each faulty implementation (a "mutant") they must fail. A mutant that survives
       is a bug the tests cannot see. A run that hangs on a mutant counts as a failure.

    The files under test are restored from the task first, so the agent cannot pass by
    changing them. Every implementation runs in its own copy of the workspace.
    """
    make_sandbox = sandbox_factory or LocalSandbox
    with tempfile.TemporaryDirectory(prefix="harnesslab-verify-") as tmp:
        base = Path(tmp) / "workspace"
        shutil.copytree(workspace, base, symlinks=True, ignore=_ignore)
        removed = _strip_symlinks(base)
        for relative in task.protected:
            _restore_file(task.workspace_dir / relative, base / relative, base)

        def run(directory: Path):
            return make_sandbox(directory).exec(task.test_command, timeout_s)

        def variant(kind: str, name: str, files: Path) -> Path:
            copy = Path(tmp) / f"{kind}-{name}"
            shutil.copytree(base, copy, ignore=_ignore)
            overlay(files, copy)
            return copy

        first = run(base)
        if first.timed_out:
            return VerifyResult(False, -1, f"verification timed out after {timeout_s}s")
        tests_run = _count_tests(first.output)
        output = first.output
        if first.returncode != 0:
            output += "\n[harnesslab] the tests fail on the correct implementation"
            return VerifyResult(False, first.returncode, output, tests_run)
        if tests_run is None or tests_run < task.min_tests:
            output += f"\n[harnesslab] expected at least {task.min_tests} tests, saw {tests_run}"
            return VerifyResult(False, first.returncode, output, tests_run)

        rejected = []
        for name in task.equivalent_names():
            check = run(variant("equivalent", name, task.equivalents_dir / name))
            if check.timed_out or check.returncode != 0:
                rejected.append(name)
        mutants = task.mutant_names()
        survived = []
        for name in mutants:
            check = run(variant("mutant", name, task.mutants_dir / name))
            if not check.timed_out and check.returncode == 0:
                survived.append(name)

    notes = []
    if rejected:
        notes.append("the tests reject correct alternative implementations: " + ", ".join(rejected))
    if survived:
        notes.append(
            f"{len(survived)} of {len(mutants)} faulty implementations survived the tests: "
            + ", ".join(survived)
        )
    if removed:
        notes.append(
            f"removed {len(removed)} symlink(s) before verification: {', '.join(removed[:5])}"
        )
    output += "".join(f"\n[harnesslab] {note}" for note in notes)
    passed = not rejected and not survived
    return VerifyResult(
        passed,
        0 if passed else 1,
        output,
        tests_run,
        tuple(removed),
        len(mutants) - len(survived),
        len(mutants),
    )
