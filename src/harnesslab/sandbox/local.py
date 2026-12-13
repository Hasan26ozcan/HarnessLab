"""Host execution. NOT isolated: commands run directly on the machine.

Only use this for trusted code (reference solutions, scripted demos, task validation).
Real model output must run in an isolated sandbox.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from harnesslab.sandbox.base import ExecResult
from harnesslab.sandbox.process import DEFAULT_MAX_OUTPUT_BYTES, run_capped

MB = 1024 * 1024


class LocalSandbox:
    """Runs commands on the host. ``isolated`` is False on purpose."""

    isolated = False

    def __init__(
        self,
        root: Path,
        *,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
        workspace_mb: int | None = None,
    ) -> None:
        self.root = Path(root)
        self.max_output_bytes = max_output_bytes
        self.workspace_mb = workspace_mb  # None: no disk quota

    def exec(self, command: str, timeout_s: float) -> ExecResult:
        # Put the current interpreter's directory first so `python` resolves to it.
        path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
        result = run_capped(
            command,
            shell=True,
            cwd=self.root,
            env={**os.environ, "PATH": path},
            timeout_s=timeout_s,
            max_bytes=self.max_output_bytes,
            watch_dir=self.root,
            max_disk_bytes=None if self.workspace_mb is None else self.workspace_mb * MB,
        )
        return ExecResult(
            result.returncode,
            result.output,
            result.timed_out,
            result.output_truncated,
            result.quota_exceeded,
        )
