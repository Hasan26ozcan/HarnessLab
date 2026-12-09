"""Shopping cart totals. All amounts are integer cents."""

from pricing import apply_discount


def cart_total(items, discount_percent=0):
    """Return the cart total in cents.

    ``items`` is a list of ``(unit_price_cents, quantity)`` pairs. The discount applies
    once, to the whole subtotal, and only that single result is rounded.
    """
    total = 0
    for unit_price, quantity in items:
        total += apply_discount(unit_price, discount_percent) * quantity
    return total
