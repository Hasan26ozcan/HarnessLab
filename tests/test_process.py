import os
import sys
import time

import pytest

from harnesslab.sandbox.local import LocalSandbox
from harnesslab.sandbox.process import run_capped

PY = f'"{sys.executable}"'


def _py(code: str) -> str:
    return f'{PY} -c "{code}"'


def test_captures_output_and_exit_code():
    result = run_capped(_py("print(1); raise SystemExit(4)"), shell=True, timeout_s=10)
    assert result.returncode == 4 and "1" in result.output
    assert not result.timed_out and not result.output_truncated


def test_stderr_is_merged_in_order():
    code = "import sys; print('a', flush=True); print('b', file=sys.stderr, flush=True); print('c')"
    result = run_capped(_py(code), shell=True, timeout_s=10)
    assert result.output.split() == ["a", "b", "c"]


def test_timeout_returns_promptly_with_partial_output():
    started = time.monotonic()
    code = "import time; print('early', flush=True); time.sleep(30)"
    result = run_capped(_py(code), shell=True, timeout_s=1)
    assert result.timed_out and result.returncode == -1
    assert "early" in result.output
    assert time.monotonic() - started < 10


def test_output_is_capped_and_the_command_is_killed():
    started = time.monotonic()
    # write() returns a truthy count, so all() keeps going forever without storing anything.
    code = "import sys, itertools; all(sys.stdout.write('x' * 100000) for _ in itertools.count())"
    result = run_capped(_py(code), shell=True, timeout_s=30, max_bytes=50_000)
    assert result.output_truncated and not result.timed_out
    assert result.output.startswith("x" * 100)
    assert len(result.output) < 50_000 + 200  # cap plus the marker line
    assert "[output capped at 50000 bytes" in result.output
    assert time.monotonic() - started < 20  # killed, not run to the 30 s timeout


def test_huge_output_does_not_grow_harness_memory():
    import resource

    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    result = run_capped(
        _py("import sys; sys.stdout.write('x' * 300_000_000)"),
        shell=True,
        timeout_s=60,
        max_bytes=1_000_000,
    )
    growth_mb = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1024
    assert result.output_truncated
    assert growth_mb < 100, f"harness memory grew by {growth_mb:.0f} MB"


def test_output_exactly_at_the_cap_is_not_truncated():
    result = run_capped(_py("import sys; sys.stdout.write('y' * 1000)"), shell=True,
                        timeout_s=10, max_bytes=1000)
    assert not result.output_truncated and len(result.output) == 1000


def test_stdin_is_closed_so_a_reading_command_does_not_hang():
    started = time.monotonic()
    result = run_capped(_py("import sys; print(repr(sys.stdin.read()))"), shell=True, timeout_s=20)
    assert result.output.strip() == "''" and not result.timed_out
    assert time.monotonic() - started < 10


def test_invalid_utf8_does_not_crash():
    result = run_capped(_py("import sys; sys.stdout.buffer.write(b'\\xff\\xfe ok')"), shell=True,
                        timeout_s=10)
    assert "ok" in result.output


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX only")
def test_timeout_kills_background_children_too(tmp_path):
    marker = tmp_path / "survivor"
    # The background child would create the marker after 3 s if it survived the kill.
    command = f"(sleep 3; touch {marker}) & sleep 30"
    result = run_capped(command, shell=True, timeout_s=1)
    assert result.timed_out
    time.sleep(4)
    assert not marker.exists(), "a background child outlived the timeout"


def test_local_sandbox_reports_truncation(tmp_path):
    sandbox = LocalSandbox(tmp_path, max_output_bytes=1000)
    result = sandbox.exec(_py("import sys; sys.stdout.write('z' * 100000)"), 20)
    assert result.output_truncated and len(result.output) < 1300
