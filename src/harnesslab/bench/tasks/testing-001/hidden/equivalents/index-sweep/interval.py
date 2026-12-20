"""Interval utilities."""


def merge_intervals(intervals):
    """Merge overlapping or touching closed intervals (see the task description)."""
    ordered = sorted(tuple(pair) for pair in intervals)
    for start, end in ordered:
        if start > end:
            raise ValueError("invalid interval")
    merged = []
    i = 0
    while i < len(ordered):
        start, end = ordered[i]
        i += 1
        while i < len(ordered) and ordered[i][0] <= end:
            end = max(end, ordered[i][1])
            i += 1
        merged.append((start, end))
    return merged
