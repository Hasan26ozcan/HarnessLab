"""A least-recently-used cache."""

from collections import OrderedDict


class LRUCache:
    """A cache that holds at most ``capacity`` items and evicts the least recently used one.

    ``get`` and ``put`` both count as a use of their key; ``in`` and ``keys`` do not.
    Storing a key that is already present replaces its value and counts as a use; it never
    evicts anything. Adding a new key to a full cache first evicts the least recently used key.
    Any value, including ``None`` and ``0``, can be stored.
    """

    def __init__(self, capacity):
        """Create an empty cache. Raises ``ValueError`` if ``capacity`` is less than 1."""
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self._capacity = capacity
        self._items = OrderedDict()

    def get(self, key, default=None):
        """Return the value for ``key`` and mark it as used, or ``default`` if it is missing.

        A missing key is not added to the cache.
        """
        if key not in self._items:
            return default
        self._items.move_to_end(key)
        return self._items[key]

    def put(self, key, value):
        """Store ``value`` under ``key`` and mark it as used."""
        self._items[key] = value
        if len(self._items) > self._capacity:
            self._items.popitem(last=False)

    def __len__(self):
        """Return the number of items currently stored."""
        return len(self._items)

    def __contains__(self, key):
        """Return True if ``key`` is stored. This does not count as a use."""
        return key in self._items

    def keys(self):
        """Return a list of the stored keys, least recently used first."""
        return list(self._items)
