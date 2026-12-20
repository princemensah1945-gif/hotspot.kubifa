"""Admin authentication routes, mounted under `/api/v1`:

    POST /api/v1/auth/login
    POST /api/v1/auth/refresh
    POST /api/v1/auth/logout
    GET  /api/v1/auth/me
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.admin.controller import (
    cookie_policy,
    enforce_login_rate_limit,
    get_admin_auth_service,
    get_current_admin,
)
from app.admin.models import AdminUser
from app.admin.schemas import (
    AdminProfile,
    LoginRequest,
    RefreshRequest,
    TokenResponse,
)
from app.admin.service import AdminAuthService
from app.shared.auth.exceptions import AuthError, InvalidToken
from app.shared.auth.utils.cookies import (
    ADMIN_REFRESH_COOKIE,
    clear_admin_cookies,
    set_admin_cookies,
)

router = APIRouter(prefix="/auth", tags=["admin-auth"])

_NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(enforce_login_rate_limit)],
    summary="Authenticate an administrator",
    responses={429: {"description": "Too many attempts - see Retry-After"}},
)
def login(
    payload: LoginRequest,
    response: Response,
    service: AdminAuthService = Depends(get_admin_auth_service),
) -> TokenResponse:
    """Returns the token pair *and* sets the HttpOnly session cookies."""
    pair = service.login(identifier=payload.identifier, password=payload.password)

    secure, samesite = cookie_policy()
    set_admin_cookies(
        response,
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        access_max_age=pair.access_expires_in,
        refresh_max_age=pair.refresh_expires_in,
        secure=secure,
        samesite=samesite,
    )
    response.headers.update(_NO_STORE)
    return TokenResponse.from_pair(pair)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate the refresh token and mint a new access token",
)
def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    service: AdminAuthService = Depends(get_admin_auth_service),
) -> TokenResponse:
    """The presented refresh token is consumed atomically (single use)."""
    secure, samesite = cookie_policy()
    token = (payload.refresh_token if payload else None) or request.cookies.get(
        ADMIN_REFRESH_COOKIE
    )
    if not token:
        clear_admin_cookies(response, secure=secure, samesite=samesite)
        raise InvalidToken("Missing refresh token.")

    try:
        pair = service.refresh(refresh_token=token)
    except AuthError:
        # A rejected refresh token must not linger in the browser.
        clear_admin_cookies(response, secure=secure, samesite=samesite)
        raise

    set_admin_cookies(
        response,
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        access_max_age=pair.access_expires_in,
        refresh_max_age=pair.refresh_expires_in,
        secure=secure,
        samesite=samesite,
    )
    response.headers.update(_NO_STORE)
    return TokenResponse.from_pair(pair)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the refresh token and clear the session cookies",
)
def logout(
    request: Request,
    payload: RefreshRequest | None = None,
    service: AdminAuthService = Depends(get_admin_auth_service),
) -> Response:
    """Idempotent: cookies are cleared even when the token is already dead."""
    token = (payload.refresh_token if payload else None) or request.cookies.get(
        ADMIN_REFRESH_COOKIE
    )
    service.logout(refresh_token=token)

    secure, samesite = cookie_policy()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_admin_cookies(response, secure=secure, samesite=samesite)
    return response


@router.get(
    "/me",
    response_model=AdminProfile,
    summary="Profile of the authenticated administrator",
)
def me(
    admin: AdminUser = Depends(get_current_admin),
    service: AdminAuthService = Depends(get_admin_auth_service),
) -> AdminProfile:
    profile = service.get_profile(admin.id)
    return AdminProfile.model_validate(profile)
