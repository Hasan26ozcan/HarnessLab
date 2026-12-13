"""Measure how much disk space a directory tree uses, without following symlinks.

Used to enforce the workspace quota. The size is what the files occupy on disk
(`st_blocks`, so sparse files and many tiny files are counted honestly) and falls back to
`st_size` where the platform has no block count (Windows).
"""

from __future__ import annotations

import os
from pathlib import Path


def _usage(info: os.stat_result) -> int:
    blocks = getattr(info, "st_blocks", None)
    return blocks * 512 if blocks is not None else info.st_size


def dir_usage_bytes(root: Path, *, stop_after: int | None = None) -> int:
    """Disk bytes used under ``root``.

    Symlinks are counted as the link itself and never followed, so a link out of the
    workspace cannot make the tree look bigger or smaller. Entries that vanish or cannot be
    read while walking are skipped. With ``stop_after`` the walk ends as soon as the total
    exceeds it; the returned value is then only a lower bound, which keeps each check cheap
    even when a command is generating millions of files.
    """
    total = 0
    pending = [os.fspath(root)]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        info = entry.stat(follow_symlinks=False)
                        total += _usage(info)
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                    except OSError:
                        continue  # removed while walking, or unreadable
                    if stop_after is not None and total > stop_after:
                        return total
        except OSError:
            continue
    return total
