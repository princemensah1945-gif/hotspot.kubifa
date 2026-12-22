"""Admin authentication business logic.

Framework-free: this module knows about SQLAlchemy sessions and the shared auth
ports, but nothing about FastAPI, cookies or HTTP status codes (errors carry a
status only through the shared `AppError` contract).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.admin.models import AdminUser
from app.shared.auth.exceptions import (
    AuthError,
    InvalidToken,
    TokenExpired,
    TokenRevoked,
)
from app.shared.auth.password_hasher import PasswordHasher
from app.shared.auth.token_issuer import TokenIssuer, TokenPair
from app.shared.auth.token_store import RefreshTokenStore
from app.shared.auth.token_verifier import TokenVerifier
from app.shared.exceptions import AppError


# ------------------------------------------------------------------ errors ---
class InvalidIdentifier(AppError):
    code = "invalid_identifier"
    http_status = 400
    default_message = "Identifier must be a valid email address or phone number."


class InvalidCredentials(AppError):
    code = "invalid_credentials"
    http_status = 401
    default_message = "Identifier or password is incorrect."


class AdminDisabled(AppError):
    code = "admin_disabled"
    http_status = 403
    default_message = "This administrator account is disabled."


# ------------------------------------------------------------ identifier ----
IdentifierKind = Literal["email", "phone"]

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")
_PHONE_NOISE = re.compile(r"[\s\-()./]")


@dataclass(frozen=True, slots=True)
class NormalisedIdentifier:
    """Canonical login identifier plus the column it must be looked up in."""

    value: str
    kind: IdentifierKind


def normalise_identifier(raw: str) -> NormalisedIdentifier:
    """Normalise once, before both the lookup and the rate-limit keying.

    `ADMIN@hotspot.kubifa.local ` and `admin@hotspot.kubifa.local` therefore share one lookup path
    *and* one rate-limit bucket.
    """
    text = (raw or "").strip()
    if not text:
        raise InvalidIdentifier()

    if "@" in text:
        value = text.lower()
        if not _EMAIL_PATTERN.match(value):
            raise InvalidIdentifier()
        return NormalisedIdentifier(value=value, kind="email")

    phone = _PHONE_NOISE.sub("", text)
    if phone.startswith("00"):
        phone = "+" + phone[2:]
    if not _PHONE_PATTERN.match(phone):
        raise InvalidIdentifier()
    return NormalisedIdentifier(value=phone, kind="phone")


# --------------------------------------------------------------- service ----
class AdminAuthService:
    """Use cases: login, refresh (rotate), logout (revoke), profile."""

    def __init__(
        self,
        *,
        session: Session,
        password_hasher: PasswordHasher,
        token_issuer: TokenIssuer,
        token_verifier: TokenVerifier,
        refresh_tokens: RefreshTokenStore,
        refresh_idle_ttl_seconds: int = 900,
    ) -> None:
        self._session = session
        self._password_hasher = password_hasher
        self._token_issuer = token_issuer
        self._token_verifier = token_verifier
        self._refresh_tokens = refresh_tokens
        # Sliding idle timeout enforced by Redis, independent of the refresh
        # JWT's (much longer) `exp` claim.
        self._refresh_idle_ttl = refresh_idle_ttl_seconds

    # ------------------------------------------------------------- login ----
    def login(self, *, identifier: str, password: str) -> TokenPair:
        """Verify credentials and mint a session.

        An unknown identifier still burns one Argon2 verification, so timing
        cannot be used to enumerate administrators.
        """
        normalised = normalise_identifier(identifier)
        admin = self._find_by_identifier(normalised)

        if admin is None:
            self._password_hasher.verify_dummy(password)
            raise InvalidCredentials()

        if not self._password_hasher.verify(password, admin.password_hash):
            raise InvalidCredentials()

        self._ensure_active(admin)
        return self._issue_session(admin.id)

    # ----------------------------------------------------------- refresh ----
    def refresh(self, *, refresh_token: str) -> TokenPair:
        """Rotate a refresh token exactly once (GETDEL semantics).

        Rotation doubles as the idle-TTL reset: the new `jti` is stored with a
        fresh full idle window, so an active admin never times out while an
        idle one loses the Redis key and gets ``401`` even though the JWT
        itself is still within its 14-day ``exp``.
        """
        try:
            claims = self._token_verifier.verify_refresh_token(refresh_token)
        except TokenExpired:
            # JWT is past `exp`: hard-delete any surviving Redis state so the
            # token can never be resurrected, then surface the 401.
            self._hard_delete(refresh_token)
            raise

        stored_admin_id = self._refresh_tokens.consume(claims.jti)
        if stored_admin_id is None or stored_admin_id != claims.subject_id:
            # The Redis key has expired (idle timeout) or was already used.
            raise TokenRevoked()

        admin = self._session.get(AdminUser, stored_admin_id)
        if admin is None:
            raise TokenRevoked()

        self._ensure_active(admin)
        return self._issue_session(admin.id)

    # ------------------------------------------------------------ logout ----
    def logout(self, *, refresh_token: str | None) -> None:
        """Revoke the refresh token; never fails for missing/expired tokens."""
        if not refresh_token:
            return
        try:
            claims = self._token_verifier.verify_refresh_token(refresh_token)
        except TokenExpired:
            # Expired JWTs are hard-deleted rather than merely ignored.
            self._hard_delete(refresh_token)
            return
        except AuthError:
            return
        self._refresh_tokens.revoke(claims.jti)

    # ----------------------------------------------------------- profile ----
    def get_profile(self, admin_id: int) -> AdminUser:
        admin = self._session.get(AdminUser, admin_id)
        if admin is None:
            raise InvalidToken("Account no longer exists.")
        return admin

    # ----------------------------------------------------------- internal ---
    def _find_by_identifier(
        self, identifier: NormalisedIdentifier
    ) -> AdminUser | None:
        column = (
            AdminUser.email if identifier.kind == "email" else AdminUser.phone
        )
        return self._session.execute(
            select(AdminUser).where(column == identifier.value)
        ).scalar_one_or_none()

    @staticmethod
    def _ensure_active(admin: AdminUser) -> None:
        if not admin.is_active:
            raise AdminDisabled()

    def _issue_session(self, admin_id: int) -> TokenPair:
        pair = self._token_issuer.issue_admin_tokens(admin_id=admin_id)
        # NOTE: `refresh_expires_in` is the JWT `exp`, not the session
        # lifetime. Redis must expire the key after the *idle* timeout so an
        # abandoned session dies in 15 minutes.
        self._refresh_tokens.save(
            jti=pair.refresh_jti,
            admin_id=admin_id,
            ttl_seconds=self._refresh_idle_ttl,
        )
        return pair

    def _hard_delete(self, refresh_token: str) -> None:
        """Delete the Redis key behind an expired/invalid refresh JWT."""
        jti = self._token_verifier.peek_refresh_jti(refresh_token)
        if jti:
            self._refresh_tokens.hard_delete(jti)
