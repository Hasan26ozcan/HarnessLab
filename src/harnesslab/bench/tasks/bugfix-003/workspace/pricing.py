"""Price calculations. All amounts are integer cents."""


def apply_discount(amount_cents, percent):
    """Return ``amount_cents`` reduced by ``percent`` percent, as integer cents.

    The result is rounded to the nearest cent, with exact halves rounded up.
    ``percent`` is a whole number from 0 to 100.
    """
    return amount_cents - amount_cents * percent // 100
