"""Benchmark tasks: loading, workspace setup, and hidden-test verification.

Task layout (``bench/tasks/<id>/``):

    task.json                  id, title, prompt, test_command, max_steps
    workspace/                 files the agent starts with (includes visible tests)
    hidden/                    files copied in only at verification time (hidden tests)
    reference_trajectory.json  a scripted solution, used as a harness regression test
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from harnesslab.core.tools import run_shell

TASKS_DIR = Path(__file__).parent / "tasks"
_TASK_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    prompt: str
    test_command: str
    max_steps: int
    root: Path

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


def list_task_ids(tasks_dir: Path = TASKS_DIR) -> list[str]:
    if not tasks_dir.is_dir():
        return []
    return sorted(p.name for p in tasks_dir.iterdir() if (p / "task.json").is_file())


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
    )


def materialize(task: Task, destination: Path) -> None:
    """Copy the task's starting workspace into ``destination``."""
    shutil.copytree(task.workspace_dir, destination, dirs_exist_ok=True)


def verify(task: Task, workspace: Path, timeout_s: float = 120) -> VerifyResult:
    """Copy the hidden tests into the workspace and run the task's test command.

    The agent's own claim of success is ignored; only these tests decide.
    """
    shutil.copytree(task.hidden_dir, workspace, dirs_exist_ok=True)
    try:
        returncode, output = run_shell(task.test_command, workspace, timeout_s)
    except subprocess.TimeoutExpired:
        return VerifyResult(False, -1, f"verification timed out after {timeout_s}s")
    return VerifyResult(returncode == 0, returncode, output)
