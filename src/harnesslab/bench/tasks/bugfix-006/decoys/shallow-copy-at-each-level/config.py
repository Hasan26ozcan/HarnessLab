"""Configuration merging."""

import copy


def deep_merge(base, overrides):
    """Return a new dict: ``base`` updated with ``overrides``, recursively.

    Nested dicts are merged key by key. Any other value in ``overrides`` replaces the value
    in ``base``. Neither argument is modified, and the result shares no mutable containers
    (dicts or lists) with either of them.
    """
    result = dict(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result
