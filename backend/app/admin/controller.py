"""HTTP wiring for the admin routes: sessions, adapters, guards, rate limit.

This is the only module in `app.admin` that knows about FastAPI, Redis clients
and cookies; `service.py` stays transport-agnostic.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.admin.models import AdminUser
from app.admin.schemas import LoginRequest
from app.admin.service import (
    AdminAuthService,
    AdminDisabled,
    InvalidIdentifier,
    normalise_identifier,
)
from app.core.config import get_settings
from app.shared.auth.exceptions import InvalidToken
from app.shared.auth.password_hasher import Argon2PasswordHasher, PasswordHasher
from app.shared.auth.token_issuer import JwtTokenIssuer, TokenIssuer
from app.shared.auth.token_store import RedisRefreshTokenStore, RefreshTokenStore
from app.shared.auth.token_verifier import JwtTokenVerifier, TokenVerifier
from app.shared.auth.utils.cookies import ADMIN_ACCESS_COOKIE
from app.shared.persistence.dependencies import get_db
from app.shared.rate_limiter import (
    RateLimiter,
    RateLimitExceeded,
    RateLimitPolicy,
    RedisRateLimiter,
    admin_login_identifier_key,
    admin_login_ip_key,
)
from app.shared.redis import get_redis

SameSite = Literal["lax", "strict", "none"]


# --------------------------------------------------------------- database ---
# `get_db` is imported from shared.persistence.dependencies and re-exported
# here so existing `from app.admin.controller import get_db` imports keep
# working while every context shares one Session per request.


# ------------------------------------------------------------------ ports ---
@lru_cache(maxsize=1)
def get_password_hasher() -> PasswordHasher:
    return Argon2PasswordHasher()


@lru_cache(maxsize=1)
def get_token_issuer() -> TokenIssuer:
    settings = get_settings()
    return JwtTokenIssuer(
        secret=settings.jwt_admin_secret,
        algorithm=settings.jwt_admin_algorithm,
        access_ttl_seconds=settings.jwt_admin_access_ttl_seconds,
        refresh_ttl_seconds=settings.jwt_admin_refresh_ttl_seconds,
    )


@lru_cache(maxsize=1)
def get_token_verifier() -> TokenVerifier:
    settings = get_settings()
    return JwtTokenVerifier(
        secret=settings.jwt_admin_secret,
        algorithm=settings.jwt_admin_algorithm,
        leeway_seconds=settings.jwt_admin_leeway_seconds,
    )


@lru_cache(maxsize=1)
def get_refresh_token_store() -> RefreshTokenStore:
    return RedisRefreshTokenStore(get_redis())


@lru_cache(maxsize=1)
def get_rate_limiter() -> RateLimiter:
    return RedisRateLimiter(get_redis())


def get_admin_auth_service(
    session: Session = Depends(get_db),
    password_hasher: PasswordHasher = Depends(get_password_hasher),
    token_issuer: TokenIssuer = Depends(get_token_issuer),
    token_verifier: TokenVerifier = Depends(get_token_verifier),
    refresh_tokens: RefreshTokenStore = Depends(get_refresh_token_store),
) -> AdminAuthService:
    return AdminAuthService(
        session=session,
        password_hasher=password_hasher,
        token_issuer=token_issuer,
        token_verifier=token_verifier,
        refresh_tokens=refresh_tokens,
        refresh_idle_ttl_seconds=(
            get_settings().jwt_admin_session_idle_ttl_seconds
        ),
    )


# ------------------------------------------------------------- auth guard ---
def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _bearer_token(request: Request) -> str | None:
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() == "bearer" and value.strip():
        return value.strip()
    return None


def get_current_admin(
    request: Request,
    token_verifier: TokenVerifier = Depends(get_token_verifier),
    session: Session = Depends(get_db),
) -> AdminUser:
    """Resolve the caller from the access cookie or `Authorization: Bearer`."""
    token = request.cookies.get(ADMIN_ACCESS_COOKIE) or _bearer_token(request)
    if not token:
        raise InvalidToken("Missing access token.")

    claims = token_verifier.verify_access_token(token)
    admin = session.get(AdminUser, claims.subject_id)
    if admin is None:
        raise InvalidToken("Account no longer exists.")
    if not admin.is_active:
        raise AdminDisabled()
    return admin


# ------------------------------------------------------------ rate limit ---
def _rate_limit_identifier(raw: str) -> str:
    """Same canonical form the service uses, so case cannot bypass the limit."""
    try:
        return normalise_identifier(raw).value
    except InvalidIdentifier:
        return raw.strip().lower()


def enforce_login_rate_limit(
    request: Request,
    payload: LoginRequest,
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> None:
    """5 attempts / 5 minutes per identifier *and* per IP on POST /auth/login.

    Raises `RateLimitExceeded` (429 + `Retry-After`) as soon as either bucket
    is full, before any password verification happens.
    """
    settings = get_settings()
    if not settings.login_rate_limit_enabled:
        return

    keys = (
        admin_login_identifier_key(_rate_limit_identifier(payload.identifier)),
        admin_login_ip_key(_client_ip(request)),
    )
    result = limiter.consume(
        keys,
        policy=RateLimitPolicy(
            limit=settings.login_rate_limit_attempts,
            window_seconds=settings.login_rate_limit_window_seconds,
        ),
    )
    if not result.allowed:
        raise RateLimitExceeded(retry_after=result.retry_after)


# --------------------------------------------------------------- cookies ---
def cookie_policy() -> tuple[bool, SameSite]:
    """Resolve `(secure, samesite)`; secure is implied in production."""
    settings = get_settings()
    return settings.resolved_cookie_secure, settings.admin_cookie_samesite
