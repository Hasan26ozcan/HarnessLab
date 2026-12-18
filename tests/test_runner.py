"""Tests for the benchmark runner and the `bench` command."""

from __future__ import annotations

import json

import pytest

from harnesslab import cli
from harnesslab.bench.runner import TaskResult, run_task, summarize
from harnesslab.bench.task import load_task
from harnesslab.core.models import ScriptedModel
from harnesslab.sandbox.base import SandboxError
from harnesslab.sandbox.local import LocalSandbox


def _result(**overrides) -> TaskResult:
    base = dict(
        task_id="t", category="bugfix", difficulty=1, split="dev", repeat=1,
        tenant_id="default", model="m", sandbox="host", passed=True,
        stop_reason="done", error=None, steps=3, tool_errors=0, input_tokens=10,
        output_tokens=5, agent_s=1.0, verify_s=0.1, tests_run=6, trace=None,
    )  # fmt: skip
    base.update(overrides)
    return TaskResult(**base)


def test_run_task_records_a_passing_reference_run(tmp_path):
    task = load_task("bugfix-001")
    trace = tmp_path / "t.jsonl"
    outcome = run_task(
        task,
        lambda t: ScriptedModel.from_file(t.reference_trajectory),
        model_label="scripted",
        trace_path=trace,
        repeat=2,
    )
    result = outcome.result
    assert result.passed and result.task_id == "bugfix-001" and result.repeat == 2
    assert result.stop_reason == "done" and result.steps == len(outcome.run.steps) > 0
    assert result.tests_run == task.min_tests
    assert result.trace == str(trace) and trace.exists()


def test_run_task_replaces_an_old_trace_file(tmp_path):
    trace = tmp_path / "t.jsonl"
    trace.write_text("stale\n", encoding="utf-8")
    task = load_task("bugfix-001")
    run_task(
        task,
        lambda t: ScriptedModel.from_file(t.reference_trajectory),
        model_label="scripted",
        trace_path=trace,
    )
    assert "stale" not in trace.read_text(encoding="utf-8")


def test_run_task_rejects_a_bad_tenant():
    with pytest.raises(ValueError):
        run_task(load_task("bugfix-001"), lambda t: None, model_label="m", tenant_id="../x")


def test_summary_separates_model_errors_from_failures():
    rows = [
        _result(task_id="a", passed=True),
        _result(task_id="a", passed=False, stop_reason="max_steps"),
        _result(task_id="b", passed=False, stop_reason="error", error="server down", steps=0),
    ]
    summary = summarize(rows)
    assert summary["runs"] == 3 and summary["passed"] == 1
    assert summary["model_error_runs"] == 1
    assert summary["stop_reasons"] == {"done": 1, "error": 1, "max_steps": 1}
    assert summary["per_task"] == {"a": "1/2", "b": "0/1"}
    assert summary["per_category"] == {"bugfix": "1/3"}
    assert summary["per_split"] == {"dev": "1/3"}
    assert summary["input_tokens"] == 30 and summary["mean_steps"] == pytest.approx(2.0)


def test_summary_groups_results_by_category_difficulty_and_split():
    rows = [
        _result(category="bugfix", difficulty=1, split="dev", passed=True),
        _result(category="feature", difficulty=3, split="heldout", passed=False),
        _result(category="feature", difficulty=3, split="heldout", passed=True),
    ]
    summary = summarize(rows)
    assert summary["per_category"] == {"bugfix": "1/1", "feature": "1/2"}
    assert summary["per_difficulty"] == {"1": "1/1", "3": "1/2"}
    assert summary["per_split"] == {"dev": "1/1", "heldout": "1/2"}


def test_summary_of_nothing_is_zeroes_not_an_error():
    summary = summarize([])
    assert summary["runs"] == 0 and summary["pass_rate"] == 0.0


def test_bench_writes_one_row_per_run(tmp_path, capsys):
    out = tmp_path / "results.jsonl"
    code = cli.main(
        ["bench", "--task", "bugfix-001", "--task", "bugfix-002", "--repeats", "2",
         "--out", str(out), "--trace-dir", str(tmp_path / "traces")]
    )  # fmt: skip
    assert code == 0
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [(r["task_id"], r["repeat"]) for r in rows] == [
        ("bugfix-001", 1), ("bugfix-001", 2), ("bugfix-002", 1), ("bugfix-002", 2),
    ]  # fmt: skip
    assert all(r["passed"] for r in rows)
    assert len(list((tmp_path / "traces").glob("*.jsonl"))) == 4
    assert "passed: 4/4" in capsys.readouterr().out


def test_bench_truncates_an_existing_results_file(tmp_path):
    out = tmp_path / "results.jsonl"
    out.write_text('{"old": true}\n', encoding="utf-8")
    cli.main(["bench", "--task", "bugfix-001", "--out", str(out)])
    assert "old" not in out.read_text(encoding="utf-8")


def test_bench_refuses_a_real_model_on_the_host(capsys):
    assert cli.main(["bench", "--model", "openai", "--model-name", "x"]) == 2
    assert "refusing" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--repeats", "0"], ["--task", "nope-999"], ["--tenant", "A b"]])
def test_bench_rejects_bad_arguments(argv, capsys):
    assert cli.main(["bench", *argv]) == 2
    assert "error:" in capsys.readouterr().err


def test_bench_flags_a_dead_model_server_instead_of_hiding_it(capsys):
    code = cli.main(
        ["bench", "--task", "bugfix-001", "--model", "openai", "--model-name", "x",
         "--base-url", "http://127.0.0.1:9/v1", "--unsafe-host"]
    )  # fmt: skip
    assert code == 1
    assert "stopped with a model error" in capsys.readouterr().out


def test_a_sandbox_failure_keeps_earlier_rows_and_exits_3(tmp_path, monkeypatch, capsys):
    calls = {"n": 0}

    def factory(args):
        def make(root):
            calls["n"] += 1
            if calls["n"] > 2:  # run 1 builds two sandboxes (agent, verifier); run 2 fails
                raise SandboxError("daemon went away")
            return LocalSandbox(root)

        return make

    monkeypatch.setattr(cli, "_sandbox_factory", factory)
    out = tmp_path / "results.jsonl"
    code = cli.main(["bench", "--task", "bugfix-001", "--task", "bugfix-002", "--out", str(out)])
    assert code == 3
    rows = out.read_text(encoding="utf-8").splitlines()
    assert len(rows) == 1 and json.loads(rows[0])["task_id"] == "bugfix-001"
    assert "sandbox failed after 1 finished run" in capsys.readouterr().err
