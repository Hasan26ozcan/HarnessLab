"""Model adapter for any OpenAI-compatible chat completions endpoint.

Works with hosted APIs and local servers (vLLM, llama.cpp server, Ollama) that expose
``POST {base_url}/chat/completions`` with tool calling. Standard library only.

With ``stream=True`` the reply is read as server-sent events, which makes the time to the first
token measurable (``ModelResponse.ttft_s``). Streaming needs the server to honor
``stream_options.include_usage``; without it token counts come back as 0.
"""

from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlparse

from harnesslab.core.models import ModelError
from harnesslab.core.types import Message, ModelResponse, ToolCall, Usage

_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
RAW_ARGUMENTS_KEY = "_raw_arguments"


def _opener(url: str) -> urllib.request.OpenerDirector:
    """Local servers are reached directly, ignoring any HTTP proxy in the environment."""
    if urlparse(url).hostname in _LOOPBACK:
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def to_wire_message(message: Message) -> dict[str, Any]:
    if message.role == "tool":
        result = message.tool_result
        return {
            "role": "tool",
            "tool_call_id": result.call_id if result else "",
            "content": message.content,
        }
    wire: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.role == "assistant" and message.tool_calls:
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": json.dumps(call.arguments)},
            }
            for call in message.tool_calls
        ]
    return wire


def to_wire_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "function", "function": spec} for spec in tools]


def _parse_tool_calls(raw_calls: list[dict[str, Any]]) -> list[ToolCall]:
    calls = []
    for number, raw in enumerate(raw_calls, start=1):
        function = raw.get("function", {})
        raw_arguments = function.get("arguments") or "{}"
        try:
            parsed = json.loads(raw_arguments) if isinstance(raw_arguments, str) else raw_arguments
        except json.JSONDecodeError:
            parsed = None
        # Keep what the model sent if it is not a JSON object, so the tool reports a clear
        # error and the trace shows exactly what was received.
        arguments = parsed if isinstance(parsed, dict) else {RAW_ARGUMENTS_KEY: raw_arguments}
        call_id = raw.get("id") or f"call_{number}"
        calls.append(ToolCall(call_id, function.get("name", ""), arguments))
    return calls


class OpenAICompatModel:
    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        api_key: str | None = None,
        timeout_s: float = 300,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        stream: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.stream = stream

    def complete(self, messages: list[Message], tools: list[dict[str, Any]]) -> ModelResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [to_wire_message(m) for m in messages],
            "temperature": self.temperature,
        }
        if tools:
            payload["tools"] = to_wire_tools(tools)
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        if self.stream:
            payload["stream"] = True
            payload["stream_options"] = {"include_usage": True}

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )

        started = time.perf_counter()
        try:
            with _opener(url).open(request, timeout=self.timeout_s) as response:
                if self.stream:
                    return self._read_stream(response, started)
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ModelError(f"HTTP {exc.code} from model server: {detail}") from None
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            http.client.HTTPException,
        ) as exc:
            raise ModelError(f"cannot reach model server at {self.base_url}: {exc}") from None

        try:
            data = json.loads(body)
            message = data["choices"][0]["message"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            raise ModelError(f"unexpected response from model server: {body[:300]}") from None

        usage = data.get("usage") or {}
        return ModelResponse(
            content=message.get("content") or "",
            tool_calls=_parse_tool_calls(message.get("tool_calls") or []),
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
        )

    def _read_stream(self, response: Any, started: float) -> ModelResponse:
        """Assemble a reply from server-sent events and time the first token."""
        content: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        usage: dict[str, Any] = {}
        first_token_s: float | None = None
        saw_chunk = finished = False
        for raw_line in response:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                raise ModelError(f"unexpected chunk from model server: {data[:300]}") from None
            if not isinstance(chunk, dict):
                raise ModelError(f"unexpected chunk from model server: {data[:300]}")
            if "error" in chunk:
                raise ModelError(f"model server error: {str(chunk['error'])[:300]}")
            saw_chunk = True
            usage = chunk.get("usage") or usage
            for choice in chunk.get("choices") or []:
                finished = finished or bool(choice.get("finish_reason"))
                delta = choice.get("delta") or {}
                text = delta.get("content")
                pieces = delta.get("tool_calls") or []
                if (text or pieces) and first_token_s is None:
                    first_token_s = time.perf_counter() - started
                if text:
                    content.append(text)
                for piece in pieces:
                    slot = calls.setdefault(
                        piece.get("index", 0), {"id": "", "function": {"name": "", "arguments": ""}}
                    )
                    slot["id"] = piece.get("id") or slot["id"]
                    function = piece.get("function") or {}
                    slot["function"]["name"] += function.get("name") or ""
                    slot["function"]["arguments"] += function.get("arguments") or ""
        if not saw_chunk:
            raise ModelError("the model server sent an empty stream")
        if not finished:
            raise ModelError("the model server closed the stream before the reply was complete")
        return ModelResponse(
            content="".join(content),
            tool_calls=_parse_tool_calls([calls[i] for i in sorted(calls)]),
            usage=Usage(
                input_tokens=int(usage.get("prompt_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
            ),
            ttft_s=first_token_s,
        )
