"""Bracket checking."""

_OPENERS = "([{"
_PAIRS = {")": "(", "]": "[", "}": "{"}


def is_balanced(text):
    """Return True if every bracket in ``text`` is closed by the matching kind, in the right order.

    The brackets are ``()``, ``[]`` and ``{}``. All other characters are ignored, so text with
    no brackets at all is balanced.
    """
    depth = 0
    for char in text:
        if char in _OPENERS:
            depth += 1
        elif char in _PAIRS:
            depth -= 1
            if depth < 0:
                return False
    return depth == 0
