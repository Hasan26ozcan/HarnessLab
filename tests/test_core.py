import json
import sys

import pytest

from harnesslab.core.loop import run_agent
from harnesslab.core.models import ScriptedModel
from harnesslab.core.tools import ToolError, Workspace, default_tools, truncate
from harnesslab.core.types import ModelResponse, ToolCall
from harnesslab.observe.trace import TraceWriter, read_trace


def _call(name, **arguments):
    return ToolCall("c1", name, arguments)


def test_workspace_blocks_escape(tmp_path):
    ws = Workspace(tmp_path)
    for bad in ["../outside.txt", "/etc/passwd", "a/../../x"]:
        with pytest.raises(ToolError):
            ws.resolve(bad)


def test_write_then_read_roundtrip(tmp_path):
    tools = default_tools(Workspace(tmp_path))
    assert not tools.execute(_call("write_file", path="a/b.txt", content="hi")).is_error
    result = tools.execute(_call("read_file", path="a/b.txt"))
    assert result.output == "hi" and not result.is_error


def test_tool_errors_are_results_not_crashes(tmp_path):
    tools = default_tools(Workspace(tmp_path))
    assert tools.execute(_call("nope")).is_error
    assert tools.execute(_call("read_file")).is_error
    assert tools.execute(_call("read_file", path="missing.txt")).is_error
    assert tools.execute(_call("read_file", path="../x")).is_error


def test_truncation_is_visible():
    text = truncate("x" * 50, 10)
    assert text.endswith("[truncated 40 chars]")
    assert truncate("short", 10) == "short"


def test_run_command_reports_exit_code_and_timeout(tmp_path):
    tools = default_tools(Workspace(tmp_path), command_timeout_s=1)
    ok = tools.execute(_call("run_command", command=f'"{sys.executable}" -c "print(42)"'))
    assert "exit code: 0" in ok.output and "42" in ok.output
    slow = tools.execute(
        _call("run_command", command=f'"{sys.executable}" -c "import time; time.sleep(5)"')
    )
    assert slow.is_error and "timed out" in slow.output


def test_loop_done_and_trace(tmp_path):
    tools = default_tools(Workspace(tmp_path))
    model = ScriptedModel(
        [
            ModelResponse("writing", [_call("write_file", path="f.txt", content="x")]),
            ModelResponse("done"),
        ]
    )
    trace_path = tmp_path / "trace.jsonl"
    result = run_agent(model, tools, "task", trace=TraceWriter(trace_path))
    assert result.stop_reason == "done" and len(result.steps) == 2
    assert (tmp_path / "f.txt").read_text() == "x"
    types = [event["type"] for event in read_trace(trace_path)]
    assert types == ["run_start", "model_call", "tool_call", "tool_result", "model_call", "run_end"]


def test_loop_stops_at_max_steps(tmp_path):
    tools = default_tools(Workspace(tmp_path))
    looping = ScriptedModel([ModelResponse("again", [_call("run_command", command="echo hi")])] * 5)
    result = run_agent(looping, tools, "task", max_steps=3)
    assert result.stop_reason == "max_steps" and len(result.steps) == 3


def test_loop_reports_model_error(tmp_path):
    result = run_agent(ScriptedModel([]), default_tools(Workspace(tmp_path)), "task")
    assert result.stop_reason == "error" and "no more turns" in (result.error or "")


def test_trace_lines_are_valid_json(tmp_path):
    path = tmp_path / "t.jsonl"
    TraceWriter(path).emit("x", value="ü")
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[0])["value"] == "ü"
