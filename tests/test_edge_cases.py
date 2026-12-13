"""Edge cases and failure paths that the main test files do not reach."""

from __future__ import annotations

import os
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from harnesslab import cli, hardware
from harnesslab.bench import task as task_module
from harnesslab.bench.task import list_task_ids
from harnesslab.core.models import ModelError
from harnesslab.core.openai_compat import OpenAICompatModel, _opener
from harnesslab.core.tenancy import tenant_dir
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import Message, RunResult, ToolCall
from harnesslab.sandbox import docker as docker_module
from harnesslab.sandbox import process as process_module
from harnesslab.sandbox.base import SandboxError
from harnesslab.sandbox.docker import DockerSandbox, docker_daemon_available
from harnesslab.sandbox.process import _kill, run_capped

POSIX = os.name == "posix"


# --- bench/task.py -----------------------------------------------------------------------------


def test_listing_tasks_in_a_missing_directory_gives_nothing(tmp_path):
    assert list_task_ids(tmp_path / "nope") == []


@pytest.mark.skipif(not POSIX, reason="symlinks need privileges on Windows")
def test_a_directory_symlink_that_cannot_be_unlinked_is_removed_with_rmdir(tmp_path, monkeypatch):
    """The Windows route: unlink refuses a directory link, so rmdir is used instead.

    This simulates that platform behaviour; it has not been run on Windows.
    """
    target = tmp_path / "target"
    target.mkdir()
    root = tmp_path / "ws"
    root.mkdir()
    (root / "link").symlink_to(target, target_is_directory=True)

    removed_with = []
    real_unlink = Path.unlink

    def refuse(self, *args, **kwargs):
        if self.is_symlink():
            raise IsADirectoryError("is a directory")
        return real_unlink(self, *args, **kwargs)

    def fake_rmdir(path):
        removed_with.append(Path(path))
        real_unlink(Path(path))  # emulate rmdir removing the link

    monkeypatch.setattr(Path, "unlink", refuse)
    monkeypatch.setattr(task_module.os, "rmdir", fake_rmdir)
    assert task_module._strip_symlinks(root) == ["link"]
    assert removed_with == [root / "link"] and not (root / "link").exists()


def test_a_visible_test_dir_missing_from_the_original_is_simply_removed(tmp_path):
    """verify() restores visible test dirs; one that no longer exists in the task is dropped."""
    from harnesslab.bench.task import load_task, materialize, verify

    task = load_task("bugfix-001")
    workspace = tmp_path / "w"
    materialize(task, workspace)
    (workspace / "extra_tests").mkdir()
    extra = task_module.Task(**{**task.__dict__, "test_dirs": ("tests", "extra_tests")})
    result = verify(extra, workspace)
    assert not result.passed  # the unsolved workspace still fails, and nothing crashed


# --- cli.py ------------------------------------------------------------------------------------


def test_doctor_reports_a_missing_docker_without_checking_its_daemon(monkeypatch):
    real_which = shutil.which
    monkeypatch.setattr(
        cli.shutil, "which", lambda name: None if name == "docker" else real_which(name)
    )
    names = [name for name, _, _ in cli.run_doctor()]
    assert "docker" in names and "docker-daemon" not in names


def test_doctor_notes_a_gpu_tool_that_finds_no_gpu(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(cli, "docker_daemon_available", lambda: True)
    monkeypatch.setattr(cli, "query_gpus", lambda: [])
    checks = {name: (ok, detail) for name, ok, detail in cli.run_doctor()}
    assert checks["gpu"] == (False, "nvidia-smi found but no GPU could be queried")


def test_doctor_fails_when_a_required_check_fails(monkeypatch, capsys):
    monkeypatch.setattr(cli, "MIN_PYTHON", (99, 0))
    assert cli.main(["doctor"]) == 1
    assert "[FAIL] python" in capsys.readouterr().out


def test_run_requires_a_model_name_for_a_real_model(capsys):
    assert cli.main(["run", "--task", "bugfix-001", "--model", "openai"]) == 2
    assert "--model-name is required" in capsys.readouterr().err


def test_run_reports_a_sandbox_failure_with_exit_code_3(monkeypatch, capsys):
    def factory(args):
        def make(root):
            raise SandboxError("daemon went away")

        return make

    monkeypatch.setattr(cli, "_sandbox_factory", factory)
    assert cli.main(["run", "--task", "bugfix-001"]) == 3
    assert "sandbox failed: daemon went away" in capsys.readouterr().err


def test_a_failed_run_prints_the_verifier_output_and_the_trace_path(tmp_path, capsys):
    trace = tmp_path / "t.jsonl"
    code = cli.main(
        ["run", "--task", "bugfix-001", "--model", "openai", "--model-name", "x",
         "--base-url", "http://127.0.0.1:9/v1", "--unsafe-host", "--trace", str(trace)]
    )  # fmt: skip
    out = capsys.readouterr().out
    assert code == 1 and "result: FAIL" in out and "stop:   error" in out
    assert f"trace:  {trace}" in out
    assert "FAILED" in out  # the hidden-test output for the untouched workspace


@pytest.mark.filterwarnings("ignore:'harnesslab.cli' found in sys.modules")
def test_the_module_can_be_run_as_a_script(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["harnesslab"])  # no command: prints help and exits 0
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("harnesslab.cli", run_name="__main__")
    assert exit_info.value.code == 0
    assert "usage: harnesslab" in capsys.readouterr().out


# --- core/openai_compat.py ---------------------------------------------------------------------


def test_remote_hosts_use_the_environment_proxy_and_loopback_does_not(monkeypatch):
    monkeypatch.setenv("http_proxy", "http://proxy.invalid:3128")
    monkeypatch.setenv("https_proxy", "http://proxy.invalid:3128")

    def proxies_used(url):
        return [
            h
            for h in _opener(url).handlers
            if type(h).__name__ == "ProxyHandler" and hasattr(h, "https_open")
        ]

    assert proxies_used("https://api.example.com/v1")
    assert not proxies_used("http://localhost:8000/v1")
    assert not proxies_used("http://127.0.0.1:8000/v1")


def test_max_tokens_is_sent_when_configured(monkeypatch):
    import json

    import harnesslab.core.openai_compat as compat

    seen = {}

    class Recorder:
        def open(self, request, timeout=None):
            seen.update(json.loads(request.data))
            raise OSError("stop here")  # the adapter turns this into a ModelError

    monkeypatch.setattr(compat, "_opener", lambda url: Recorder())
    model = OpenAICompatModel("https://api.example.com/v1", "m", max_tokens=77)
    with pytest.raises(ModelError):
        model.complete([Message("user", "hi")], [])
    assert seen["max_tokens"] == 77


# --- core/tenancy.py ---------------------------------------------------------------------------


@pytest.mark.skipif(not POSIX, reason="symlinks need privileges on Windows")
def test_a_tenants_directory_that_is_a_symlink_out_of_the_base_is_refused(tmp_path):
    base = tmp_path / "base"
    base.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (base / "tenants").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="escapes"):
        tenant_dir(base, "acme")


# --- core/tools.py -----------------------------------------------------------------------------


def _read(tools, name):
    return tools.execute(ToolCall("1", "read_file", {"path": name}))


def _open_fds() -> int:
    return len(os.listdir("/proc/self/fd")) if os.path.isdir("/proc/self/fd") else -1


@pytest.mark.skipif(_open_fds() < 0, reason="needs /proc to count file descriptors")
def test_a_failing_fstat_is_a_tool_error_and_closes_the_descriptor(tmp_path, monkeypatch):
    (tmp_path / "f.txt").write_text("hi", encoding="utf-8")
    tools = default_tools(Workspace(tmp_path))
    before = _open_fds()

    def broken(fd):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fstat", broken)
    result = _read(tools, "f.txt")
    monkeypatch.undo()
    assert result.is_error and "cannot read" in result.output
    assert _open_fds() == before


def test_a_read_that_fails_midway_is_a_tool_error(tmp_path, monkeypatch):
    (tmp_path / "f.txt").write_text("hi", encoding="utf-8")
    tools = default_tools(Workspace(tmp_path))
    real_fdopen = os.fdopen

    class Failing:
        def __init__(self, handle):
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._handle.close()

        def read(self, size):
            raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "fdopen", lambda fd, mode: Failing(real_fdopen(fd, mode)))
    result = _read(tools, "f.txt")
    assert result.is_error and "Input/output error" in result.output


# --- core/types.py -----------------------------------------------------------------------------


def test_final_message_is_the_last_assistant_message():
    messages = [
        Message("user", "go"),
        Message("assistant", "first"),
        Message("tool", "x"),
        Message("assistant", "last"),
        Message("tool", "y"),
    ]
    assert RunResult("done", [], messages).final_message == "last"


def test_final_message_is_empty_when_the_model_never_answered():
    assert RunResult("error", [], [Message("user", "go")]).final_message == ""


# --- hardware.py -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "outcome",
    [OSError("no such file"), subprocess.TimeoutExpired("nvidia-smi", 15)],
    ids=["missing-binary", "timeout"],
)
def test_a_tool_that_cannot_run_yields_no_gpu_info(monkeypatch, outcome):
    def fake(*args, **kwargs):
        raise outcome

    monkeypatch.setattr(hardware.subprocess, "run", fake)
    assert hardware._run(["nvidia-smi"]) is None


def test_a_tool_that_exits_with_an_error_yields_no_gpu_info(monkeypatch):
    monkeypatch.setattr(
        hardware.subprocess,
        "run",
        lambda *a, **k: subprocess.CompletedProcess(a, 1, stdout="partial", stderr=""),
    )
    assert hardware._run(["nvidia-smi"]) is None


# --- sandbox/docker.py -------------------------------------------------------------------------


def test_no_docker_cli_means_no_daemon(monkeypatch):
    monkeypatch.setattr(docker_module.shutil, "which", lambda name: None)
    assert docker_daemon_available() is False


@pytest.mark.parametrize(
    "outcome",
    [OSError("boom"), subprocess.TimeoutExpired("docker", 10)],
    ids=["oserror", "timeout"],
)
def test_a_docker_cli_that_fails_to_run_means_no_daemon(monkeypatch, outcome):
    monkeypatch.setattr(docker_module.shutil, "which", lambda name: "/usr/bin/docker")

    def fake(*args, **kwargs):
        raise outcome

    monkeypatch.setattr(docker_module.subprocess, "run", fake)
    assert docker_daemon_available() is False


def test_without_user_ids_docker_is_run_with_its_own_ownership_mapping(tmp_path, monkeypatch):
    """Windows has no os.getuid; Docker Desktop maps file ownership itself."""
    monkeypatch.delattr(docker_module.os, "getuid", raising=False)
    assert DockerSandbox(tmp_path, check_daemon=False)._user() is None


def test_a_daemon_check_that_fails_is_a_sandbox_error(tmp_path, monkeypatch):
    monkeypatch.setattr(docker_module, "docker_daemon_available", lambda: False)
    with pytest.raises(SandboxError, match="not reachable"):
        DockerSandbox(tmp_path).exec("true", 5)


# --- sandbox/process.py ------------------------------------------------------------------------


class _FakeProc:
    pid = 2**22 + 12345  # not a real process group

    def __init__(self):
        self.killed = False

    def kill(self):
        self.killed = True


def test_killing_a_process_that_is_already_gone_is_fine():
    _kill(_FakeProc())  # killpg on a missing group raises OSError internally; must not escape


def test_on_platforms_without_process_groups_the_process_itself_is_killed(monkeypatch):
    proc = _FakeProc()
    monkeypatch.setattr(process_module.os, "name", "nt")
    _kill(proc)
    monkeypatch.undo()
    assert proc.killed


def test_output_that_arrives_after_the_cap_is_full_is_dropped_and_flagged(tmp_path):
    code = (
        "import sys, time\n"
        "sys.stdout.write('x' * 10); sys.stdout.flush()\n"
        "time.sleep(0.3)\n"
        "sys.stdout.write('y' * 5); sys.stdout.flush()\n"
        "time.sleep(5)\n"
    )
    result = run_capped([sys.executable, "-c", code], timeout_s=20, max_bytes=10)
    assert result.output_truncated and result.output.startswith("x" * 10)
    assert "y" not in result.output.split("\n[output capped")[0]


@pytest.mark.skipif(not (POSIX and shutil.which("setsid")), reason="needs setsid")
def test_a_background_process_holding_the_pipe_cannot_hang_the_runner(monkeypatch):
    """A detached grandchild keeps stdout open after the group is killed; we must still return."""
    monkeypatch.setattr(process_module, "_JOIN_GRACE_S", 0.3)
    started = time.monotonic()
    result = run_capped("setsid sleep 4 & sleep 30", shell=True, timeout_s=0.5)
    assert result.timed_out
    assert time.monotonic() - started < 3


def test_a_command_that_closes_its_output_but_keeps_running_still_times_out():
    code = "import os, time\nos.close(1); os.close(2)\ntime.sleep(30)"
    started = time.monotonic()
    result = run_capped([sys.executable, "-c", code], timeout_s=0.5)
    assert result.timed_out and time.monotonic() - started < 10


def test_a_passing_run_without_a_trace_prints_no_trace_line(capsys):
    assert cli.main(["run", "--task", "bugfix-001"]) == 0
    out = capsys.readouterr().out
    assert "result: PASS" in out and "trace:" not in out
