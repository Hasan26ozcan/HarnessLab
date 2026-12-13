"""Docker sandbox: one throwaway container per command.

Isolation comes from the container flags built in ``build_run_args``: no network, memory,
CPU and process limits, all capabilities dropped, a read-only root filesystem, and only the
tenant's workspace directory mounted read-write.

Each command starts a fresh container (about half a second of overhead). Week 6 replaces this
with a Rust executor behind the same ``Sandbox`` interface.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

from harnesslab.core.tenancy import DEFAULT_TENANT, validate_tenant_id
from harnesslab.sandbox.base import ExecResult, SandboxError, SandboxLimits
from harnesslab.sandbox.process import DEFAULT_MAX_OUTPUT_BYTES, run_capped

DEFAULT_IMAGE = "python:3.12-slim"
CONTAINER_WORKDIR = "/workspace"
MB = 1024 * 1024


def docker_daemon_available() -> bool:
    """True if the docker CLI exists and can reach a running daemon."""
    if shutil.which("docker") is None:
        return False
    try:
        proc = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            timeout=10,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return proc.returncode == 0


def build_run_args(
    *,
    workspace: Path,
    command: str,
    image: str,
    limits: SandboxLimits,
    tenant_id: str,
    name: str,
    user: str | None,
) -> list[str]:
    """Build the ``docker run`` argument list. Pure, so it can be tested without Docker."""
    args = [
        "docker",
        "run",
        "--rm",
        "--name",
        name,
        "--label",
        "harnesslab=1",
        "--label",
        f"harnesslab.tenant={tenant_id}",
        "--memory",
        f"{limits.memory_mb}m",
        "--memory-swap",
        f"{limits.memory_mb}m",
        "--cpus",
        str(limits.cpus),
        "--pids-limit",
        str(limits.pids),
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
        "--tmpfs",
        f"/tmp:rw,size={limits.tmpfs_mb}m",
        # No single file may exceed the whole quota; the poller in run_capped bounds the total.
        "--ulimit",
        f"fsize={limits.workspace_mb * MB}:{limits.workspace_mb * MB}",
    ]
    if not limits.network:
        args += ["--network", "none"]
    if user:
        args += ["--user", user]
    args += [
        "-v",
        f"{Path(workspace).resolve()}:{CONTAINER_WORKDIR}:rw",
        "-w",
        CONTAINER_WORKDIR,
        "-e",
        "HOME=/tmp",
        "-e",
        "PYTHONDONTWRITEBYTECODE=1",
        image,
        "sh",
        "-c",
        command,
    ]
    return args


class DockerSandbox:
    """Runs each command in a fresh, locked-down container."""

    isolated = True

    def __init__(
        self,
        root: Path,
        *,
        image: str = DEFAULT_IMAGE,
        limits: SandboxLimits | None = None,
        tenant_id: str = DEFAULT_TENANT,
        check_daemon: bool = True,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self.root = Path(root)
        self.max_output_bytes = max_output_bytes
        self.image = image
        self.limits = limits or SandboxLimits()
        self.tenant_id = validate_tenant_id(tenant_id)
        self._check_daemon = check_daemon

    def _ensure_ready(self) -> None:
        """Fail loudly if Docker is unusable.

        The Docker CLI reports some infrastructure failures (such as an unreachable daemon)
        with an ordinary exit code, so they cannot be told apart from a failing command after
        the fact. Checking once up front keeps infrastructure errors out of benchmark results.
        """
        if self._check_daemon:
            if not docker_daemon_available():
                raise SandboxError(
                    "docker daemon is not reachable; start Docker (run `harnesslab doctor`)"
                )
            self._check_daemon = False  # verified; skip the check for later commands

    def _user(self) -> str | None:
        getuid = getattr(os, "getuid", None)
        if getuid is None:  # Windows: Docker Desktop maps file ownership itself
            return None
        return f"{getuid()}:{os.getgid()}"

    def exec(self, command: str, timeout_s: float) -> ExecResult:
        self._ensure_ready()
        name = f"harnesslab-{self.tenant_id}-{uuid.uuid4().hex[:12]}"
        args = build_run_args(
            workspace=self.root,
            command=command,
            image=self.image,
            limits=self.limits,
            tenant_id=self.tenant_id,
            name=name,
            user=self._user(),
        )
        try:
            result = run_capped(
                args,
                timeout_s=timeout_s,
                max_bytes=self.max_output_bytes,
                watch_dir=self.root,
                max_disk_bytes=self.limits.workspace_mb * MB,
            )
        except FileNotFoundError:
            raise SandboxError("docker CLI not found") from None
        if result.timed_out or result.output_truncated or result.quota_exceeded:
            # Killing the docker client does not stop the container; kill it by name.
            subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
        elif result.returncode == 125:  # docker itself failed (bad image, ...)
            raise SandboxError(f"docker run failed: {result.output.strip()[:300]}")
        return ExecResult(
            result.returncode,
            result.output,
            result.timed_out,
            result.output_truncated,
            result.quota_exceeded,
        )
