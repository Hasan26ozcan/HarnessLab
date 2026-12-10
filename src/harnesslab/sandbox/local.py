"""Host execution. NOT isolated: commands run directly on the machine.

Only use this for trusted code (reference solutions, scripted demos, task validation).
Real model output must run in an isolated sandbox.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from harnesslab.sandbox.base import ExecResult


def run_shell(command: str, cwd: Path, timeout_s: float) -> tuple[int, str]:
    """Run a shell command on the host and return (exit code, stdout + stderr).

    The current interpreter's directory is put first on PATH so ``python`` resolves to it.
    Raises ``subprocess.TimeoutExpired`` on timeout.
    """
    path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
    proc = subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        env={**os.environ, "PATH": path},
    )
    return proc.returncode, proc.stdout + proc.stderr


class LocalSandbox:
    """Runs commands on the host. ``isolated`` is False on purpose."""

    isolated = False

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def exec(self, command: str, timeout_s: float) -> ExecResult:
        try:
            returncode, output = run_shell(command, self.root, timeout_s)
        except subprocess.TimeoutExpired:
            return ExecResult(-1, "", timed_out=True)
        return ExecResult(returncode, output)
