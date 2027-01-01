"""Stable per-branch public portal identity helpers.

The public portal URL is ``/<branch_slug>/<portal_key>``. The slug is a
human-readable, lowercase, hyphenated rendering of the branch name (``Gomoa``
-> ``gomoa``); the portal key is a 32-character lowercase random token that
makes the URL unguessable so sequential branch ids are never exposed publicly.
"""

from __future__ import annotations

import re
import secrets
import unicodedata

_PORTAL_KEY_RE = re.compile(r"^[a-z0-9]{32}$")
_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_MAX_SLUG_LENGTH = 64


def slugify_branch_name(name: str | None) -> str:
    """Turn a branch name into a URL-safe lowercase slug (e.g. ``Gomoa``)."""
    normalised = unicodedata.normalize("NFKD", str(name or ""))
    ascii_text = normalised.encode("ascii", "ignore").decode("ascii").lower()
    slug = _NON_ALNUM.sub("-", ascii_text).strip("-")
    slug = slug[:_MAX_SLUG_LENGTH].strip("-")
    return slug or "branch"


def generate_portal_key() -> str:
    """Return a cryptographically random 32-character lowercase hex token."""
    return secrets.token_hex(16)


def normalise_branch_slug(value: str | None) -> str:
    """Normalise an incoming URL slug for comparison."""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    return _NON_ALNUM.sub("-", raw).strip("-")[:_MAX_SLUG_LENGTH].strip("-")


def is_valid_branch_slug(value: str | None) -> bool:
    return bool(_SLUG_RE.fullmatch(str(value or "")))


def is_valid_portal_key(value: str | None) -> bool:
    return bool(_PORTAL_KEY_RE.fullmatch(str(value or "")))


def branch_portal_path(branch_slug: str | None, portal_key: str | None) -> str:
    """Return the relative public portal path for a branch."""
    slug = normalise_branch_slug(branch_slug)
    key = str(portal_key or "").strip().lower()
    if not slug or not key:
        return "/"
    return f"/{slug}/{key}"
