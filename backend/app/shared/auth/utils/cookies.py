"""HttpOnly cookie helpers for the admin session.

Cookie names are part of the API contract:
    admin_at - short-lived access token
    admin_rt - long-lived refresh token (scoped to the admin auth routes)
"""

from __future__ import annotations

from typing import Literal

from fastapi import Response

from app.core.config import get_settings

ADMIN_ACCESS_COOKIE = "admin_at"
ADMIN_REFRESH_COOKIE = "admin_rt"

SameSite = Literal["lax", "strict", "none"]


def admin_refresh_cookie_path() -> str:
    """Scope of the refresh cookie, derived from the configured API prefix."""
    return get_settings().admin_auth_prefix


def set_admin_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
    access_max_age: int,
    refresh_max_age: int,
    secure: bool,
    samesite: SameSite = "lax",
) -> None:
    """Attach both HttpOnly session cookies to a response."""
    response.set_cookie(
        key=ADMIN_ACCESS_COOKIE,
        value=access_token,
        max_age=access_max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
    )
    response.set_cookie(
        key=ADMIN_REFRESH_COOKIE,
        value=refresh_token,
        max_age=refresh_max_age,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path=admin_refresh_cookie_path(),
    )


def clear_admin_cookies(
    response: Response, *, secure: bool, samesite: SameSite = "lax"
) -> None:
    """Remove both session cookies (paths must match `set_admin_cookies`)."""
    response.delete_cookie(
        ADMIN_ACCESS_COOKIE,
        path="/",
        httponly=True,
        secure=secure,
        samesite=samesite,
    )
    response.delete_cookie(
        ADMIN_REFRESH_COOKIE,
        path=admin_refresh_cookie_path(),
        httponly=True,
        secure=secure,
        samesite=samesite,
    )
