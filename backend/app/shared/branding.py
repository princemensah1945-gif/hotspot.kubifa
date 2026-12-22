"""Runtime-configurable hotspot branding.

The brand name comes from the `HOTSPOT_BRAND_NAME` environment variable so
hotspot templates can be rebranded without editing HTML or rebuilding code.
"""

from __future__ import annotations

import os
from html import escape

DEFAULT_BRAND_NAME = "Kubifa Hotspot"


def get_brand_name() -> str:
    """Return the configured brand name, falling back to Kubifa Hotspot."""
    value = (os.getenv("HOTSPOT_BRAND_NAME") or "").strip()
    if value:
        return value
    try:
        from app.core.config import get_settings

        configured = (get_settings().hotspot_brand_name or "").strip()
    except Exception:  # pragma: no cover - keeps pure-domain imports usable
        configured = ""
    return configured or DEFAULT_BRAND_NAME


def brand_name_html() -> str:
    """Return the brand name escaped for safe HTML substitution."""
    return escape(get_brand_name())
