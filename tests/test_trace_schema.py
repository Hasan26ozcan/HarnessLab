"""The typed trace schema, validation, and the reconstruction gate (docs/ONTOLOGY.md gate 1)."""

from __future__ import annotations

import copy
import json

import pytest

from harnesslab.bench.runner import run_task
from harnesslab.bench.task import list_task_ids, load_task
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ModelError, ScriptedModel
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import ModelResponse, ToolCall, Usage
from harnesslab.observe.reconstruct import reconstruct
from harnesslab.observe.schema import (
    EVENT_TYPES,
    GpuSample,
    RunEnd,
    RunStart,
    SandboxExec,
    TraceError,
    load_trace,
    parse_event,
    parse_trace,
)
from harnesslab.observe.trace import SCHEMA_VERSION, TraceWriter, new_run_id, read_trace


def _base(seq, event_type, **fields):
    return {
        "schema_version": SCHEMA_VERSION, "seq": seq, "ts": 1.0 + seq, "type": event_type,
        "run_id": "run1", **fields,
    }  # fmt: skip


def _good_trace():
    return [
        _base(1, "run_start", tenant_id="acme", prompt="p", system_prompt="s", max_steps=3,
              tools=["read_file"], attrs={"task_id": "t"}),
        _base(2, "model_call", step=0, content="hi", input_tokens=5, output_tokens=2,
              duration_s=0.5, ttft_s=0.1,
              tool_calls=[{"id": "c1", "name": "read_file", "arguments": {"path": "a"}}]),
        _base(3, "tool_call", step=0, id="c1", name="read_file", arguments={"path": "a"}),
        _base(4, "sandbox_exec", step=0, call_id="c1", command="ls", returncode=0,
              timed_out=False, output_truncated=False, quota_exceeded=False, isolated=True,
              duration_s=0.01),
        _base(5, "tool_result", step=0, call_id="c1", is_error=False, output="x", duration_s=0.02),
        _base(6, "gpu_sample", gpu=0, mem_used_mb=100.0, mem_total_mb=8000.0, util_pct=40.0),
        _base(7, "run_end", stop_reason="done", steps=1, duration_s=1.0, error=None,
              gpu={"samples": 1}),
    ]  # fmt: skip


# ---- the gate: a run can be rebuilt from its trace alone ---------------------------------


@pytest.mark.parametrize("task_id", list_task_ids())
def test_every_benchmark_run_can_be_rebuilt_from_its_trace(task_id, tmp_path):
    task = load_task(task_id)
    trace = tmp_path / "run.jsonl"
    outcome = run_task(
        task,
        lambda t: ScriptedModel.from_file(t.reference_trajectory),
        model_label="scripted",
        tenant_id="acme",
        repeat=3,
        trace_path=trace,
    )
    rebuilt = reconstruct(load_trace(trace))
    live = outcome.run
    assert rebuilt.messages == live.messages
    assert rebuilt.stop_reason == live.stop_reason and rebuilt.error == live.error
    assert rebuilt.steps == len(live.steps)
    assert rebuilt.input_tokens == sum(s.response.usage.input_tokens for s in live.steps)
    assert rebuilt.run_id == live.run_id == outcome.result.run_id != ""
    assert rebuilt.tenant_id == "acme"
    assert rebuilt.attrs == {
        "task_id": task_id, "category": task.category, "split": task.split,
        "model": "scripted", "sandbox": "host", "repeat": "3",
    }  # fmt: skip
    commands = [
        c.arguments["command"]
        for m in live.messages
        for c in m.tool_calls
        if c.name == "run_command"
    ]
    assert [e.command for e in rebuilt.sandbox_execs] == commands


def test_a_run_that_ends_in_a_model_error_is_rebuilt_too(tmp_path):
    class Broken:
        def complete(self, messages, tools):
            raise ModelError("server down")

    trace = tmp_path / "t.jsonl"
    live = run_agent(
        Broken(), default_tools(Workspace(tmp_path)), "do it", trace=TraceWriter(trace)
    )
    rebuilt = reconstruct(load_trace(trace))
    assert (rebuilt.stop_reason, rebuilt.error) == ("error", "server down")
    assert rebuilt.messages == live.messages and rebuilt.steps == 0


def test_a_run_with_two_steps_and_a_tool_error_keeps_order(tmp_path):
    first = ModelResponse(
        "look", [ToolCall("a1", "read_file", {"path": "missing.txt"})], Usage(7, 3)
    )
    second = ModelResponse("giving up")
    trace = tmp_path / "t.jsonl"
    live = run_agent(
        ScriptedModel([first, second]), default_tools(Workspace(tmp_path)), "p",
        trace=TraceWriter(trace),
    )  # fmt: skip
    rebuilt = reconstruct(load_trace(trace))
    assert rebuilt.messages == live.messages
    assert rebuilt.messages[3].tool_result.is_error is True
    assert (rebuilt.input_tokens, rebuilt.output_tokens) == (7, 3)


def test_gpu_samples_and_summary_are_part_of_the_rebuilt_run():
    rebuilt = reconstruct(parse_trace(_good_trace()))
    assert [s.util_pct for s in rebuilt.gpu_samples] == [40.0]
    assert rebuilt.gpu_summary == {"samples": 1} and rebuilt.duration_s == 1.0


# ---- the writer --------------------------------------------------------------------------


def test_every_event_carries_the_envelope(tmp_path):
    path = tmp_path / "t.jsonl"
    writer = TraceWriter(path, run_id="fixed")
    writer.emit("x", a=1)
    writer.emit("y")
    first, second = read_trace(path)
    assert first["schema_version"] == SCHEMA_VERSION and first["run_id"] == "fixed"
    assert (first["seq"], second["seq"]) == (1, 2) and first["type"] == "x" and first["a"] == 1


def test_run_ids_are_unique_and_a_silent_writer_still_has_one():
    assert new_run_id() != new_run_id()
    assert len(TraceWriter(None).run_id) == 32


def test_concurrent_writers_never_interleave_a_line(tmp_path):
    import threading

    path = tmp_path / "t.jsonl"
    writer = TraceWriter(path)

    def work(name):
        for i in range(60):
            writer.emit("gpu_sample", who=name, pad="x" * 500, i=i)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    events = read_trace(path)  # every line must be valid JSON
    assert [e["seq"] for e in events] == list(range(1, 241))


# ---- parsing -----------------------------------------------------------------------------


def test_a_good_trace_parses_into_typed_events():
    events = parse_trace(_good_trace())
    assert [type(e).__name__ for e in events] == [
        "RunStart", "ModelCall", "ToolCall", "SandboxExec", "ToolResult", "GpuSample", "RunEnd",
    ]  # fmt: skip
    assert isinstance(events[0], RunStart) and events[0].tenant_id == "acme"
    assert isinstance(events[3], SandboxExec) and events[3].isolated is True
    assert isinstance(events[5], GpuSample) and events[5].gpu == 0
    assert isinstance(events[6], RunEnd) and events[6].gpu == {"samples": 1}
    assert set(EVENT_TYPES) == {e["type"] for e in _good_trace()}


def test_optional_fields_may_be_left_out():
    trace = _good_trace()
    del trace[1]["ttft_s"], trace[0]["attrs"], trace[5]["util_pct"]
    events = parse_trace(trace)
    assert events[1].ttft_s is None and events[0].attrs == {} and events[5].util_pct is None


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda e: e.update(schema_version=2), "unsupported schema_version 2"),
        (lambda e: e.pop("schema_version"), "unsupported schema_version None"),
        (lambda e: e.update(type="nope"), "unknown event type 'nope'"),
        (lambda e: e.update(type=7), "unknown event type 7"),
        (lambda e: e.update(extra=1), "unknown field(s): extra"),
        (lambda e: e.pop("tenant_id"), "missing field 'tenant_id'"),
        (lambda e: e.update(max_steps="3"), "field 'max_steps' must be int, got str"),
        (lambda e: e.update(max_steps=True), "field 'max_steps' must be int, got bool"),
        (lambda e: e.update(tools="read_file"), "field 'tools' must be list"),
        (lambda e: e.update(ts="now"), "field 'ts' must be num"),
    ],
)
def test_a_malformed_event_is_rejected_with_a_clear_message(mutate, message):
    event = copy.deepcopy(_good_trace()[0])
    mutate(event)
    with pytest.raises(TraceError, match=message.replace("(", r"\(").replace(")", r"\)")):
        parse_event(event)


def test_an_event_must_be_an_object():
    with pytest.raises(TraceError, match="must be an object, got list"):
        parse_event([1, 2])


def test_nullable_fields_reject_the_wrong_type_but_accept_null():
    trace = _good_trace()
    trace[1]["ttft_s"] = None
    parse_trace(trace)
    trace[1]["ttft_s"] = "fast"
    with pytest.raises(TraceError, match="ttft_s"):
        parse_trace(trace)


def test_the_gpu_field_is_an_index_on_samples_and_a_summary_on_run_end():
    trace = _good_trace()
    trace[5]["gpu"] = {"not": "an int"}
    with pytest.raises(TraceError, match="field 'gpu' must be int"):
        parse_trace(trace)
    trace = _good_trace()
    trace[6]["gpu"] = 3
    with pytest.raises(TraceError, match="field 'gpu' must be dict"):
        parse_trace(trace)


# ---- relations between events ------------------------------------------------------------


def _break(trace, edit):
    trace = copy.deepcopy(trace)
    return edit(trace) or trace


@pytest.mark.parametrize(
    ("edit", "message"),
    [
        (lambda t: t.clear(), "empty trace"),
        (lambda t: t[1:], "first event must be run_start"),
        (lambda t: t[:-1], "truncated trace"),
        (lambda t: t[:3] + [dict(t[-1], seq=4)], "tool call\\(s\\) without a result: c1"),
        (lambda t: t.__setitem__(2, dict(t[2], run_id="other")), "belongs to run other"),
        (lambda t: t.__setitem__(2, dict(t[2], seq=1)), "seq must increase"),
        (lambda t: t.insert(2, dict(t[0], seq=3)), "unexpected run_start"),
        (lambda t: t.insert(2, dict(t[-1], seq=3)), "unexpected run_end"),
        (lambda t: t.insert(3, dict(t[2], seq=3)), "duplicate tool call id 'c1'"),
        (lambda t: t.__setitem__(4, dict(t[4], call_id="zzz")), "answers unknown tool call 'zzz'"),
        (lambda t: t.__setitem__(3, dict(t[3], call_id="zzz")), "answers unknown tool call 'zzz'"),
        (lambda t: t.insert(5, dict(t[4], seq=5)), "has two results"),
    ],
)
def test_a_trace_that_breaks_the_relations_is_rejected(edit, message):
    raw = _break(_good_trace(), edit)
    # keep seq increasing where the edit did not intend to break it
    if "seq must increase" not in message:
        for number, event in enumerate(raw, start=1):
            event["seq"] = number
    with pytest.raises(TraceError, match=message):
        parse_trace(raw)


# ---- files -------------------------------------------------------------------------------


def test_load_trace_reads_a_file_and_skips_blank_lines(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in _good_trace()) + "\n\n", encoding="utf-8")
    assert len(load_trace(path)) == 7


def test_load_trace_names_the_bad_line(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps(_good_trace()[0]) + "\n{oops\n", encoding="utf-8")
    with pytest.raises(TraceError, match="line 2 is not valid JSON"):
        load_trace(path)


# ---- the `trace` command -----------------------------------------------------------------


def test_the_trace_command_summarizes_a_good_trace(tmp_path, capsys):
    from harnesslab import cli

    assert cli.main(["run", "--task", "bugfix-001", "--trace", str(tmp_path / "t.jsonl")]) == 0
    capsys.readouterr()
    assert cli.main(["trace", str(tmp_path / "t.jsonl")]) == 0
    out = capsys.readouterr().out
    assert "tenant default  stop=done" in out and "task_id=bugfix-001" in out
    assert "sandbox command(s)" in out and "error:" not in out


def test_the_trace_command_shows_a_recorded_error(tmp_path, capsys):
    from harnesslab import cli

    class Broken:
        def complete(self, messages, tools):
            raise ModelError("server down")

    path = tmp_path / "t.jsonl"
    run_agent(Broken(), default_tools(Workspace(tmp_path)), "p", trace=TraceWriter(path))
    assert cli.main(["trace", str(path)]) == 0
    assert "error: server down" in capsys.readouterr().out


@pytest.mark.parametrize("content", ["{oops\n", ""], ids=["bad-json", "empty"])
def test_the_trace_command_rejects_a_bad_file(tmp_path, capsys, content):
    from harnesslab import cli

    path = tmp_path / "t.jsonl"
    path.write_text(content, encoding="utf-8")
    assert cli.main(["trace", str(path)]) == 1
    assert "invalid trace:" in capsys.readouterr().err


def test_the_trace_command_reports_a_missing_file(tmp_path, capsys):
    from harnesslab import cli

    assert cli.main(["trace", str(tmp_path / "nope.jsonl")]) == 1
    assert "invalid trace:" in capsys.readouterr().err
