"""Order summaries."""

import billing


def order_summary(order_id, items, tax_rate=0.0):
    """Return a dict with the order id, the number of units and the total in cents."""
    return {
        "id": order_id,
        "units": sum(quantity for _, quantity in items),
        "total": billing.order_total(items, tax_rate),
    }
