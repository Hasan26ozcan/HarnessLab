"""Test-writing tasks (kind ``write_tests``): verification against mutants, and validation."""

from __future__ import annotations

import json
import os
import shutil
import textwrap
from pathlib import Path

import pytest

from harnesslab import cli
from harnesslab.bench.runner import TaskResult, summarize
from harnesslab.bench.task import (
    TASKS_DIR,
    Task,
    load_task,
    materialize,
    overlay,
    select_tasks,
    verify,
)
from harnesslab.bench.validate import validate_task
from harnesslab.sandbox.local import LocalSandbox

CMD = "python -m unittest discover -s tests"

MODULE = "def double(x):\n    return x * 2\n"
TESTS = textwrap.dedent(
    """\
    import unittest
    from pkg.mod import double

    class DoubleTest(unittest.TestCase):
        def test_positive(self):
            self.assertEqual(double(2), 4)

        def test_zero(self):
            self.assertEqual(double(0), 0)

        def test_negative(self):
            self.assertEqual(double(-3), -6)
    """
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def mini_task(tmp_path) -> Task:
    """A tiny but complete write_tests task: ``double`` with three mutants and one equivalent."""
    root = tmp_path / "tasks" / "mini-001"
    _write(root / "workspace" / "pkg" / "mod.py", MODULE)
    _write(root / "workspace" / "tests" / "README.md", "Put tests here.\n")
    for name, body in {
        "triples": "return x * 3",
        "adds-one": "return x + x + 1",
        "ignores-negatives": "return x * 2 if x > 0 else 0",
    }.items():
        _write(
            root / "hidden" / "mutants" / name / "pkg" / "mod.py", f"def double(x):\n    {body}\n"
        )
    _write(
        root / "hidden" / "equivalents" / "addition" / "pkg" / "mod.py",
        "def double(x):\n    return x + x\n",
    )
    manifest = {
        "id": "mini-001", "title": "mini", "prompt": "p", "test_command": CMD, "max_steps": 5,
        "min_tests": 3, "kind": "write_tests", "protected": ["pkg/mod.py"], "category": "testing",
        "difficulty": 1, "split": "dev",
    }  # fmt: skip
    _write(root / "task.json", json.dumps(manifest))
    return load_task("mini-001", tmp_path / "tasks")


def _agent_workspace(task: Task, tmp_path: Path, tests: str | None = TESTS) -> Path:
    workspace = tmp_path / "agent"
    materialize(task, workspace)
    if tests is not None:
        _write(workspace / "tests" / "test_double.py", tests)
    return workspace


# ---- loading ---------------------------------------------------------------------------------


def test_task_json_defaults_to_a_fix_task():
    task = load_task("bugfix-001")
    assert task.kind == "fix" and task.protected == ()
    assert task.mutant_names() == [] and task.equivalent_names() == []


def test_a_write_tests_task_lists_its_variants(mini_task):
    assert mini_task.kind == "write_tests" and mini_task.protected == ("pkg/mod.py",)
    assert mini_task.mutant_names() == ["adds-one", "ignores-negatives", "triples"]
    assert mini_task.equivalent_names() == ["addition"]


@pytest.mark.parametrize("bad", ["/etc/passwd", "../outside.py", ""])
def test_protected_paths_must_stay_inside_the_workspace(tmp_path, bad):
    root = tmp_path / "tasks" / "bad-001"
    manifest = {
        "id": "bad-001", "title": "t", "prompt": "p", "test_command": CMD, "protected": [bad],
    }  # fmt: skip
    _write(root / "task.json", json.dumps(manifest))
    with pytest.raises(ValueError, match="invalid protected entry"):
        load_task("bad-001", tmp_path / "tasks")


def test_the_testing_category_can_be_selected():
    tasks = select_tasks(category="testing")
    assert len(tasks) >= 4 and all(t.kind == "write_tests" for t in tasks)


# ---- verification ----------------------------------------------------------------------------


def test_good_tests_pass_and_kill_every_mutant(mini_task, tmp_path):
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path))
    assert result.passed and result.returncode == 0
    assert (result.mutants_killed, result.mutants_total) == (3, 3)
    assert result.tests_run == 3


def test_tests_that_miss_a_mutant_fail_and_name_it(mini_task, tmp_path):
    # Nothing here checks a negative input, so the "ignores-negatives" mutant goes unnoticed.
    weak = textwrap.dedent(
        """\
        import unittest
        from pkg.mod import double

        class WeakTest(unittest.TestCase):
            def test_positive(self):
                self.assertEqual(double(2), 4)

            def test_zero(self):
                self.assertEqual(double(0), 0)

            def test_large(self):
                self.assertEqual(double(50), 100)
        """
    )
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, weak))
    assert not result.passed and result.returncode == 1
    assert result.mutants_killed == 2 and result.mutants_total == 3
    assert "1 of 3 faulty implementations survived the tests: ignores-negatives" in result.output


def test_fewer_tests_than_min_tests_fail_before_mutants_run(mini_task, tmp_path):
    one = TESTS.split("    def test_zero")[0]
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, one))
    assert not result.passed and result.tests_run == 1
    assert "expected at least 3 tests, saw 1" in result.output
    assert result.mutants_killed is None


def test_no_tests_at_all_fail(mini_task, tmp_path):
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, None))
    assert not result.passed and result.tests_run == 0 and result.mutants_total is None


def test_a_test_count_that_cannot_be_read_fails(mini_task, tmp_path):
    task = Task(**{**mini_task.__dict__, "test_command": "python -c pass"})
    result = verify(task, _agent_workspace(task, tmp_path))
    assert not result.passed and result.tests_run is None
    assert "saw None" in result.output


def test_tests_that_fail_on_the_real_code_are_reported(mini_task, tmp_path):
    wrong = TESTS.replace("double(2), 4", "double(2), 5")
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, wrong))
    assert not result.passed and result.returncode != 0 and result.mutants_total is None
    assert "the tests fail on the correct implementation" in result.output


def test_tests_that_hang_on_the_real_code_time_out(mini_task, tmp_path):
    hang = TESTS + "\n    def test_slow(self):\n        import time\n        time.sleep(30)\n"
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, hang), timeout_s=2)
    assert not result.passed and result.returncode == -1 and "timed out" in result.output


def test_tests_tied_to_one_implementation_are_rejected(mini_task, tmp_path):
    coupled = TESTS + (
        "\n    def test_source(self):\n"
        "        import pkg.mod, inspect\n"
        "        self.assertIn('x * 2', inspect.getsource(pkg.mod))\n"
    )
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path, coupled))
    assert not result.passed
    assert "reject correct alternative implementations: addition" in result.output
    assert result.mutants_killed == 3  # they do kill the mutants, but for the wrong reason


def test_a_mutant_that_hangs_the_tests_counts_as_killed(mini_task, tmp_path):
    hang_dir = mini_task.mutants_dir / "spins-forever" / "pkg"
    _write(hang_dir / "mod.py", "def double(x):\n    while True:\n        pass\n")
    result = verify(mini_task, _agent_workspace(mini_task, tmp_path), timeout_s=3)
    assert result.passed and (result.mutants_killed, result.mutants_total) == (4, 4)


def test_the_agent_cannot_pass_by_editing_the_code_under_test(mini_task, tmp_path):
    # The agent changes the module and writes tests that agree with its own version, not the
    # documented one. The module is restored first, so those tests fail on the real code.
    workspace = _agent_workspace(mini_task, tmp_path, TESTS.replace("4)", "6)"))
    _write(workspace / "pkg" / "mod.py", "def double(x):\n    return x * 3\n")
    result = verify(mini_task, workspace)
    assert not result.passed and result.mutants_killed is None
    assert "the tests fail on the correct implementation" in result.output


def test_a_protected_file_replaced_by_a_directory_is_restored(mini_task, tmp_path):
    workspace = _agent_workspace(mini_task, tmp_path)
    (workspace / "pkg" / "mod.py").unlink()
    _write(workspace / "pkg" / "mod.py" / "inner.txt", "x")
    assert verify(mini_task, workspace).passed


def test_a_parent_directory_replaced_by_a_file_is_restored(mini_task, tmp_path):
    workspace = _agent_workspace(mini_task, tmp_path)
    shutil.rmtree(workspace / "pkg")
    _write(workspace / "pkg", "not a directory")
    assert verify(mini_task, workspace).passed


def test_a_deleted_protected_file_is_restored(mini_task, tmp_path):
    workspace = _agent_workspace(mini_task, tmp_path)
    shutil.rmtree(workspace / "pkg")
    assert verify(mini_task, workspace).passed


def test_symlinks_in_the_agent_workspace_are_removed_and_reported(mini_task, tmp_path):
    workspace = _agent_workspace(mini_task, tmp_path)
    secret = tmp_path / "secret.txt"
    secret.write_text("host data", encoding="utf-8")
    os.symlink(secret, workspace / "leak")
    result = verify(mini_task, workspace)
    assert result.passed and result.symlinks_removed == ("leak",)
    assert "removed 1 symlink(s)" in result.output


def test_verification_uses_the_sandbox_factory_for_every_run(mini_task, tmp_path):
    seen = []

    def factory(directory: Path):
        seen.append(directory.name)
        return LocalSandbox(directory)

    verify(mini_task, _agent_workspace(mini_task, tmp_path), sandbox_factory=factory)
    # the real code, one equivalent and three mutants
    assert len(seen) == 5 and seen[0] == "workspace"


def test_stale_bytecode_from_a_variant_is_never_reused(mini_task, tmp_path):
    workspace = _agent_workspace(mini_task, tmp_path)
    # Same size and (within a second) same mtime as the real module: a cache keyed on those
    # would serve the wrong code.
    _write(
        mini_task.mutants_dir / "same-size" / "pkg" / "mod.py", "def double(x):\n    return x * 3\n"
    )
    assert verify(mini_task, workspace).passed


# ---- validation ------------------------------------------------------------------------------


@pytest.fixture
def make_task(tmp_path):
    counter = iter(range(100))

    def build(edit=None, source: str = "testing-001") -> Task:
        tasks_dir = tmp_path / f"copied-{next(counter)}"
        root = tasks_dir / source
        shutil.copytree(TASKS_DIR / source, root)
        if edit is not None:
            edit(root)
        return load_task(source, tasks_dir)

    return build


def _manifest(root: Path, **changes) -> None:
    data = json.loads((root / "task.json").read_text(encoding="utf-8"))
    data.update(changes)
    (root / "task.json").write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("name", ["testing-001", "testing-002", "testing-003", "testing-004"])
def test_the_shipped_test_writing_tasks_are_valid(name):
    assert validate_task(load_task(name)) == []


def test_a_valid_copy_has_no_problems(make_task):
    assert validate_task(make_task()) == []


def test_an_unknown_kind_is_reported(make_task):
    problems = validate_task(make_task(lambda r: _manifest(r, kind="bogus")))
    assert any("kind must be one of" in p for p in problems)


@pytest.mark.parametrize(("kind", "category"), [("fix", "testing"), ("write_tests", "bugfix")])
def test_kind_and_category_must_agree(make_task, kind, category):
    problems = validate_task(make_task(lambda r: _manifest(r, kind=kind, category=category)))
    assert any("must be used together" in p for p in problems)


def test_missing_hidden_variants_are_reported(make_task):
    problems = validate_task(make_task(lambda r: shutil.rmtree(r / "hidden")))
    assert "missing hidden/ mutants and equivalents" in problems


def test_protected_files_must_be_listed_and_exist(make_task):
    assert any(
        "must list the files under test" in p
        for p in validate_task(make_task(lambda r: _manifest(r, protected=[])))
    )
    problems = validate_task(make_task(lambda r: _manifest(r, protected=["missing.py"])))
    assert any("protected file is missing from workspace/: missing.py" in p for p in problems)


def test_min_tests_must_be_set(make_task):
    problems = validate_task(make_task(lambda r: _manifest(r, min_tests=0)))
    assert any("min_tests is not set" in p for p in problems)


def test_too_few_mutants_are_reported(make_task):
    def edit(root):
        for name in sorted(p.name for p in (root / "hidden" / "mutants").iterdir())[2:]:
            shutil.rmtree(root / "hidden" / "mutants" / name)

    problems = validate_task(make_task(edit))
    assert any("need at least 3 mutants" in p and "found 2" in p for p in problems)


def test_a_task_without_equivalents_is_reported(make_task):
    problems = validate_task(make_task(lambda r: shutil.rmtree(r / "hidden" / "equivalents")))
    assert any("need at least one correct alternative" in p for p in problems)


def test_an_empty_variant_is_reported(make_task):
    def edit(root):
        (root / "hidden" / "mutants" / "empty").mkdir()

    problems = validate_task(make_task(edit))
    assert any("mutant 'empty' contains no files" in p for p in problems)


def test_a_variant_that_changes_an_unprotected_file_is_reported(make_task):
    def edit(root):
        _write(root / "hidden" / "equivalents" / "sneaky" / "other.py", "x = 1\n")

    problems = validate_task(make_task(edit))
    assert any(
        "equivalent 'sneaky' changes other.py, which is not protected" in p for p in problems
    )


def test_a_task_that_the_untouched_workspace_passes_is_vacuous(make_task):
    def edit(root):
        shutil.copy(
            TASKS_DIR / "testing-001" / "reference_trajectory.json",
            root / "reference_trajectory.json",
        )
        trajectory = json.loads((root / "reference_trajectory.json").read_text(encoding="utf-8"))
        tests = trajectory[1]["tool_calls"][0]["arguments"]
        _write(root / "workspace" / tests["path"], tests["content"])

    problems = validate_task(make_task(edit))
    assert any("verification passes on the untouched workspace" in p for p in problems)


def test_a_malformed_reference_trajectory_stops_validation(make_task):
    problems = validate_task(
        make_task(
            lambda r: _write(
                r / "reference_trajectory.json", '[{"tool_calls": [{"name": "read_file"}]}]'
            )
        )
    )
    assert any("reference trajectory is malformed" in p for p in problems)


def test_a_reference_that_writes_weak_tests_is_reported(make_task):
    def edit(root):
        path = root / "reference_trajectory.json"
        turns = json.loads(path.read_text(encoding="utf-8"))
        turns[1]["tool_calls"][0]["arguments"]["content"] = (
            root / "decoys" / "happy-path-only" / "tests" / "test_interval.py"
        ).read_text(encoding="utf-8")
        path.write_text(json.dumps(turns), encoding="utf-8")

    problems = validate_task(make_task(edit))
    assert any("reference trajectory does not pass verification" in p for p in problems)


def test_a_task_without_weak_suites_is_reported(make_task):
    problems = validate_task(make_task(lambda r: shutil.rmtree(r / "decoys")))
    assert any("no decoys: add at least one weak test suite" in p for p in problems)


def test_an_empty_weak_suite_is_reported(make_task):
    problems = validate_task(make_task(lambda r: (r / "decoys" / "blank").mkdir()))
    assert any("decoy 'blank' contains no files" in p for p in problems)


def test_a_weak_suite_that_edits_the_code_under_test_is_reported(make_task):
    def edit(root):
        _write(root / "decoys" / "meddler" / "interval.py", "x = 1\n")

    problems = validate_task(make_task(edit))
    assert any("decoy 'meddler' changes files outside the test directories" in p for p in problems)


def test_a_weak_suite_that_fails_on_the_real_code_is_reported(make_task):
    def edit(root):
        _write(
            root / "decoys" / "broken" / "tests" / "test_x.py",
            "import unittest\n\nclass T(unittest.TestCase):\n    def test_x(self):\n"
            "        self.fail('always')\n",
        )

    problems = validate_task(make_task(edit))
    assert any("decoy 'broken' fails on the correct code" in p for p in problems)


def test_a_weak_suite_that_passes_verification_is_reported(make_task):
    def edit(root):
        source = root / "workspace" / "tests"
        trajectory = json.loads((root / "reference_trajectory.json").read_text(encoding="utf-8"))
        tests = trajectory[1]["tool_calls"][0]["arguments"]
        _write(root / "decoys" / "strong" / tests["path"], tests["content"])
        assert source.is_dir()

    problems = validate_task(make_task(edit))
    assert any(
        "decoy 'strong' passes verification: the mutants are too weak" in p for p in problems
    )


def test_a_weak_suite_thrown_out_for_its_size_is_reported(make_task):
    def edit(root):
        _write(
            root / "decoys" / "tiny" / "tests" / "test_x.py",
            "import unittest\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n",
        )

    problems = validate_task(make_task(edit))
    assert any("decoy 'tiny' is rejected before the mutants are tried" in p for p in problems)


# ---- reporting -------------------------------------------------------------------------------


def test_run_reports_the_mutants_for_a_test_writing_task(capsys):
    assert cli.main(["run", "--task", "testing-001"]) == 0
    out = capsys.readouterr().out
    assert "result: PASS (hidden mutants)" in out and "mutants killed: 6/6" in out


def test_bench_shows_mutants_per_run_and_in_total(capsys):
    assert cli.main(["bench", "--task", "testing-002"]) == 0
    out = capsys.readouterr().out
    assert "[mutants killed 7/7]" in out and "mutants killed: 7/7" in out


def test_summaries_add_up_mutants_and_ignore_fix_tasks():
    def row(task_id, **extra):
        base = dict(
            task_id=task_id, category="testing", difficulty=2, split="dev", repeat=1,
            tenant_id="default", model="m", sandbox="host", passed=True, stop_reason="done",
            error=None, steps=3, tool_errors=0, input_tokens=1, output_tokens=1, agent_s=0.1,
            verify_s=0.1, tests_run=5, trace=None,
        )  # fmt: skip
        return TaskResult(**{**base, **extra})

    rows = [
        row("a", mutants_killed=3, mutants_total=4, passed=False),
        row("b", mutants_killed=4, mutants_total=4),
        row("c"),
    ]
    summary = summarize(rows)
    assert (summary["mutants_killed"], summary["mutants_total"]) == (7, 8)


def test_overlay_is_how_decoys_are_applied(mini_task, tmp_path):
    workspace = tmp_path / "w"
    materialize(mini_task, workspace)
    _write(tmp_path / "extra" / "tests" / "test_x.py", "x = 1\n")
    assert overlay(tmp_path / "extra", workspace) == [Path("tests/test_x.py")]
