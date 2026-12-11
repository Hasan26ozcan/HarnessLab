"""Detect NVIDIA GPUs and estimate which model sizes can fit.

Uses ``nvidia-smi`` only, so it needs no Python GPU libraries. Every function degrades to an
empty result when there is no GPU or the driver tools are missing.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass

# Bytes per parameter for common weight precisions. The 4-bit figure includes the scales and
# zero points that quantized formats store next to the weights.
BYTES_PER_PARAM = {"fp16": 2.0, "8-bit": 1.0, "4-bit": 0.55}
# Share of VRAM kept free for the KV cache, activations and the CUDA context.
DEFAULT_HEADROOM = 0.25


@dataclass(frozen=True)
class GpuInfo:
    name: str
    memory_mb: int
    driver: str


def parse_gpu_csv(text: str) -> list[GpuInfo]:
    """Parse the CSV that ``nvidia-smi --query-gpu=name,memory.total,driver_version`` prints.

    The query is run with ``--format=csv,noheader,nounits``: one GPU per line, memory in MiB.
    """
    gpus = []
    for line in text.splitlines():
        if not line.strip():
            continue
        # Names can contain commas in principle; the last two fields never do.
        parts = [p.strip() for p in line.rsplit(",", 2)]
        if len(parts) != 3 or not parts[1].isdigit():
            continue
        gpus.append(GpuInfo(name=parts[0], memory_mb=int(parts[1]), driver=parts[2]))
    return gpus


def parse_cuda_version(text: str) -> str | None:
    """Extract the CUDA version from the header of plain ``nvidia-smi`` output."""
    match = re.search(r"CUDA Version:\s*([0-9]+(?:\.[0-9]+)?)", text)
    return match.group(1) if match else None


def _run(args: list[str]) -> str | None:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 else None


def query_gpus() -> list[GpuInfo]:
    """Return the NVIDIA GPUs on this machine, or an empty list."""
    if shutil.which("nvidia-smi") is None:
        return []
    out = _run(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ]
    )
    return parse_gpu_csv(out) if out else []


def query_cuda_version() -> str | None:
    if shutil.which("nvidia-smi") is None:
        return None
    out = _run(["nvidia-smi"])
    return parse_cuda_version(out) if out else None


def max_params_billion(
    memory_mb: int, precision: str, *, headroom: float = DEFAULT_HEADROOM
) -> float:
    """Rough upper bound on model size (billions of parameters) that fits in ``memory_mb``.

    Counts weights only, after reserving ``headroom`` of VRAM. Real limits are lower for long
    contexts, large batches or tensor-parallel overhead; treat this as a first filter.
    """
    usable_gib = (memory_mb / 1024) * (1 - headroom)
    return usable_gib / BYTES_PER_PARAM[precision]


def sizing_summary(memory_mb: int) -> str:
    parts = [f"{p} ~{max_params_billion(memory_mb, p):.0f}B" for p in BYTES_PER_PARAM]
    return "rough max model size, weights only, 25% VRAM headroom: " + ", ".join(parts)
