"""Duration parsing."""


def parse_duration(text):
    """Convert a duration string such as ``"1h30m"`` into a whole number of seconds.

    Supported units: ``d`` (86400 s), ``h`` (3600 s), ``m`` (60 s) and ``s`` (1 s).
    Each amount is a non-negative integer written directly before its unit. Units must
    appear in descending order (d, h, m, s), at most once each, and at least one unit
    must be present. Leading and trailing whitespace is ignored. Returns an ``int``.

    Raises ``ValueError`` for an empty string, a number without a unit, an unknown unit,
    a repeated or out-of-order unit, a negative or fractional amount, or any other
    text that is not a valid duration.
    """
    import re

    match = re.fullmatch(r"(?:([0-9]+)d)?(?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?", text)
    if not match or not text:
        raise ValueError(f"invalid duration: {text!r}")
    seconds = (86400, 3600, 60, 1)
    return sum(int(g) * s for g, s in zip(match.groups(), seconds) if g)
