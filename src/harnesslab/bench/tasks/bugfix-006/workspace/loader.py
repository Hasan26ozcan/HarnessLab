"""Load application settings."""

from config import deep_merge

DEFAULTS = {
    "server": {"host": "localhost", "port": 8000},
    "features": ["search"],
    "debug": False,
}


def load_settings(user_settings=None):
    """Return the defaults overridden by ``user_settings`` (a dict, or None for no overrides).

    ``DEFAULTS`` is never changed, and every call returns independent objects.
    """
    return deep_merge(DEFAULTS, user_settings or {})
