"""Compressed tower background embedded into generated hotspot pages.

The router only serves the HTML pages we upload; it does not host the portal's
static images. Referencing `/tower_b.jpg` therefore left the login/status pages
black until (or unless) a separate image request succeeded. The bytes are
instead inlined as a small ``data:image/jpeg;base64,...`` URI so the page paints
immediately, including before the customer has working internet access.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path

_ASSET_PATH = (
    Path(__file__).resolve().parents[1]
    / "templates"
    / "hotspot"
    / "assets"
    / "tower_b.jpg"
)


@lru_cache(maxsize=1)
def background_image_data_uri() -> str:
    try:
        payload = _ASSET_PATH.read_bytes()
    except OSError:
        return ""
    if not payload:
        return ""
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"
