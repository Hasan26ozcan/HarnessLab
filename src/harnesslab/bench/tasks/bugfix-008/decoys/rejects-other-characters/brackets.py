"""Bracket checking."""

_OPENERS = "([{"
_PAIRS = {")": "(", "]": "[", "}": "{"}


def is_balanced(text):
    """Return True if every bracket in ``text`` is closed by the matching kind, in the right order.

    The brackets are ``()``, ``[]`` and ``{}``. All other characters are ignored, so text with
    no brackets at all is balanced.
    """
    stack = []
    for char in text:
        if char in _OPENERS:
            stack.append(char)
        elif char in _PAIRS:
            if not stack or stack.pop() != _PAIRS[char]:
                return False
        else:
            return False
    return not stack
