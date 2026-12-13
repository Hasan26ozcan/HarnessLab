"""Run a process with a hard timeout and a hard cap on captured output.

Both sandboxes use this, so a command can neither run forever nor fill the harness's memory
by printing. Standard output and error are merged in the order they were written, standard
input is closed, and on POSIX the whole process group is killed on timeout or overflow.
"""

from __future__ import annotations

import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from harnesslab.sandbox.diskusage import dir_usage_bytes

DEFAULT_MAX_OUTPUT_BYTES = 1_000_000
_JOIN_GRACE_S = 5
DISK_POLL_INTERVAL_S = 0.05


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    output: str
    timed_out: bool = False
    output_truncated: bool = False
    quota_exceeded: bool = False


def _kill(proc: subprocess.Popen[bytes]) -> None:
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)  # the process is its own group leader
        else:
            proc.kill()
    except OSError:
        pass  # already gone


def run_capped(
    args: str | Sequence[str],
    *,
    timeout_s: float,
    max_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    shell: bool = False,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    watch_dir: Path | None = None,
    max_disk_bytes: int | None = None,
    poll_interval_s: float = DISK_POLL_INTERVAL_S,
) -> ProcessResult:
    """Run ``args`` and return its combined output, capped at ``max_bytes``.

    On timeout, or when the output exceeds the cap, the process (group) is killed and the
    output captured so far is returned. A cap overflow appends a marker to the output.

    With ``watch_dir`` and ``max_disk_bytes`` the directory's disk use is polled while the
    command runs. The command is killed when the directory is over the limit **and** has grown
    since the command started, so a command that only deletes files still works in a
    workspace that is already over quota. This is a monitor, not a hard limit: a command can
    write for up to one poll interval before it is stopped.
    """
    watch = watch_dir if max_disk_bytes is not None else None
    baseline = dir_usage_bytes(watch) if watch is not None else 0
    proc = subprocess.Popen(
        args,
        shell=shell,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=os.name == "posix",
    )
    chunks: list[bytes] = []
    size = 0
    overflow = threading.Event()

    def read_output() -> None:
        nonlocal size
        assert proc.stdout is not None
        while True:
            data = proc.stdout.read1(65536)
            if not data:
                return
            room = max_bytes - size
            if room > 0:
                chunks.append(data[:room])
                size += min(len(data), room)
            if len(data) > room:
                overflow.set()
                return

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()

    def over_quota() -> bool:
        assert watch is not None and max_disk_bytes is not None
        # Over the limit AND bigger than when the command started. The walk may stop early,
        # but only once it has passed this threshold, so the comparison is always sound.
        threshold = max(max_disk_bytes, baseline)
        return dir_usage_bytes(watch, stop_after=threshold) > threshold

    deadline = time.monotonic() + timeout_s
    timed_out = False
    quota_killed = False
    next_poll = time.monotonic() + poll_interval_s
    while reader.is_alive() and not overflow.is_set():
        now = time.monotonic()
        if now >= deadline:
            timed_out = True
            break
        if watch is not None and now >= next_poll:
            if over_quota():
                quota_killed = True
                break
            next_poll = time.monotonic() + poll_interval_s
        reader.join(0.05)
    if not timed_out and not overflow.is_set() and not quota_killed:
        # Output is closed; the process gets whatever time remains to exit.
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            timed_out = True

    if timed_out or overflow.is_set() or quota_killed:
        _kill(proc)
    try:
        returncode = proc.wait(timeout=_JOIN_GRACE_S)
    except subprocess.TimeoutExpired:  # pragma: no cover - SIGKILL did not take effect
        returncode = -9
    reader.join(timeout=_JOIN_GRACE_S)
    if not reader.is_alive():
        proc.stdout.close()  # type: ignore[union-attr]

    # A command can finish between two polls; check once more so it is still reported.
    quota_late = (
        watch is not None
        and not quota_killed
        and not timed_out
        and not overflow.is_set()
        and over_quota()
    )

    output = b"".join(chunks).decode("utf-8", errors="replace")
    if overflow.is_set():
        output += f"\n[output capped at {max_bytes} bytes; command killed]"
    if (quota_killed or quota_late) and max_disk_bytes is not None:
        note = f"workspace is over its {max_disk_bytes // (1024 * 1024)} MB disk quota"
        output += f"\n[{note}{'; command killed' if quota_killed else ''}]"
    return ProcessResult(
        -1 if timed_out else returncode,
        output,
        timed_out,
        overflow.is_set(),
        quota_killed or quota_late,
    )
