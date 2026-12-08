"""Tool interface and the default workspace tools.

WARNING: the default tools confine file *paths* to a workspace directory, but
``run_command`` executes on the host. It is NOT a sandbox. Real isolation is
introduced in Week 2 behind the same interface.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from harnesslab.core.types import ToolCall, ToolResult

DEFAULT_MAX_OUTPUT_CHARS = 4000
DEFAULT_COMMAND_TIMEOUT_S = 60


class ToolError(Exception):
    """A recoverable tool failure that is reported back to the model."""


def truncate(text: str, limit: int) -> str:
    """Truncate text visibly so a cut-off is never silent."""
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n[truncated {len(text) - limit} chars]"


def run_shell(command: str, cwd: Path, timeout_s: float) -> tuple[int, str]:
    """Run a shell command on the host and return (exit code, stdout + stderr).

    The current interpreter's directory is put first on PATH so ``python`` resolves to it.
    Raises ``subprocess.TimeoutExpired`` on timeout. Not isolated; see the module warning.
    """
    path = os.path.dirname(sys.executable) + os.pathsep + os.environ.get("PATH", "")
    proc = subprocess.run(
        command,
        shell=True,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        env={**os.environ, "PATH": path},
    )
    return proc.returncode, proc.stdout + proc.stderr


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
        path = (self.root / relative).resolve()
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
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
    command_timeout_s: int = DEFAULT_COMMAND_TIMEOUT_S,
) -> ToolRegistry:
    def read_file(arguments: dict[str, Any]) -> str:
        path = workspace.resolve(_str_arg(arguments, "path"))
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise ToolError(f"file not found: {arguments['path']}") from None
        except (IsADirectoryError, UnicodeDecodeError) as exc:
            raise ToolError(f"cannot read {arguments['path']}: {exc}") from None
        return truncate(text, max_output_chars)

    def write_file(arguments: dict[str, Any]) -> str:
        path = workspace.resolve(_str_arg(arguments, "path"))
        content = _str_arg(arguments, "content")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} chars to {arguments['path']}"

    def run_command(arguments: dict[str, Any]) -> str:
        command = _str_arg(arguments, "command")
        try:
            returncode, output = run_shell(command, workspace.root, command_timeout_s)
        except subprocess.TimeoutExpired:
            raise ToolError(f"command timed out after {command_timeout_s}s") from None
        return truncate(f"exit code: {returncode}\n{output}", max_output_chars)

    return ToolRegistry(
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
