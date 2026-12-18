"""Billing calculations. All amounts are integer cents."""


def order_total(items, tax_rate=0.0):
    """Return the total in cents for ``items``, with tax added.

    ``items`` is a list of ``(unit_price_cents, quantity)`` pairs. ``tax_rate`` is a fraction
    (0.25 means 25 percent); the tax is rounded half up to a whole cent.
    """
    subtotal = sum(price * quantity for price, quantity in items)
    tax = int(subtotal * tax_rate + 0.5)
    return subtotal + tax


calc_total = order_total
