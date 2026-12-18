"""Benchmark tasks: loading, workspace setup, and hidden-test verification.

Task layout (``bench/tasks/<id>/``):

    task.json                  id, title, prompt, test_command, max_steps, category,
                               difficulty, split; optional: test_dirs, min_tests
    workspace/                 files the agent starts with (includes visible tests)
    hidden/                    files added only at verification time (hidden tests)
    decoys/<name>/             plausible WRONG fixes (files overlaid on the workspace); each must
                               pass the visible tests and fail the hidden ones
    reference_trajectory.json  a scripted solution, used as a harness regression test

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

CATEGORIES = ("bugfix", "multi-file", "feature", "refactor")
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

    @property
    def decoys_dir(self) -> Path:
        return self.root / "decoys"

    def decoy_names(self) -> list[str]:
        if not self.decoys_dir.is_dir():
            return []
        return sorted(p.name for p in self.decoys_dir.iterdir() if p.is_dir())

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


def list_task_ids(tasks_dir: Path = TASKS_DIR) -> list[str]:
    if not tasks_dir.is_dir():
        return []
    return sorted(p.name for p in tasks_dir.iterdir() if (p / "task.json").is_file())


def _safe_relative_dir(value: str) -> str:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"invalid test_dirs entry: {value!r}")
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
        test_dirs=tuple(_safe_relative_dir(d) for d in raw.get("test_dirs", ["tests"])),
        min_tests=int(raw.get("min_tests", 0)),
        category=str(raw.get("category", "")),
        difficulty=int(raw.get("difficulty", 0)),
        split=str(raw.get("split", "")),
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
    """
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
