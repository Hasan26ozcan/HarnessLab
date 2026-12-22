"""Streaming replies: time to first token, tool-call assembly and failure handling."""

from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from harnesslab import cli
from harnesslab.bench.runner import TaskResult, summarize
from harnesslab.bench.task import load_task, materialize, verify
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ModelError
from harnesslab.core.openai_compat import OpenAICompatModel
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import Message
from harnesslab.observe.metrics import (
    decode_tokens_per_s,
    mean_ttft_s,
    prefill_tokens_per_s,
    run_decode_tokens_per_s,
)
from harnesslab.observe.reconstruct import reconstruct
from harnesslab.observe.schema import load_trace
from harnesslab.observe.trace import TraceWriter, read_trace


def sse(payload) -> str:
    return f"data: {payload if isinstance(payload, str) else json.dumps(payload)}\n\n"


def delta(**fields) -> dict:
    return {"choices": [{"index": 0, "delta": fields, "finish_reason": None}]}


FINISH = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
USAGE = {"choices": [], "usage": {"prompt_tokens": 30, "completion_tokens": 8}}


@contextmanager
def serve_stream(lines, *, first_delay=0.0, raw=None):
    """Serve one streamed reply. ``lines`` are SSE text blocks; ``raw`` replaces the body."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            time.sleep(first_delay)
            if raw is not None:
                self.wfile.write(raw)
                return
            for block in lines:
                self.wfile.write(block.encode())
                self.wfile.flush()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", seen
    finally:
        server.shutdown()
        server.server_close()


def model(url, **kwargs):
    return OpenAICompatModel(url, "m", timeout_s=5, stream=True, **kwargs)


ASK = [Message("user", "hi")]


def test_a_streamed_text_reply_is_assembled_and_timed():
    lines = [
        sse(delta(role="assistant", content="")),
        sse(delta(content="Hel")),
        sse(delta(content="lo")),
        sse(FINISH),
        sse(USAGE),
        sse("[DONE]"),
    ]
    with serve_stream(lines, first_delay=0.2) as (url, seen):
        reply = model(url).complete(ASK, [])
    assert reply.content == "Hello" and reply.tool_calls == []
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (30, 8)
    assert reply.ttft_s is not None and 0.2 <= reply.ttft_s < 2.0
    assert seen[0]["stream"] is True and seen[0]["stream_options"] == {"include_usage": True}


def test_the_first_token_is_the_first_one_with_content():
    lines = [sse(delta(role="assistant")), sse(delta(content="x")), sse(FINISH), sse("[DONE]")]
    with serve_stream(lines) as (url, _):
        reply = model(url).complete(ASK, [])
    assert reply.ttft_s is not None and reply.content == "x"
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (0, 0)  # no usage sent


def test_tool_calls_are_assembled_from_deltas_in_index_order():
    first = {"index": 1, "id": "call_b", "function": {"name": "read_file", "arguments": ""}}
    lines = [
        sse(delta(tool_calls=[first])),
        sse(delta(tool_calls=[{"index": 1, "function": {"arguments": '{"path": "b.'}}])),
        sse(delta(tool_calls=[{"index": 0, "id": "call_a", "function": {"name": "run_command"}}])),
        sse(delta(tool_calls=[{"index": 1, "function": {"arguments": 'txt"}'}}])),
        sse(delta(tool_calls=[{"index": 0, "function": {"arguments": '{"command": "ls"}'}}])),
        sse(FINISH),
        sse("[DONE]"),
    ]
    with serve_stream(lines) as (url, _):
        reply = model(url).complete(ASK, [])
    assert [(c.id, c.name, c.arguments) for c in reply.tool_calls] == [
        ("call_a", "run_command", {"command": "ls"}),
        ("call_b", "read_file", {"path": "b.txt"}),
    ]
    assert reply.ttft_s is not None  # a tool-call delta counts as the first token


def test_a_tool_call_without_an_id_gets_a_generated_one():
    piece = {"id": None, "function": {"name": "run_command", "arguments": "{}"}}
    with serve_stream([sse(delta(tool_calls=[piece])), sse(FINISH), sse("[DONE]")]) as (url, _):
        reply = model(url).complete(ASK, [])
    assert reply.tool_calls[0].id == "call_1" and reply.tool_calls[0].arguments == {}


def test_comments_blank_lines_and_other_fields_are_ignored():
    lines = [
        ": keep-alive\n\n",
        "event: ping\n\n",
        sse(delta(content="ok")),
        sse(FINISH),
        sse("[DONE]"),
    ]
    with serve_stream(lines) as (url, _):
        assert model(url).complete(ASK, []).content == "ok"


def test_a_finish_reason_is_enough_when_done_is_missing():
    with serve_stream([sse(delta(content="ok")), sse(FINISH)]) as (url, _):
        assert model(url).complete(ASK, []).content == "ok"


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        ([sse("{not json")], "unexpected chunk"),
        ([sse("5")], "unexpected chunk"),
        ([sse({"error": {"message": "overloaded"}})], "model server error"),
        ([sse("[DONE]")], "empty stream"),
        ([], "empty stream"),
        ([sse(delta(content="half a reply"))], "before the reply was complete"),
    ],
    ids=["bad-json", "not-an-object", "error-chunk", "only-done", "nothing", "cut-off"],
)
def test_a_broken_stream_becomes_a_model_error(lines, message):
    with serve_stream(lines) as (url, _):
        with pytest.raises(ModelError, match=message):
            model(url).complete(ASK, [])


def test_a_stream_that_stalls_times_out_as_a_model_error():
    with serve_stream([sse(delta(content="x"))], first_delay=1.5) as (url, _):
        slow = OpenAICompatModel(url, "m", timeout_s=0.3, stream=True)
        with pytest.raises(ModelError, match="cannot reach model server"):
            slow.complete(ASK, [])


def test_a_body_cut_short_is_a_model_error_in_plain_mode_too():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Length", "500")
            self.end_headers()
            self.wfile.write(b'{"choices": [')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1"
        with pytest.raises(ModelError, match="cannot reach model server"):
            OpenAICompatModel(url, "m", timeout_s=5).complete(ASK, [])
    finally:
        server.shutdown()
        server.server_close()


def test_the_trace_records_the_time_to_first_token(tmp_path):
    lines = [sse(delta(content="done")), sse(FINISH), sse(USAGE), sse("[DONE]")]
    trace = tmp_path / "t.jsonl"
    with serve_stream(lines, first_delay=0.1) as (url, _):
        run_agent(model(url), default_tools(Workspace(tmp_path)), "p", trace=TraceWriter(trace))
    call = next(e for e in read_trace(trace) if e["type"] == "model_call")
    assert call["ttft_s"] is not None and call["ttft_s"] >= 0.1
    assert call["duration_s"] >= call["ttft_s"] and call["output_tokens"] == 8


def test_metrics_are_none_when_they_cannot_be_computed():
    assert decode_tokens_per_s(100, 2.0, 0.5) == pytest.approx(100 / 1.5)
    assert decode_tokens_per_s(100, 2.0, None) is None
    assert decode_tokens_per_s(0, 2.0, 0.5) is None
    assert decode_tokens_per_s(100, 0.5, 0.5) is None  # no time left for decoding
    assert prefill_tokens_per_s(300, 0.5) == pytest.approx(600)
    assert prefill_tokens_per_s(300, None) is None
    assert prefill_tokens_per_s(300, 0.0) is None
    assert prefill_tokens_per_s(0, 0.5) is None


# --- Day 10: streaming through the loop, the bench runner and the CLI ---------------------------


@contextmanager
def serve_replies(replies, *, first_delay=0.0):
    """Serve one streamed reply per request, in order (each reply is a list of SSE blocks)."""
    queue = list(replies)
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            time.sleep(first_delay)
            for block in queue.pop(0):
                self.wfile.write(block.encode())
                self.wfile.flush()

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", seen
    finally:
        server.shutdown()
        server.server_close()


def streamed_reference(task_id):
    """Turn a task's reference trajectory into streamed replies, split into small deltas."""
    task = load_task(task_id)
    turns = json.loads(task.reference_trajectory.read_text(encoding="utf-8"))
    replies = []
    for number, turn in enumerate(turns):
        blocks = [sse(delta(role="assistant", content=""))]
        text = turn.get("content", "")
        for start in range(0, len(text), 7):
            blocks.append(sse(delta(content=text[start : start + 7])))
        for index, call in enumerate(turn.get("tool_calls", [])):
            arguments = json.dumps(call["arguments"])
            head = {
                "index": index,
                "id": f"call_{number}_{index}",
                "function": {"name": call["name"]},
            }
            blocks.append(
                sse(delta(tool_calls=[{**head, "function": {**head["function"], "arguments": ""}}]))
            )
            for start in range(0, len(arguments), 5):
                piece = {"index": index, "function": {"arguments": arguments[start : start + 5]}}
                blocks.append(sse(delta(tool_calls=[piece])))
        usage = {"choices": [], "usage": {"prompt_tokens": 20, "completion_tokens": 9}}
        blocks += [sse(FINISH), sse(usage), sse("[DONE]")]
        replies.append(blocks)
    return task, replies


def test_a_streamed_run_solves_a_task_and_rebuilds_from_its_trace(tmp_path):
    task, replies = streamed_reference("bugfix-001")
    workspace = Workspace(tmp_path / "ws")
    materialize(task, workspace.root)
    trace = tmp_path / "t.jsonl"
    with serve_replies(replies, first_delay=0.05) as (url, seen):
        result = run_agent(
            model(url),
            default_tools(workspace),
            task.prompt,
            max_steps=task.max_steps,
            trace=TraceWriter(trace),
        )
    assert result.stop_reason == "done" and len(seen) == len(replies)
    assert all(s.response.ttft_s is not None and s.response.ttft_s >= 0.05 for s in result.steps)
    assert verify(task, workspace.root).passed

    rebuilt = reconstruct(load_trace(trace))
    assert rebuilt.messages == result.messages
    assert [c.ttft_s for c in rebuilt.model_calls] == [s.response.ttft_s for s in result.steps]
    assert (rebuilt.input_tokens, rebuilt.output_tokens) == (20 * len(replies), 9 * len(replies))


def test_bench_with_stream_reports_the_time_to_first_token(tmp_path, capsys):
    _, replies = streamed_reference("bugfix-001")
    out, traces = tmp_path / "rows.jsonl", tmp_path / "traces"
    with serve_replies(replies, first_delay=0.05) as (url, _):
        code = cli.main(
            ["bench", "--task", "bugfix-001", "--model", "openai", "--model-name", "m",
             "--base-url", url, "--unsafe-host", "--stream", "--out", str(out),
             "--trace-dir", str(traces)]
        )  # fmt: skip
    printed = capsys.readouterr().out
    assert code == 0 and "[PASS] bugfix-001" in printed
    assert "mean time to first token:" in printed
    row = json.loads(out.read_text(encoding="utf-8"))
    assert row["passed"] is True and row["ttft_s"] >= 0.05

    assert cli.main(["trace", str(traces / "bugfix-001-r1.jsonl")]) == 0
    shown = capsys.readouterr().out
    assert "latency: mean time to first token" in shown and "tokens/s" in shown


def test_a_run_that_is_not_streamed_has_no_time_to_first_token(tmp_path, capsys):
    out, trace = tmp_path / "rows.jsonl", tmp_path / "t.jsonl"
    assert cli.main(["run", "--task", "bugfix-001", "--trace", str(trace)]) == 0
    assert cli.main(["bench", "--task", "bugfix-001", "--out", str(out)]) == 0
    assert "mean time to first token" not in capsys.readouterr().out.split("passed:")[1]
    assert json.loads(out.read_text(encoding="utf-8"))["ttft_s"] is None
    assert cli.main(["trace", str(trace)]) == 0
    assert "latency: not measured" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["run", "bench"])
def test_stream_needs_a_real_model(command, capsys):
    assert cli.main([command, "--task", "bugfix-001", "--stream"]) == 2
    assert "--stream needs --model openai" in capsys.readouterr().err


def write_calls(path, calls):
    """Write a minimal valid trace holding the given (output_tokens, duration_s, ttft_s) calls."""
    trace = TraceWriter(path)
    trace.emit("run_start", tenant_id="default", prompt="p", system_prompt="s", max_steps=9,
               tools=[], attrs={})  # fmt: skip
    for step, (tokens, duration, ttft) in enumerate(calls):
        trace.emit("model_call", step=step, content="x", tool_calls=[], input_tokens=3,
                   output_tokens=tokens, duration_s=duration, ttft_s=ttft)  # fmt: skip
    trace.emit("run_end", stop_reason="done", steps=len(calls), error=None, duration_s=1.0,
               gpu=None)  # fmt: skip


@pytest.mark.parametrize(
    ("calls", "expected", "absent"),
    [
        (
            [(100, 2.0, 0.5), (50, 1.0, 0.5)],
            "mean time to first token 0.500s, decode 75.0 tokens/s",
            "",
        ),
        ([(10, 1.0, 1.0)], "mean time to first token 1.000s", "tokens/s"),
        (
            [(10, 1.0, None), (20, 3.0, 1.0)],
            "mean time to first token 1.000s, decode 10.0 tokens/s",
            "",
        ),
    ],
    ids=["two-calls", "no-decode-time", "mixed-streamed-and-not"],
)
def test_the_trace_command_reports_latency(tmp_path, capsys, calls, expected, absent):
    path = tmp_path / "t.jsonl"
    write_calls(path, calls)
    assert cli.main(["trace", str(path)]) == 0
    shown = capsys.readouterr().out
    assert expected in shown
    assert not absent or absent not in shown


def test_run_decode_rate_divides_totals_not_per_call_rates():
    from types import SimpleNamespace as C

    long_call = C(output_tokens=1000, duration_s=11.0, ttft_s=1.0)  # 100 tokens/s
    tiny_call = C(output_tokens=1, duration_s=2.0, ttft_s=1.0)  # 1 token/s
    assert run_decode_tokens_per_s([long_call, tiny_call]) == pytest.approx(1001 / 11.0)
    assert run_decode_tokens_per_s([]) is None
    assert run_decode_tokens_per_s([C(output_tokens=5, duration_s=1.0, ttft_s=None)]) is None
    assert run_decode_tokens_per_s([C(output_tokens=0, duration_s=2.0, ttft_s=0.5)]) is None
    assert mean_ttft_s([C(ttft_s=0.2), C(ttft_s=None), C(ttft_s=0.4)]) == pytest.approx(0.3)
    assert mean_ttft_s([C(ttft_s=None)]) is None


def _result(**overrides) -> TaskResult:
    base = dict(
        task_id="t", category="bugfix", difficulty=1, split="dev", repeat=1,
        tenant_id="default", model="m", sandbox="host", passed=True,
        stop_reason="done", error=None, steps=3, tool_errors=0, input_tokens=10,
        output_tokens=5, agent_s=1.0, verify_s=0.1, tests_run=6, trace=None,
    )  # fmt: skip
    base.update(overrides)
    return TaskResult(**base)


def test_the_summary_averages_only_the_runs_that_were_streamed():
    assert summarize([_result(ttft_s=0.2), _result(ttft_s=None), _result(ttft_s=0.4)])[
        "mean_ttft_s"
    ] == pytest.approx(0.3)
    assert summarize([_result(ttft_s=None)])["mean_ttft_s"] is None
    assert summarize([])["mean_ttft_s"] is None
