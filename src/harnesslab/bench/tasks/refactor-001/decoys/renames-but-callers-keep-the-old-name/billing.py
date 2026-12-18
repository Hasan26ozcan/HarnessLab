"""Billing calculations. All amounts are integer cents."""

import warnings


def order_total(items, tax_rate=0.0):
    """Return the total in cents for ``items``, with tax added.

    ``items`` is a list of ``(unit_price_cents, quantity)`` pairs. ``tax_rate`` is a fraction
    (0.25 means 25 percent); the tax is rounded half up to a whole cent.
    """
    subtotal = sum(price * quantity for price, quantity in items)
    tax = int(subtotal * tax_rate + 0.5)
    return subtotal + tax


def calc_total(items, tax_rate=0.0):
    """Deprecated alias of ``order_total``. Use that instead."""
    warnings.warn("calc_total is deprecated; use order_total", DeprecationWarning, stacklevel=2)
    return order_total(items, tax_rate)
