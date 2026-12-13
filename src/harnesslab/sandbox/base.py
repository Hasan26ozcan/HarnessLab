"""The sandbox interface: where untrusted commands run.

A sandbox executes shell commands against a workspace directory it was created for.
Implementations differ in isolation; ``isolated`` says whether the host is protected.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class SandboxError(Exception):
    """The sandbox itself failed (not the command running inside it)."""


@dataclass(frozen=True)
class SandboxLimits:
    """Resource limits applied to every command."""

    memory_mb: int = 512
    cpus: float = 1.0
    pids: int = 256
    network: bool = False
    tmpfs_mb: int = 64
    workspace_mb: int = 512  # disk the workspace may use (see sandbox/process.py)


@dataclass(frozen=True)
class ExecResult:
    returncode: int
    output: str
    timed_out: bool = False
    output_truncated: bool = False  # output hit the byte cap and the command was killed
    quota_exceeded: bool = False  # the workspace grew past its disk quota


class Sandbox(Protocol):
    isolated: bool

    def exec(self, command: str, timeout_s: float) -> ExecResult:
        """Run ``command`` in the sandbox's workspace and return its result."""
        ...
