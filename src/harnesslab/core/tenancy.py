"""Tenant identity and per-tenant filesystem layout.

A tenant is the owner of runs, workspaces, traces and results. Every path a tenant can touch
is derived from its id by ``tenant_dir``, which refuses ids that could escape the base
directory. See docs/B2B.md.
"""

from __future__ import annotations

import re
from pathlib import Path

DEFAULT_TENANT = "default"
_TENANT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")


def validate_tenant_id(value: str) -> str:
    """Return ``value`` if it is a valid tenant id, otherwise raise ``ValueError``."""
    if not isinstance(value, str) or not _TENANT_ID.match(value):
        raise ValueError(
            f"invalid tenant id: {value!r} (use 1-63 chars: lowercase letters, digits, - and _)"
        )
    return value


def tenant_dir(base: Path, tenant_id: str) -> Path:
    """Return ``<base>/tenants/<tenant_id>``, guaranteed to stay inside ``base``."""
    tenant_id = validate_tenant_id(tenant_id)
    root = Path(base).resolve()
    path = (root / "tenants" / tenant_id).resolve()
    if not path.is_relative_to(root / "tenants"):
        raise ValueError(f"tenant path escapes base directory: {tenant_id!r}")
    return path
