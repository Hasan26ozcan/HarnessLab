"""Tests for the workspace disk quota: measuring, enforcing, and wiring into the sandboxes."""

from __future__ import annotations

import os
import sys

import pytest

from harnesslab import cli
from harnesslab.sandbox import docker as docker_module
from harnesslab.sandbox.base import SandboxLimits
from harnesslab.sandbox.diskusage import dir_usage_bytes
from harnesslab.sandbox.docker import DockerSandbox, build_run_args
from harnesslab.sandbox.local import LocalSandbox
from harnesslab.sandbox.process import ProcessResult, run_capped

MB = 1024 * 1024
HAS_BLOCKS = hasattr(os.stat_result, "st_blocks")
POSIX = os.name == "posix"
posix_only = pytest.mark.skipif(not POSIX, reason="uses dd and POSIX shell commands")


def _write(path, megabytes):
    path.write_bytes(os.urandom(1024) * 1024 * megabytes)  # random: never compressed or sparse


# --- measuring ----------------------------------------------------------------------------------


def test_usage_of_an_empty_directory_is_zero(tmp_path):
    assert dir_usage_bytes(tmp_path) == 0


def test_usage_counts_files_in_nested_directories(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    _write(tmp_path / "one.bin", 1)
    _write(tmp_path / "a" / "b" / "two.bin", 2)
    assert 3 * MB <= dir_usage_bytes(tmp_path) < 4 * MB


@pytest.mark.skipif(not (HAS_BLOCKS and POSIX), reason="needs st_blocks")
def test_a_sparse_file_costs_only_the_blocks_it_occupies(tmp_path):
    with open(tmp_path / "sparse", "wb") as handle:
        handle.truncate(1024 * MB)
    assert dir_usage_bytes(tmp_path) < MB


@pytest.mark.skipif(not POSIX, reason="symlinks need privileges on Windows")
def test_symlinks_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    _write(outside / "big.bin", 3)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "dirlink").symlink_to(outside, target_is_directory=True)
    (workspace / "filelink").symlink_to(outside / "big.bin")
    assert dir_usage_bytes(workspace) < MB


def test_the_walk_stops_early_when_a_limit_is_given(tmp_path):
    for i in range(50):
        (tmp_path / f"f{i}").write_bytes(b"x")
    full = dir_usage_bytes(tmp_path)
    early = dir_usage_bytes(tmp_path, stop_after=0)
    assert 0 < early < full


def test_a_missing_directory_measures_zero_instead_of_raising(tmp_path):
    assert dir_usage_bytes(tmp_path / "gone") == 0


def test_an_entry_that_cannot_be_read_is_skipped(tmp_path, monkeypatch):
    _write(tmp_path / "ok.bin", 1)
    original_scandir = os.scandir

    class _Entry:
        """Wraps a DirEntry but fails to stat, as a file removed mid-walk would."""

        def __init__(self, entry):
            self.path = entry.path

        def stat(self, **kwargs):
            raise PermissionError("denied")

    class _Scan:
        def __init__(self, path):
            self._scan = original_scandir(path)

        def __enter__(self):
            return (_Entry(e) for e in self._scan.__enter__())

        def __exit__(self, *exc):
            return self._scan.__exit__(*exc)

    monkeypatch.setattr(os, "scandir", _Scan)
    assert dir_usage_bytes(tmp_path) == 0


def test_a_directory_that_cannot_be_listed_is_skipped(tmp_path, monkeypatch):
    def refuse(path):
        raise PermissionError("denied")

    monkeypatch.setattr(os, "scandir", refuse)
    assert dir_usage_bytes(tmp_path) == 0


# --- enforcing in run_capped --------------------------------------------------------------------


def _py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


GROW = (
    "import time\n"
    "f = open('big.bin', 'wb')\n"
    "while True:\n"
    "    f.write(b'x' * 65536); f.flush(); time.sleep(0.001)"
)


def test_a_command_that_grows_the_workspace_past_the_quota_is_killed(tmp_path):
    result = run_capped(
        _py(GROW), timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB
    )
    assert result.quota_exceeded and not result.timed_out
    assert "disk quota" in result.output and "command killed" in result.output
    assert result.returncode != 0


def test_a_command_inside_the_quota_is_left_alone(tmp_path):
    result = run_capped(
        _py("open('small.txt', 'w').write('hi'); print('done')"),
        timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB,
    )  # fmt: skip
    assert not result.quota_exceeded and result.returncode == 0 and "done" in result.output


def test_no_watching_without_a_limit(tmp_path):
    result = run_capped(
        _py("open('b.bin', 'wb').write(b'x' * 3_000_000)"),
        timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=None,
    )  # fmt: skip
    assert not result.quota_exceeded and result.returncode == 0


def test_a_command_that_finishes_between_polls_is_still_reported(tmp_path):
    result = run_capped(
        _py("open('b.bin', 'wb').write(b'x' * 3_000_000)"),
        timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB,
        poll_interval_s=1000,
    )  # fmt: skip
    assert result.quota_exceeded and result.returncode == 0
    assert "disk quota" in result.output and "command killed" not in result.output


def test_cleaning_up_an_over_quota_workspace_is_allowed(tmp_path):
    _write(tmp_path / "old.bin", 3)
    result = run_capped(
        _py("import os; os.remove('old.bin'); print('cleaned')"),
        timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB,
    )  # fmt: skip
    assert not result.quota_exceeded and "cleaned" in result.output


def test_growing_an_already_over_quota_workspace_is_still_stopped(tmp_path):
    _write(tmp_path / "old.bin", 3)
    result = run_capped(
        _py(GROW), timeout_s=30, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB
    )
    assert result.quota_exceeded


def test_a_timeout_is_not_reported_as_a_quota_problem(tmp_path):
    result = run_capped(
        _py("import time; time.sleep(30)"),
        timeout_s=0.5, cwd=tmp_path, watch_dir=tmp_path, max_disk_bytes=1 * MB,
    )  # fmt: skip
    assert result.timed_out and not result.quota_exceeded


# --- the sandboxes ------------------------------------------------------------------------------


def test_local_sandbox_enforces_its_quota(tmp_path):
    result = LocalSandbox(tmp_path, workspace_mb=1).exec(f'"{sys.executable}" -c "{GROW}"', 30)
    assert result.quota_exceeded and "disk quota" in result.output


def test_local_sandbox_has_no_quota_by_default(tmp_path):
    code = "open('b.bin', 'wb').write(b'x' * 3_000_000)"
    result = LocalSandbox(tmp_path).exec(f'"{sys.executable}" -c "{code}"', 30)
    assert not result.quota_exceeded


@posix_only
def test_a_fast_writer_is_stopped_even_though_it_overshoots(tmp_path):
    """The quota is a monitor: it stops a flood, but the overshoot is not zero."""
    result = LocalSandbox(tmp_path, workspace_mb=10).exec(
        "dd if=/dev/zero of=big bs=1M count=3000 2>/dev/null", 60
    )
    assert result.quota_exceeded
    assert dir_usage_bytes(tmp_path) < 2500 * MB  # far below the 3000 MB it tried to write


def test_docker_gets_a_per_file_size_limit_equal_to_the_quota(tmp_path):
    args = build_run_args(
        workspace=tmp_path, command="true", image="img",
        limits=SandboxLimits(workspace_mb=7), tenant_id="t", name="n", user=None,
    )  # fmt: skip
    assert args[args.index("--ulimit") + 1] == f"fsize={7 * MB}:{7 * MB}"


def _fake_run(monkeypatch, result):
    seen = {}

    def fake(args, **kwargs):
        seen.update(kwargs)
        return result

    monkeypatch.setattr(docker_module, "run_capped", fake)
    return seen


def test_docker_passes_the_workspace_and_quota_to_the_runner(tmp_path, monkeypatch):
    seen = _fake_run(monkeypatch, ProcessResult(0, ""))
    DockerSandbox(tmp_path, check_daemon=False, limits=SandboxLimits(workspace_mb=9)).exec("x", 5)
    assert seen["watch_dir"] == tmp_path and seen["max_disk_bytes"] == 9 * MB


def test_docker_kills_the_container_and_reports_a_quota_overrun(tmp_path, monkeypatch):
    _fake_run(monkeypatch, ProcessResult(-9, "...", quota_exceeded=True))
    killed = []
    monkeypatch.setattr(docker_module.subprocess, "run", lambda args, **kw: killed.append(args))
    result = DockerSandbox(tmp_path, check_daemon=False).exec("x", 5)
    assert result.quota_exceeded and killed and killed[0][:2] == ["docker", "kill"]


# --- the command line ---------------------------------------------------------------------------


def test_the_quota_flag_reaches_the_sandbox(monkeypatch):
    args = cli.build_parser().parse_args(["run", "--task", "t", "--workspace-quota-mb", "33"])
    sandbox = cli._sandbox_factory(args)(os.getcwd())
    assert isinstance(sandbox, LocalSandbox) and sandbox.workspace_mb == 33

    args = cli.build_parser().parse_args(
        ["run", "--task", "t", "--sandbox", "docker", "--workspace-quota-mb", "33"]
    )
    monkeypatch.setattr(DockerSandbox, "_ensure_ready", lambda self: None)
    assert cli._sandbox_factory(args)(os.getcwd()).limits.workspace_mb == 33


@pytest.mark.parametrize("command", ["run", "bench"])
def test_a_non_positive_quota_is_rejected(command, capsys):
    extra = ["--task", "bugfix-001"]
    assert cli.main([command, *extra, "--workspace-quota-mb", "0"]) == 2
    assert "at least 1" in capsys.readouterr().err
