"""Interval utilities."""


def merge_intervals(intervals):
    """Merge overlapping or touching closed intervals (see the task description)."""
    pairs = [tuple(pair) for pair in intervals]
    if any(start > end for start, end in pairs):
        raise ValueError("invalid interval")
    pairs.sort(key=lambda pair: pair[0])
    result = []
    for start, end in pairs:
        if result and start <= result[-1][1]:
            previous_start, previous_end = result.pop()
            result.append((previous_start, max(previous_end, end)))
        else:
            result.append((start, end))
    return result
