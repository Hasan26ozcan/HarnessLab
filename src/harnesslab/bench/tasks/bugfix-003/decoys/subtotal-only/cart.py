"""Shopping cart totals. All amounts are integer cents."""

from pricing import apply_discount


def cart_total(items, discount_percent=0):
    """Return the cart total in cents.

    ``items`` is a list of ``(unit_price_cents, quantity)`` pairs. The discount applies
    once, to the whole subtotal, and only that single result is rounded.
    """
    subtotal = sum(unit_price * quantity for unit_price, quantity in items)
    return apply_discount(subtotal, discount_percent)
