import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from harnesslab.bench.task import load_task, materialize, verify
from harnesslab.core.loop import run_agent
from harnesslab.core.models import ModelError
from harnesslab.core.openai_compat import RAW_ARGUMENTS_KEY, OpenAICompatModel
from harnesslab.core.tools import Workspace, default_tools
from harnesslab.core.types import Message, ToolCall, ToolResult


def chat_response(content="", tool_calls=(), prompt_tokens=11, completion_tokens=5):
    message = {"role": "assistant", "content": content}
    if tool_calls:
        message["tool_calls"] = [
            {
                "id": f"call_{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for i, (name, arguments) in enumerate(tool_calls, start=1)
        ]
    return {
        "choices": [{"index": 0, "message": message}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
    }


@contextmanager
def serve(*responses):
    """A tiny local server that returns the given responses in order.

    Each item is a dict (sent as JSON with status 200), a ``(status, text)`` tuple, or a
    callable taking the parsed request body. Yields ``(base_url, requests)``.
    """
    queue = list(responses)
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append({"path": self.path, "headers": dict(self.headers), "body": body})
            item = queue.pop(0)
            status, text = 200, None
            if isinstance(item, tuple):
                status, text = item
            elif callable(item):
                text = json.dumps(item(body))
            else:
                text = json.dumps(item)
            payload = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", seen
    finally:
        server.shutdown()
        server.server_close()


def _model(base_url, **kwargs):
    return OpenAICompatModel(base_url, "test-model", timeout_s=5, **kwargs)


def test_text_response_and_usage():
    with serve(chat_response("hello", prompt_tokens=42, completion_tokens=7)) as (url, seen):
        response = _model(url).complete([Message("user", "hi")], [])
    assert response.content == "hello" and response.tool_calls == []
    assert (response.usage.input_tokens, response.usage.output_tokens) == (42, 7)
    assert seen[0]["path"] == "/v1/chat/completions"
    assert seen[0]["body"]["model"] == "test-model" and "tools" not in seen[0]["body"]


def test_tool_specs_are_sent_in_function_format_and_calls_are_parsed():
    specs = [{"name": "read_file", "description": "d", "parameters": {"type": "object"}}]
    reply = chat_response("", [("read_file", {"path": "a.py"})])
    with serve(reply) as (url, seen):
        response = _model(url).complete([Message("user", "go")], specs)
    assert seen[0]["body"]["tools"] == [{"type": "function", "function": specs[0]}]
    assert response.tool_calls == [ToolCall("call_1", "read_file", {"path": "a.py"})]


def test_api_key_is_sent_as_bearer_token_only_when_given():
    with serve(chat_response("a"), chat_response("b")) as (url, seen):
        _model(url, api_key="sk-test").complete([Message("user", "x")], [])
        _model(url).complete([Message("user", "x")], [])
    assert seen[0]["headers"]["Authorization"] == "Bearer sk-test"
    assert "Authorization" not in seen[1]["headers"]


def test_assistant_tool_calls_and_tool_results_are_converted_to_wire_format():
    history = [
        Message("system", "s"),
        Message("user", "u"),
        Message("assistant", "", [ToolCall("c1", "read_file", {"path": "x"})]),
        Message("tool", "file text", tool_result=ToolResult("c1", "file text")),
    ]
    with serve(chat_response("ok")) as (url, seen):
        _model(url).complete(history, [])
    wire = seen[0]["body"]["messages"]
    assert wire[2]["tool_calls"][0]["function"] == {
        "name": "read_file",
        "arguments": json.dumps({"path": "x"}),
    }
    assert wire[3] == {"role": "tool", "tool_call_id": "c1", "content": "file text"}


def test_invalid_json_arguments_are_kept_and_reported_by_the_tool(tmp_path):
    broken = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "c1",
                            "function": {"name": "read_file", "arguments": "{not json"},
                        }
                    ],
                }
            }
        ]
    }
    with serve(broken) as (url, _):
        response = _model(url).complete([Message("user", "x")], [])
    call = response.tool_calls[0]
    assert call.arguments == {RAW_ARGUMENTS_KEY: "{not json"}
    result = default_tools(Workspace(tmp_path)).execute(call)
    assert result.is_error and "missing or invalid argument" in result.output


def test_http_errors_become_model_errors():
    with serve((500, '{"error": "boom"}')) as (url, _):
        with pytest.raises(ModelError, match="HTTP 500"):
            _model(url).complete([Message("user", "x")], [])


def test_malformed_responses_become_model_errors():
    with serve({"unexpected": True}) as (url, _):
        with pytest.raises(ModelError, match="unexpected response"):
            _model(url).complete([Message("user", "x")], [])


def test_unreachable_server_becomes_a_model_error():
    with pytest.raises(ModelError, match="cannot reach"):
        _model("http://127.0.0.1:1/v1").complete([Message("user", "x")], [])


def test_local_servers_bypass_http_proxies(monkeypatch):
    for name in ["http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY"]:
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    with serve(chat_response("direct")) as (url, _):
        assert _model(url).complete([Message("user", "x")], []).content == "direct"


def test_agent_solves_a_task_end_to_end_through_the_adapter(tmp_path):
    """Real loop + real adapter + real tools + real verifier; only the 'model' is canned."""
    task = load_task("bugfix-001")
    reference = json.loads(task.reference_trajectory.read_text(encoding="utf-8"))
    replies = [
        chat_response(
            turn.get("content", ""),
            [(call["name"], call["arguments"]) for call in turn.get("tool_calls", [])],
        )
        for turn in reference
    ]
    workspace = Workspace(tmp_path)
    materialize(task, workspace.root)
    with serve(*replies) as (url, seen):
        result = run_agent(
            _model(url), default_tools(workspace), task.prompt, max_steps=task.max_steps
        )
    assert result.stop_reason == "done" and len(seen) == len(reference)
    # Each later request must carry the earlier tool results back to the model.
    last_roles = [m["role"] for m in seen[-1]["body"]["messages"]]
    assert last_roles.count("tool") == sum(len(t.get("tool_calls", [])) for t in reference)
    assert verify(task, workspace.root).passed
    assert sum(s.response.usage.input_tokens for s in result.steps) == 11 * len(reference)
