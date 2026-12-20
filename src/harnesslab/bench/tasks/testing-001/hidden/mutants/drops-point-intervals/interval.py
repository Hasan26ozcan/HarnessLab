"""Interval utilities."""


def merge_intervals(intervals):
    """Merge overlapping or touching closed intervals.

    ``intervals`` is an iterable of ``(start, end)`` pairs of numbers with ``start <= end``. Two
    intervals are merged when they overlap or touch, that is when the next one starts at or before
    the end of the current one: (1, 3) and (3, 5) merge into (1, 5), but (1, 3) and (4, 5) stay
    apart.

    Returns a new list of ``(start, end)`` tuples sorted by start. The input is not modified and
    may be unsorted. An empty input gives an empty list.

    Raises ValueError if any pair has ``start > end``.
    """
    items = []
    for start, end in intervals:
        if start > end:
            raise ValueError(f"invalid interval: ({start}, {end})")
        if start != end:
            items.append((start, end))
    items.sort()
    merged = []
    for start, end in items:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged
