"""JSONL trace writer. The event schema lives in ``observe/schema.py``.

Every event carries ``schema_version``, ``seq`` (1, 2, 3, ... per run), ``ts`` (Unix seconds),
``type`` and ``run_id``. The writer is thread safe, because GPU samples are written from a
background thread while the agent loop writes its own events.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


def new_run_id() -> str:
    return uuid.uuid4().hex


class TraceWriter:
    """Appends one JSON object per event. With ``path=None`` it records nothing."""

    def __init__(self, path: Path | None, *, run_id: str | None = None) -> None:
        self._path = path
        self._seq = 0
        self._lock = threading.Lock()
        self.run_id = run_id or new_run_id()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, event_type: str, **data: Any) -> None:
        if self._path is None:
            return
        with self._lock:
            self._seq += 1
            event = {
                "schema_version": SCHEMA_VERSION,
                "seq": self._seq,
                "ts": time.time(),
                "type": event_type,
                "run_id": self.run_id,
                **data,
            }
            with self._path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def read_trace(path: Path) -> list[dict[str, Any]]:
    """Load all events from a trace file as plain dicts (see ``schema.load_trace`` for typed)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]
