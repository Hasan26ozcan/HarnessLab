"""Derived model-call metrics.

Time to first token (TTFT) is the latency the user waits before anything appears; it is
dominated by prompt processing (prefill). After that the model generates ("decodes") tokens at a
steady rate. Both need a streamed reply (``ttft_s`` is None otherwise), so the metrics are None
when they cannot be computed rather than a misleading 0.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def decode_tokens_per_s(
    output_tokens: int, duration_s: float, ttft_s: float | None
) -> float | None:
    """Generated tokens per second after the first token arrived."""
    if ttft_s is None or output_tokens <= 0:
        return None
    decoding = duration_s - ttft_s
    return output_tokens / decoding if decoding > 0 else None


def mean_ttft_s(calls: Iterable[Any]) -> float | None:
    """Mean time to first token over the calls that were streamed (None if none were)."""
    values = [call.ttft_s for call in calls if call.ttft_s is not None]
    return sum(values) / len(values) if values else None


def run_decode_tokens_per_s(calls: Iterable[Any]) -> float | None:
    """Decode rate of a whole run: generated tokens over time spent decoding, summed over the
    streamed calls whose rate can be computed. Dividing totals (not averaging per-call rates)
    keeps a one-token call from counting as much as a long one."""
    tokens = 0
    seconds = 0.0
    for call in calls:
        if call.ttft_s is None or call.output_tokens <= 0:
            continue
        decoding = call.duration_s - call.ttft_s
        if decoding > 0:
            tokens += call.output_tokens
            seconds += decoding
    return tokens / seconds if seconds > 0 else None


def prefill_tokens_per_s(input_tokens: int, ttft_s: float | None) -> float | None:
    """Prompt tokens processed per second before the first token (an upper-level estimate:
    TTFT also includes network time and queueing)."""
    if ttft_s is None or ttft_s <= 0 or input_tokens <= 0:
        return None
    return input_tokens / ttft_s
