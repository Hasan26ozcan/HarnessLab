import os
import subprocess
import sys

import pytest

from harnesslab.sandbox import docker as docker_module
from harnesslab.sandbox.base import SandboxError, SandboxLimits
from harnesslab.sandbox.docker import (
    DockerSandbox,
    build_run_args,
    docker_daemon_available,
)
from harnesslab.sandbox.local import LocalSandbox


def _args(tmp_path, **overrides):
    params = {
        "workspace": tmp_path,
        "command": "echo hi",
        "image": "python:3.12-slim",
        "limits": SandboxLimits(),
        "tenant_id": "acme",
        "name": "harnesslab-acme-abc",
        "user": "1000:1000",
    }
    params.update(overrides)
    return build_run_args(**params)


def _value_after(args, flag):
    return args[args.index(flag) + 1]


# --- docker argument construction (no Docker needed) -------------------------------------------


def test_docker_args_apply_isolation_flags(tmp_path):
    args = _args(tmp_path)
    assert _value_after(args, "--network") == "none"
    assert _value_after(args, "--cap-drop") == "ALL"
    assert _value_after(args, "--security-opt") == "no-new-privileges"
    assert "--read-only" in args
    assert _value_after(args, "--memory") == "512m"
    assert _value_after(args, "--memory-swap") == "512m"  # no swap escape hatch
    assert _value_after(args, "--pids-limit") == "256"
    assert _value_after(args, "--cpus") == "1.0"
    assert "--rm" in args


def test_docker_args_mount_only_the_workspace(tmp_path):
    args = _args(tmp_path)
    mounts = [args[i + 1] for i, a in enumerate(args) if a == "-v"]
    assert mounts == [f"{tmp_path.resolve()}:/workspace:rw"]
    assert "--privileged" not in args and "--network=host" not in args


def test_docker_args_end_with_image_and_command(tmp_path):
    args = _args(tmp_path, command="python -m unittest")
    assert args[-4:] == ["python:3.12-slim", "sh", "-c", "python -m unittest"]


def test_docker_args_label_the_tenant(tmp_path):
    args = _args(tmp_path)
    assert "harnesslab.tenant=acme" in args
    assert _value_after(args, "--name") == "harnesslab-acme-abc"


def test_network_is_only_enabled_when_requested(tmp_path):
    args = _args(tmp_path, limits=SandboxLimits(network=True))
    assert "--network" not in args


def test_user_flag_is_optional(tmp_path):
    assert "--user" not in _args(tmp_path, user=None)
    assert _value_after(_args(tmp_path), "--user") == "1000:1000"


def test_the_command_is_passed_as_one_argument_not_interpolated(tmp_path):
    nasty = "echo hi; rm -rf / && $(whoami) `id`"
    assert _args(tmp_path, command=nasty)[-1] == nasty


def test_docker_sandbox_rejects_bad_tenant_ids(tmp_path):
    for bad in ["../x", "A", "a b", ""]:
        with pytest.raises(ValueError):
            DockerSandbox(tmp_path, tenant_id=bad)


def test_docker_sandbox_is_marked_isolated(tmp_path):
    assert DockerSandbox(tmp_path).isolated is True
    assert LocalSandbox(tmp_path).isolated is False


# --- docker execution paths, with subprocess faked ---------------------------------------------


class _Recorder:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, args, **kwargs):
        self.calls.append(args)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_unreachable_daemon_is_a_sandbox_error_before_any_command_runs(tmp_path, monkeypatch):
    fake = _Recorder()  # any subprocess call would raise IndexError
    monkeypatch.setattr(docker_module.subprocess, "run", fake)
    monkeypatch.setattr(docker_module, "docker_daemon_available", lambda: False)
    with pytest.raises(SandboxError, match="daemon is not reachable"):
        DockerSandbox(tmp_path).exec("echo hi", 5)
    assert fake.calls == []


def test_daemon_is_checked_once_per_sandbox(tmp_path, monkeypatch):
    checks = []
    monkeypatch.setattr(
        docker_module, "docker_daemon_available", lambda: checks.append(1) or True
    )
    monkeypatch.setattr(
        docker_module.subprocess, "run", _Recorder(_completed(), _completed())
    )
    sandbox = DockerSandbox(tmp_path)
    sandbox.exec("a", 5)
    sandbox.exec("b", 5)
    assert len(checks) == 1


def test_exec_returns_output_and_exit_code(tmp_path, monkeypatch):
    fake = _Recorder(_completed(3, "out\n", "err\n"))
    monkeypatch.setattr(docker_module.subprocess, "run", fake)
    result = DockerSandbox(tmp_path, tenant_id="acme", check_daemon=False).exec("false", 5)
    assert (result.returncode, result.output, result.timed_out) == (3, "out\nerr\n", False)
    assert fake.calls[0][:2] == ["docker", "run"]


def test_exec_timeout_kills_the_container(tmp_path, monkeypatch):
    fake = _Recorder(subprocess.TimeoutExpired("docker", 1), _completed())
    monkeypatch.setattr(docker_module.subprocess, "run", fake)
    result = DockerSandbox(tmp_path, tenant_id="acme", check_daemon=False).exec("sleep 99", 1)
    assert result.timed_out
    kill = fake.calls[1]
    assert kill[:2] == ["docker", "kill"] and kill[2].startswith("harnesslab-acme-")


def test_docker_failure_is_a_sandbox_error_not_a_command_failure(tmp_path, monkeypatch):
    fake = _Recorder(_completed(125, "", "Unable to find image"))
    monkeypatch.setattr(docker_module.subprocess, "run", fake)
    with pytest.raises(SandboxError, match="Unable to find image"):
        DockerSandbox(tmp_path, check_daemon=False).exec("echo hi", 5)


def test_missing_docker_cli_is_a_sandbox_error(tmp_path, monkeypatch):
    monkeypatch.setattr(docker_module.subprocess, "run", _Recorder(FileNotFoundError()))
    with pytest.raises(SandboxError, match="not found"):
        DockerSandbox(tmp_path, check_daemon=False).exec("echo hi", 5)


# --- local sandbox -----------------------------------------------------------------------------


def test_local_sandbox_runs_and_times_out(tmp_path):
    sandbox = LocalSandbox(tmp_path)
    ok = sandbox.exec(f'"{sys.executable}" -c "print(7)"', 10)
    assert ok.returncode == 0 and "7" in ok.output
    slow = sandbox.exec(f'"{sys.executable}" -c "import time; time.sleep(5)"', 1)
    assert slow.timed_out


# --- real Docker (opt-in) ----------------------------------------------------------------------

REAL_DOCKER = os.environ.get("HARNESSLAB_DOCKER_TESTS") == "1" and docker_daemon_available()


@pytest.mark.skipif(not REAL_DOCKER, reason="set HARNESSLAB_DOCKER_TESTS=1 with a running daemon")
class TestRealDocker:
    def _sandbox(self, tmp_path):
        return DockerSandbox(tmp_path, tenant_id="itest")

    def test_runs_a_command_in_the_workspace(self, tmp_path):
        (tmp_path / "hello.txt").write_text("hi", encoding="utf-8")
        result = self._sandbox(tmp_path).exec("cat hello.txt", 60)
        assert result.returncode == 0 and "hi" in result.output

    def test_workspace_is_writable(self, tmp_path):
        result = self._sandbox(tmp_path).exec("echo data > out.txt", 60)
        assert result.returncode == 0
        assert (tmp_path / "out.txt").read_text().strip() == "data"

    def test_root_filesystem_is_read_only(self, tmp_path):
        assert self._sandbox(tmp_path).exec("touch /etc/pwned", 60).returncode != 0

    def test_network_is_disabled(self, tmp_path):
        code = "import socket; socket.create_connection(('1.1.1.1', 53), timeout=3)"
        assert self._sandbox(tmp_path).exec(f'python -c "{code}"', 60).returncode != 0

    def test_cannot_see_other_directories(self, tmp_path):
        other = tmp_path.parent / (tmp_path.name + "-other")
        other.mkdir()
        (other / "secret.txt").write_text("secret", encoding="utf-8")
        result = self._sandbox(tmp_path).exec(f"cat {other}/secret.txt", 60)
        assert result.returncode != 0 and "secret" not in result.output

    def test_timeout_stops_the_command(self, tmp_path):
        assert self._sandbox(tmp_path).exec("sleep 30", 3).timed_out
