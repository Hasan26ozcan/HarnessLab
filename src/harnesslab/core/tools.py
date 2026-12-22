"""Tool interface and the default workspace tools.

File tools confine *paths* to the workspace directory. ``run_command`` goes through a
``Sandbox``; by default that is the host (``LocalSandbox``, NOT isolated). Anything driven by
a real model must pass an isolated sandbox such as ``DockerSandbox``.
"""

from __future__ import annotations

import os
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harnesslab.core.types import ToolCall, ToolResult
from harnesslab.sandbox.base import Sandbox
from harnesslab.sandbox.local import LocalSandbox

DEFAULT_MAX_OUTPUT_CHARS = 4000
DEFAULT_COMMAND_TIMEOUT_S = 60


class ToolError(Exception):
    """A recoverable tool failure that is reported back to the model."""


def truncate(text: str, limit: int) -> str:
    """Truncate text visibly so a cut-off is never silent."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[truncated {len(text) - limit} chars]"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[dict[str, Any]], str]

    def spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


class ToolRegistry:
    def __init__(self, tools: list[Tool]) -> None:
        self._tools = {tool.name: tool for tool in tools}
        self._events: list[dict[str, Any]] = []

    def record(self, event_type: str, **data: Any) -> None:
        """Let a tool report a side event (such as a sandbox command) for the trace."""
        self._events.append({"type": event_type, **data})

    def take_events(self) -> list[dict[str, Any]]:
        """Return and clear the side events recorded since the last call."""
        events, self._events = self._events, []
        return events

    def specs(self) -> list[dict[str, Any]]:
        return [tool.spec() for tool in self._tools.values()]

    def execute(self, call: ToolCall) -> ToolResult:
        tool = self._tools.get(call.name)
        if tool is None:
            return ToolResult(call.id, f"unknown tool: {call.name}", is_error=True)
        try:
            return ToolResult(call.id, tool.handler(call.arguments))
        except ToolError as exc:
            return ToolResult(call.id, str(exc), is_error=True)


class Workspace:
    """A directory that file tools are confined to."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def resolve(self, relative: str) -> Path:
        try:
            path = (self.root / relative).resolve()
        except (ValueError, OSError) as exc:  # NUL byte, name too long, symlink loop, ...
            raise ToolError(f"invalid path {relative[:80]!r}: {exc}") from None
        if not path.is_relative_to(self.root):
            raise ToolError(f"path escapes workspace: {relative}")
        return path


def _str_arg(arguments: dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str):
        raise ToolError(f"missing or invalid argument: {key}")
    return value


def default_tools(
    workspace: Workspace,
    *,
    sandbox: Sandbox | None = None,
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
    command_timeout_s: int = DEFAULT_COMMAND_TIMEOUT_S,
) -> ToolRegistry:
    sandbox = sandbox or LocalSandbox(workspace.root)

    # A UTF-8 character is at most 4 bytes, so this many bytes always cover max_output_chars.
    max_read_bytes = max_output_chars * 4

    def read_file(arguments: dict[str, Any]) -> str:
        name = _str_arg(arguments, "path")
        path = workspace.resolve(name)
        try:
            # O_NONBLOCK: opening a FIFO that the sandboxed command created must not hang us.
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        except FileNotFoundError:
            raise ToolError(f"file not found: {name}") from None
        except OSError as exc:
            raise ToolError(f"cannot read {name}: {exc.strerror or exc}") from None
        try:
            info = os.fstat(fd)
            is_regular = stat.S_ISREG(info.st_mode)
        except OSError as exc:
            os.close(fd)
            raise ToolError(f"cannot read {name}: {exc.strerror or exc}") from None
        if not is_regular:  # a directory, FIFO, socket or device
            os.close(fd)
            raise ToolError(f"not a regular file: {name}")
        try:
            with os.fdopen(fd, "rb") as handle:  # takes ownership of fd
                data = handle.read(max_read_bytes + 1)  # never load a huge file into memory
        except OSError as exc:
            raise ToolError(f"cannot read {name}: {exc.strerror or exc}") from None
        if len(data) > max_read_bytes:
            text = data[:max_read_bytes].decode("utf-8", errors="replace")
            return f"{text[:max_output_chars]}\n[truncated: file is {info.st_size} bytes]"
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ToolError(f"cannot read {name}: not valid UTF-8 ({exc.reason})") from None
        return truncate(text, max_output_chars)

    def write_file(arguments: dict[str, Any]) -> str:
        name = _str_arg(arguments, "path")
        path = workspace.resolve(name)
        content = _str_arg(arguments, "content")
        try:
            if path.exists() and not path.is_file():
                raise ToolError(f"not a regular file: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:  # a parent is a file, name too long, permissions, disk full, ...
            raise ToolError(f"cannot write {name}: {exc.strerror or exc}") from None
        return f"wrote {len(content)} chars to {name}"

    def run_command(arguments: dict[str, Any]) -> str:
        command = _str_arg(arguments, "command")
        started = time.perf_counter()
        result = sandbox.exec(command, command_timeout_s)
        registry.record(
            "sandbox_exec",
            command=command,
            returncode=result.returncode,
            timed_out=result.timed_out,
            output_truncated=result.output_truncated,
            quota_exceeded=result.quota_exceeded,
            isolated=sandbox.isolated,
            duration_s=time.perf_counter() - started,
        )
        if result.timed_out:
            raise ToolError(f"command timed out after {command_timeout_s}s")
        return truncate(f"exit code: {result.returncode}\n{result.output}", max_output_chars)

    registry = ToolRegistry(
        [
            Tool(
                "read_file",
                "Read a UTF-8 text file from the workspace.",
                {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
                read_file,
            ),
            Tool(
                "write_file",
                "Create or overwrite a file in the workspace.",
                {
                    "type": "object",
                    "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"],
                },
                write_file,
            ),
            Tool(
                "run_command",
                "Run a shell command in the workspace and return its exit code and output.",
                {
                    "type": "object",
                    "properties": {"command": {"type": "string"}},
                    "required": ["command"],
                },
                run_command,
            ),
        ]
    )
    return registry
