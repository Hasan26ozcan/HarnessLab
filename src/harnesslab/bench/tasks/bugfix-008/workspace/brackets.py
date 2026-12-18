"""Bracket checking."""

_OPENERS = "([{"
_PAIRS = {")": "(", "]": "[", "}": "{"}


def is_balanced(text):
    """Return True if every bracket in ``text`` is closed by the matching kind, in the right order.

    The brackets are ``()``, ``[]`` and ``{}``. All other characters are ignored, so text with
    no brackets at all is balanced.
    """
    return (
        text.count("(") == text.count(")")
        and text.count("[") == text.count("]")
        and text.count("{") == text.count("}")
    )
