import pytest

from harnesslab.bench.task import TASKS_DIR, list_task_ids, load_task, materialize, verify
from harnesslab.cli import main
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import Workspace, default_tools


def test_tasks_are_listed():
    assert "bugfix-001" in list_task_ids()


def test_invalid_task_ids_are_rejected():
    for bad in ["../etc", "A", "a/b", ""]:
        with pytest.raises(ValueError):
            load_task(bad)
    with pytest.raises(FileNotFoundError):
        load_task("does-not-exist")


@pytest.mark.parametrize("task_id", list_task_ids())
def test_unsolved_task_fails_hidden_tests(task_id, tmp_path):
    """Verifier sanity: the untouched starting workspace must NOT pass."""
    task = load_task(task_id)
    materialize(task, tmp_path)
    assert verify(task, tmp_path).passed is False


@pytest.mark.parametrize("task_id", list_task_ids())
def test_reference_trajectory_solves_task(task_id, tmp_path):
    """Harness regression test: the recorded solution must pass through the real loop."""
    task = load_task(task_id)
    workspace = Workspace(tmp_path)
    materialize(task, workspace.root)
    model = ScriptedModel.from_file(task.reference_trajectory)
    result = run_agent(model, default_tools(workspace), task.prompt, max_steps=task.max_steps)
    assert result.stop_reason == "done"
    assert verify(task, workspace.root).passed is True


def test_hidden_tests_are_not_in_the_starting_workspace(tmp_path):
    task = load_task("bugfix-001")
    materialize(task, tmp_path)
    assert not list(tmp_path.rglob("*hidden*"))


def test_tasks_dir_is_packaged():
    assert (TASKS_DIR / "bugfix-001" / "task.json").is_file()


def test_cli_run_passes_and_writes_trace(tmp_path, capsys):
    trace = tmp_path / "trace.jsonl"
    assert main(["run", "--task", "bugfix-001", "--trace", str(trace)]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and trace.is_file()


def test_cli_run_unknown_task(capsys):
    assert main(["run", "--task", "nope"]) == 2


def test_cli_tasks(capsys):
    assert main(["tasks"]) == 0
    assert "bugfix-001" in capsys.readouterr().out
