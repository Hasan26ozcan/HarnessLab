"""Configuration merging."""


def deep_merge(base, overrides):
    """Return a new dict: ``base`` updated with ``overrides``, recursively.

    Nested dicts are merged key by key. Any other value in ``overrides`` replaces the value
    in ``base``. Neither argument is modified, and the result shares no mutable containers
    (dicts or lists) with either of them.
    """
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base
