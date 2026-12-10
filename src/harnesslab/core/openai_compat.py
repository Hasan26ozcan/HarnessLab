"""Model adapter for any OpenAI-compatible chat completions endpoint.

Works with hosted APIs and local servers (vLLM, llama.cpp server, Ollama) that expose
``POST {base_url}/chat/completions`` with tool calling. Standard library only.
"""

from __future__ import annotations

import json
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
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s
        self.temperature = temperature
        self.max_tokens = max_tokens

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

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )

        try:
            with _opener(url).open(request, timeout=self.timeout_s) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ModelError(f"HTTP {exc.code} from model server: {detail}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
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
