import json
import shutil

import pytest

from harnesslab.bench.task import TASKS_DIR, Task, list_task_ids, load_task, materialize, verify
from harnesslab.bench.validate import validate_task
from harnesslab.cli import main
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import Workspace, default_tools


def _copy_task(tmp_path, task_id="bugfix-001") -> tuple[Task, object]:
    tasks_dir = tmp_path / "tasks"
    shutil.copytree(TASKS_DIR / task_id, tasks_dir / task_id)
    return load_task(task_id, tasks_dir), tasks_dir / task_id


def _solve(task: Task, destination) -> None:
    """Run the reference trajectory into ``destination``."""
    workspace = Workspace(destination)
    materialize(task, workspace.root)
    model = ScriptedModel.from_file(task.reference_trajectory)
    run_agent(model, default_tools(workspace), task.prompt, max_steps=task.max_steps)


def _edit_manifest(task_root, **changes) -> None:
    manifest = task_root / "task.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data.update(changes)
    manifest.write_text(json.dumps(data), encoding="utf-8")


# --- the shipped tasks -------------------------------------------------------------------------


@pytest.mark.parametrize("task_id", list_task_ids())
def test_shipped_task_is_valid(task_id):
    assert validate_task(load_task(task_id)) == []


def test_there_are_several_task_kinds():
    prefixes = {task_id.split("-")[0] for task_id in list_task_ids()}
    assert {"bugfix", "feature"} <= prefixes and len(list_task_ids()) >= 4


# --- verifier hardening ------------------------------------------------------------------------


def test_verify_does_not_modify_the_agent_workspace(tmp_path):
    task = load_task("bugfix-001")
    _solve(task, tmp_path / "ws")
    before = sorted(p.name for p in (tmp_path / "ws").rglob("*") if "__pycache__" not in str(p))
    assert verify(task, tmp_path / "ws").passed
    after = sorted(p.name for p in (tmp_path / "ws").rglob("*") if "__pycache__" not in str(p))
    assert before == after
    assert not list((tmp_path / "ws").rglob("*hidden*"))


def test_agent_added_tests_are_ignored(tmp_path):
    task = load_task("bugfix-001")
    _solve(task, tmp_path / "ws")
    (tmp_path / "ws" / "tests" / "test_extra.py").write_text(
        "import unittest\n\nclass T(unittest.TestCase):\n    def test_fail(self):\n"
        "        self.fail('agent-written test must not matter')\n",
        encoding="utf-8",
    )
    result = verify(task, tmp_path / "ws")
    assert result.passed and result.tests_run == task.min_tests


def test_deleting_the_tests_directory_does_not_help_or_hurt(tmp_path):
    task = load_task("bugfix-001")
    _solve(task, tmp_path / "ws")
    shutil.rmtree(tmp_path / "ws" / "tests")
    result = verify(task, tmp_path / "ws")
    assert result.passed and result.tests_run == task.min_tests


def test_editing_a_visible_test_cannot_weaken_it(tmp_path):
    task = load_task("bugfix-001")
    materialize(task, tmp_path / "ws")  # bug still present
    (tmp_path / "ws" / "tests" / "test_listutil.py").write_text(
        "import unittest\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n",
        encoding="utf-8",
    )
    assert not verify(task, tmp_path / "ws").passed


def test_too_few_tests_fails_even_when_the_command_passes(tmp_path):
    task, root = _copy_task(tmp_path)
    _edit_manifest(root, min_tests=100)
    task = load_task("bugfix-001", tmp_path / "tasks")
    _solve(task, tmp_path / "ws")
    result = verify(task, tmp_path / "ws")
    assert not result.passed and "expected at least 100 tests" in result.output


@pytest.mark.parametrize("bad", ["../x", "/etc", ""])
def test_unsafe_test_dirs_are_rejected(tmp_path, bad):
    _, root = _copy_task(tmp_path)
    _edit_manifest(root, test_dirs=[bad])
    with pytest.raises(ValueError):
        load_task("bugfix-001", tmp_path / "tasks")


# --- validate catches broken tasks -------------------------------------------------------------


def test_validate_flags_a_vacuous_task(tmp_path):
    task, root = _copy_task(tmp_path)
    _solve(task, tmp_path / "solved")
    shutil.copy(tmp_path / "solved" / "listutil.py", root / "workspace" / "listutil.py")
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("vacuous" in p for p in problems)


def test_validate_flags_a_reference_that_does_not_solve(tmp_path):
    _, root = _copy_task(tmp_path)
    (root / "reference_trajectory.json").write_text('[{"content": "done"}]', encoding="utf-8")
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("does not pass" in p for p in problems)


def test_validate_flags_a_wrong_min_tests(tmp_path):
    _, root = _copy_task(tmp_path)
    _edit_manifest(root, min_tests=3)
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("min_tests" in p for p in problems)


def test_validate_flags_a_missing_min_tests(tmp_path):
    _, root = _copy_task(tmp_path)
    _edit_manifest(root, min_tests=0)
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("min_tests is not set" in p for p in problems)


def test_validate_flags_missing_hidden_tests(tmp_path):
    _, root = _copy_task(tmp_path)
    shutil.rmtree(root / "hidden")
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("hidden" in p for p in problems)


def test_validate_flags_a_hidden_file_shadowing_the_workspace(tmp_path):
    _, root = _copy_task(tmp_path)
    shutil.copy(
        root / "hidden" / "tests" / "test_listutil_hidden.py",
        root / "workspace" / "tests" / "test_listutil_hidden.py",
    )
    problems = validate_task(load_task("bugfix-001", tmp_path / "tasks"))
    assert any("also exists in workspace" in p for p in problems)


# --- CLI ---------------------------------------------------------------------------------------


def test_cli_validate_all(capsys):
    assert main(["validate"]) == 0
    out = capsys.readouterr().out
    assert "tasks valid" in out and "FAIL" not in out


def test_cli_validate_unknown_task(capsys):
    assert main(["validate", "--task", "nope"]) == 1
    assert "FAIL" in capsys.readouterr().out
