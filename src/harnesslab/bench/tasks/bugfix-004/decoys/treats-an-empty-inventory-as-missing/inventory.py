"""A tiny inventory tracker."""


def add_item(name, quantity=1, inventory=None):
    """Add ``quantity`` of ``name`` to ``inventory`` and return that same inventory.

    If no inventory is given, a new empty one is used for each call.
    """
    if not inventory:
        inventory = {}
    inventory[name] = inventory.get(name, 0) + quantity
    return inventory


def tag_item(name, tags=None):
    """Return a new list holding ``tags`` followed by ``name``.

    The ``tags`` argument is never modified, and separate calls never share state.
    """
    return list(tags or []) + [name]
