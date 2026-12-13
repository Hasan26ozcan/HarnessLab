"""`validate_task` must catch each way a task can be broken, not only pass good tasks."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from harnesslab.bench.task import TASKS_DIR, Task, load_task, verify
from harnesslab.bench.validate import validate_task


@pytest.fixture
def make_task(tmp_path):
    """Copy a shipped task into tmp_path, let the test break it, and load it."""

    def build(source: str = "bugfix-001", edit=None) -> Task:
        tasks_dir = tmp_path / "tasks"
        root = tasks_dir / source
        shutil.copytree(TASKS_DIR / source, root)
        if edit is not None:
            edit(root)
        return load_task(source, tasks_dir)

    return build


def _edit_manifest(root: Path, **changes) -> None:
    manifest = root / "task.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data.update(changes)
    manifest.write_text(json.dumps(data), encoding="utf-8")


def test_an_unmodified_copy_is_valid(make_task):
    assert validate_task(make_task()) == []


def test_missing_workspace_is_reported(make_task):
    task = make_task(edit=lambda root: shutil.rmtree(root / "workspace"))
    assert "missing workspace/ directory" in validate_task(task)


def test_missing_hidden_tests_are_reported(make_task):
    task = make_task(edit=lambda root: shutil.rmtree(root / "hidden"))
    assert "missing hidden/ tests" in validate_task(task)


def test_hidden_directory_without_python_files_is_reported(make_task):
    def edit(root):
        for path in (root / "hidden").rglob("*.py"):
            path.unlink()

    assert "missing hidden/ tests" in validate_task(make_task(edit=edit))


def test_missing_reference_trajectory_is_reported(make_task):
    task = make_task(edit=lambda root: (root / "reference_trajectory.json").unlink())
    assert "missing reference_trajectory.json" in validate_task(task)


def test_a_hidden_file_that_also_exists_in_the_workspace_is_reported(make_task):
    def edit(root):
        hidden = next((root / "hidden").rglob("*.py"))
        target = root / "workspace" / hidden.relative_to(root / "hidden")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(hidden, target)

    problems = validate_task(make_task(edit=edit))
    assert any(p.startswith("hidden file also exists in workspace") for p in problems)


def test_a_workspace_without_a_visible_test_directory_is_reported(make_task):
    task = make_task(edit=lambda root: _edit_manifest(root, test_dirs=["no_such_dir"]))
    assert "workspace has no visible test directory" in validate_task(task)


def test_an_unset_min_tests_is_reported(make_task):
    task = make_task(edit=lambda root: _edit_manifest(root, min_tests=0))
    assert any("min_tests is not set" in p for p in validate_task(task))


def test_a_wrong_min_tests_is_reported(make_task):
    task = make_task(edit=lambda root: _edit_manifest(root, min_tests=99))
    assert any("keep them equal" in p for p in validate_task(task))


def test_a_vacuous_task_is_reported(make_task):
    """Hidden tests that pass on the untouched workspace prove nothing."""

    def edit(root):
        for path in (root / "hidden").rglob("test_*.py"):
            path.write_text(
                "import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_nothing(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )
        _edit_manifest(root, min_tests=2)  # 1 visible + this 1 hidden test

    problems = validate_task(make_task(edit=edit))
    assert any("vacuous" in p for p in problems), problems


def test_dropping_hidden_tests_fails_verification_through_min_tests(make_task):
    """A hidden suite that shrinks is caught by min_tests, even though what runs passes."""

    def edit(root):
        for path in (root / "hidden").rglob("test_*.py"):
            path.write_text(
                "import unittest\n\nclass T(unittest.TestCase):\n"
                "    def test_nothing(self):\n        self.assertTrue(True)\n",
                encoding="utf-8",
            )

    task = make_task(edit=edit)
    result = verify(task, task.workspace_dir)
    assert not result.passed and "expected at least" in result.output


@pytest.mark.parametrize(
    "content",
    ["not json at all", '[{"tool_calls": [{"name": "read_file"}]}]'],
    ids=["invalid-json", "missing-arguments"],
)
def test_a_malformed_reference_trajectory_is_reported(make_task, content):
    task = make_task(edit=lambda root: (root / "reference_trajectory.json").write_text(content))
    assert any("malformed" in p for p in validate_task(task))


def test_a_trajectory_that_runs_out_of_turns_is_reported(make_task):
    task = make_task(
        edit=lambda root: (root / "reference_trajectory.json").write_text(
            json.dumps(
                [
                    {
                        "content": "looking",
                        "tool_calls": [{"name": "run_command", "arguments": {"command": "true"}}],
                    }
                ]
            )
        )
    )
    assert any("stopped with 'error'" in p for p in validate_task(task))


def test_a_trajectory_with_a_tool_error_is_reported(make_task):
    def edit(root):
        path = root / "reference_trajectory.json"
        turns = json.loads(path.read_text(encoding="utf-8"))
        turns.insert(
            0,
            {
                "content": "",
                "tool_calls": [{"name": "read_file", "arguments": {"path": "missing.py"}}],
            },
        )
        path.write_text(json.dumps(turns), encoding="utf-8")

    assert "reference trajectory contains tool errors" in validate_task(make_task(edit=edit))


def test_a_trajectory_that_does_not_solve_the_task_is_reported(make_task):
    task = make_task(
        edit=lambda root: (root / "reference_trajectory.json").write_text(
            json.dumps([{"content": "I give up."}])
        )
    )
    assert "reference trajectory does not pass the hidden tests" in validate_task(task)


def test_a_test_count_that_changes_after_solving_is_reported(make_task):
    """Tests generated from the solution's behaviour make unsolved and solved runs incomparable."""
    hidden = (
        "import unittest\n"
        "import listutil\n\n"
        "BROKEN = listutil.chunk([1, 2, 3], 2) != [[1, 2], [3]]\n\n"
        "class Generated(unittest.TestCase):\n"
        "    pass\n\n"
        "for i in range(1 if BROKEN else 3):\n"
        "    setattr(Generated, f'test_{i}', lambda self: self.assertFalse(BROKEN))\n"
    )

    def edit(root):
        for path in (root / "hidden").rglob("test_*.py"):
            path.write_text(hidden, encoding="utf-8")
        _edit_manifest(root, min_tests=0)

    problems = validate_task(make_task(edit=edit))
    assert "test count differs between unsolved and solved runs" in problems, problems


def test_verification_times_out_instead_of_hanging(make_task):
    task = make_task(
        edit=lambda root: _edit_manifest(
            root, test_command='python -c "import time; time.sleep(30)"'
        )
    )
    result = verify(task, task.workspace_dir, timeout_s=1)
    assert not result.passed and result.returncode == -1 and "timed out" in result.output
