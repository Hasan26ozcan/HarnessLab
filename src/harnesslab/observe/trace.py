"""Minimal JSONL trace writer.

Week 4 replaces this with OpenTelemetry and a typed trace schema; the event names used by the
agent loop (run_start, model_call, tool_call, tool_result, run_end) are meant to carry over.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any


class TraceWriter:
    """Appends one JSON object per event. With ``path=None`` it records nothing."""

    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._seq = 0
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, **data: Any) -> None:
        if self._path is None:
            return
        self._seq += 1
        event = {"seq": self._seq, "ts": time.time(), "type": event_type, **data}
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_trace(path: Path) -> list[dict[str, Any]]:
    """Load all events from a trace file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
