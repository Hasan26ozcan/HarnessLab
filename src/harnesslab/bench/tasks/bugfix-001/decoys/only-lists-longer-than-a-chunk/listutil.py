"""Small list helpers."""


def chunk(items, size):
    """Split ``items`` into consecutive chunks of ``size``; the last may be shorter."""
    if size < 1:
        raise ValueError("size must be at least 1")
    result = []
    for start in range(0, len(items) - size + 1, size):
        result.append(items[start : start + size])
    remainder = len(items) % size
    if remainder and len(items) > size:
        result.append(items[-remainder:])
    return result
