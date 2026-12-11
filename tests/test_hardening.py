"""Regression tests for ways a sandboxed command or a model could hurt the harness.

Each of these was demonstrated against the previous code before being fixed.
"""

import os
import threading

import pytest

from harnesslab.bench.task import load_task, materialize, verify
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import ModelResponse, ToolCall
from harnesslab.sandbox.local import LocalSandbox

posix_only = pytest.mark.skipif(os.name != "posix", reason="needs POSIX symlinks and FIFOs")


def _call(name, **arguments):
    return ToolCall("c", name, arguments)


def _solved(tmp_path):
    """A workspace where the reference trajectory has already fixed bugfix-001."""
    task = load_task("bugfix-001")
    workspace = Workspace(tmp_path / "ws")
    materialize(task, workspace.root)
    model = ScriptedModel.from_file(task.reference_trajectory)
    run_agent(model, default_tools(workspace), task.prompt, max_steps=task.max_steps)
    return task, workspace.root


# --- symlinks ----------------------------------------------------------------------------------


@posix_only
def test_a_symlink_to_a_host_file_does_not_leak_into_verification(tmp_path):
    task, ws = _solved(tmp_path)
    secret = tmp_path / "host-secret.txt"
    secret.write_text("HOST SECRET", encoding="utf-8")
    (ws / "leak.txt").symlink_to(secret)

    seen = {}

    class Spy(LocalSandbox):
        def exec(self, command, timeout_s):
            seen["leak_present"] = (self.root / "leak.txt").exists()
            seen["leak_is_link"] = (self.root / "leak.txt").is_symlink()
            return super().exec(command, timeout_s)

    result = verify(task, ws, sandbox_factory=Spy)
    assert seen == {"leak_present": False, "leak_is_link": False}
    assert result.passed
    assert result.symlinks_removed == ("leak.txt",)
    assert "removed 1 symlink" in result.output
    assert secret.read_text(encoding="utf-8") == "HOST SECRET"  # the target is untouched


@posix_only
def test_a_symlinked_directory_is_neither_followed_nor_copied(tmp_path):
    task, ws = _solved(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.txt").write_text("private", encoding="utf-8")
    (ws / "linked_dir").symlink_to(outside, target_is_directory=True)

    seen = {}

    class Spy(LocalSandbox):
        def exec(self, command, timeout_s):
            seen["entries"] = sorted(p.name for p in self.root.iterdir())
            return super().exec(command, timeout_s)

    result = verify(task, ws, sandbox_factory=Spy)
    assert "linked_dir" not in seen["entries"]
    assert result.symlinks_removed == ("linked_dir",)
    assert (outside / "private.txt").exists()  # nothing was deleted through the link


@posix_only
def test_a_symlink_replacing_the_tests_directory_cannot_hide_tests(tmp_path):
    task, ws = _solved(tmp_path)
    fake_tests = tmp_path / "fake_tests"
    fake_tests.mkdir()
    import shutil

    shutil.rmtree(ws / "tests")
    (ws / "tests").symlink_to(fake_tests, target_is_directory=True)
    result = verify(task, ws)
    assert result.passed and result.tests_run == task.min_tests


@posix_only
def test_file_tools_reject_symlinks_that_point_outside(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    root = tmp_path / "ws"
    root.mkdir()
    (root / "link").symlink_to(outside)
    (root / "dirlink").symlink_to(tmp_path, target_is_directory=True)
    tools = default_tools(Workspace(root))
    assert tools.execute(_call("read_file", path="link")).is_error
    assert tools.execute(_call("write_file", path="link", content="x")).is_error
    assert tools.execute(_call("write_file", path="dirlink/new.txt", content="x")).is_error
    assert outside.read_text(encoding="utf-8") == "outside"
    assert not (tmp_path / "new.txt").exists()


# --- FIFOs and other special files -------------------------------------------------------------


@posix_only
def test_reading_a_fifo_does_not_hang(tmp_path):
    os.mkfifo(tmp_path / "pipe")
    tools = default_tools(Workspace(tmp_path))
    outcome = {}

    def attempt():
        outcome["result"] = tools.execute(_call("read_file", path="pipe"))

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(5)
    assert not thread.is_alive(), "read_file blocked on a FIFO"
    assert outcome["result"].is_error and "not a regular file" in outcome["result"].output


@posix_only
def test_writing_to_a_fifo_is_refused_instead_of_blocking(tmp_path):
    os.mkfifo(tmp_path / "pipe")
    tools = default_tools(Workspace(tmp_path))
    outcome = {}

    def attempt():
        outcome["result"] = tools.execute(_call("write_file", path="pipe", content="x"))

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(5)
    assert not thread.is_alive(), "write_file blocked on a FIFO"
    assert outcome["result"].is_error


@posix_only
def test_a_fifo_in_the_workspace_does_not_break_verification(tmp_path):
    task, ws = _solved(tmp_path)
    os.mkfifo(ws / "pipe")
    outcome = {}

    def attempt():
        outcome["result"] = verify(task, ws)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(30)
    assert not thread.is_alive(), "verify hung on a FIFO"
    assert outcome["result"].passed


# --- large and odd files -----------------------------------------------------------------------


def test_reading_a_large_file_is_bounded_and_says_so(tmp_path):
    (tmp_path / "big.txt").write_bytes(b"a" * 5_000_000)
    tools = default_tools(Workspace(tmp_path), max_output_chars=1000)
    result = tools.execute(_call("read_file", path="big.txt"))
    assert not result.is_error
    assert result.output.startswith("a" * 1000)
    assert "[truncated: file is 5000000 bytes]" in result.output
    assert len(result.output) < 1100


def test_a_large_multibyte_file_is_truncated_cleanly(tmp_path):
    (tmp_path / "wide.txt").write_text("é" * 100_000, encoding="utf-8")
    tools = default_tools(Workspace(tmp_path), max_output_chars=100)
    result = tools.execute(_call("read_file", path="wide.txt"))
    assert not result.is_error and "�" not in result.output


def test_small_files_are_returned_whole_and_unmodified(tmp_path):
    (tmp_path / "a.txt").write_text("héllo\nworld", encoding="utf-8")
    result = default_tools(Workspace(tmp_path)).execute(_call("read_file", path="a.txt"))
    assert result.output == "héllo\nworld"


def test_a_binary_file_is_reported_not_crashed_on(tmp_path):
    (tmp_path / "b.bin").write_bytes(b"\xff\xfe\x00\x01")
    result = default_tools(Workspace(tmp_path)).execute(_call("read_file", path="b.bin"))
    assert result.is_error and "not valid UTF-8" in result.output


def test_reading_a_directory_is_an_error_result(tmp_path):
    result = default_tools(Workspace(tmp_path)).execute(_call("read_file", path="."))
    assert result.is_error and "not a regular file" in result.output


# --- model mistakes must become tool errors, never crashes -------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        _call("read_file", path="a\x00b.txt"),
        _call("write_file", path="a\x00b.txt", content="x"),
        _call("write_file", path="existing.txt/child.txt", content="x"),  # parent is a file
        _call("write_file", path=".", content="x"),  # a directory
        _call("write_file", path="sub", content="x"),  # a directory
        _call("write_file", path="n" * 5000, content="x"),  # name too long
        _call("read_file", path="n" * 5000),
        _call("write_file", path="x.txt", content=123),  # wrong type
        _call("read_file", path=None),
        _call("run_command", command=["not", "a", "string"]),
    ],
)
def test_bad_tool_input_is_an_error_result(tmp_path, call):
    (tmp_path / "existing.txt").write_text("x", encoding="utf-8")
    (tmp_path / "sub").mkdir()
    result = default_tools(Workspace(tmp_path)).execute(call)
    assert result.is_error


def test_a_run_with_hostile_tool_calls_still_finishes_normally(tmp_path):
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    hostile = [
        _call("read_file", path="a\x00b"),
        _call("write_file", path="f.txt/x", content="y"),
        _call("write_file", path=".", content="y"),
        _call("read_file", path="../../etc/passwd"),
    ]
    model = ScriptedModel([ModelResponse("trying", hostile), ModelResponse("done")])
    result = run_agent(model, default_tools(Workspace(tmp_path)), "task")
    assert result.stop_reason == "done"
    assert all(r.is_error for r in result.steps[0].tool_results)
