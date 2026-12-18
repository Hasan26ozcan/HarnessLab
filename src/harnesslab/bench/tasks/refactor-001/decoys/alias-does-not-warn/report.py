"""Plain-text reports."""

from billing import order_total


def receipt_line(name, price, quantity, tax_rate=0.0):
    """Return ``"<name>: <total>"`` where the total is that single line's total in cents."""
    return f"{name}: {order_total([(price, quantity)], tax_rate)}"


def grand_total_line(orders, tax_rate=0.0):
    """Return ``"TOTAL: <total>"`` for all ``orders`` (each a list of items) combined."""
    items = [item for order in orders for item in order]
    return f"TOTAL: {order_total(items, tax_rate)}"
