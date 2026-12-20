"""JWT verification port and adapter.

The verifier is the single gate that decides whether a token belongs to this
bounded context: a valid signature is not enough, `sub_type` must be "admin"
and `role` must be "admin". Customer/other-context tokens are rejected here.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal, Protocol

import jwt

from app.shared.auth.exceptions import InvalidToken, TokenExpired, TokenTypeMismatch
from app.shared.auth.token_issuer import (
    ACCESS_TOKEN_TYPE,
    ADMIN_ROLE,
    ADMIN_SUB_TYPE,
    REFRESH_TOKEN_TYPE,
)
from app.shared.auth.utils.jwt import decode_claims

TokenType = Literal["access", "refresh"]


@dataclass(frozen=True, slots=True)
class TokenClaims:
    """Verified, typed view over an admin JWT payload."""

    subject_id: int
    jti: str
    token_type: str
    issued_at: datetime
    expires_at: datetime


class TokenVerifier(Protocol):
    """Port: validate a bearer token and return its claims."""

    def verify_access_token(self, token: str) -> TokenClaims: ...

    def verify_refresh_token(self, token: str) -> TokenClaims: ...

    def peek_refresh_jti(self, token: str) -> str | None:
        """Read the `jti` of a *signature-valid* refresh token, even expired.

        Used only to hard-delete Redis state for a token that can no longer be
        used; it never authorises a session.
        """
        ...


class JwtTokenVerifier:
    """PyJWT adapter enforcing signature, expiry, audience and token type."""

    def __init__(
        self,
        *,
        secret: str,
        algorithm: str = "HS256",
        leeway_seconds: int = 5,
    ) -> None:
        if not secret:
            raise ValueError("JWT_ADMIN_SECRET is not configured.")
        self._secret = secret
        self._algorithm = algorithm
        self._leeway = leeway_seconds

    def verify_access_token(self, token: str) -> TokenClaims:
        return self._verify(token, ACCESS_TOKEN_TYPE)

    def verify_refresh_token(self, token: str) -> TokenClaims:
        return self._verify(token, REFRESH_TOKEN_TYPE)

    def peek_refresh_jti(self, token: str) -> str | None:
        """Return the `jti` of an expired-but-signed refresh token.

        `exp` is intentionally *not* checked: the caller only wants to purge
        the matching Redis key, never to accept the token.
        """
        try:
            payload = decode_claims(
                token=token,
                secret=self._secret,
                algorithms=[self._algorithm],
                # PyJWT verifies `exp` by default; disable it for cleanup only.
                verify_exp=False,
            )
        except jwt.InvalidTokenError:
            return None

        if payload.get("token_type") != REFRESH_TOKEN_TYPE:
            return None
        jti = payload.get("jti")
        return str(jti) if jti else None

    def _verify(self, token: str, expected_type: TokenType) -> TokenClaims:
        try:
            payload = decode_claims(
                token=token,
                secret=self._secret,
                algorithms=[self._algorithm],
                leeway_seconds=self._leeway,
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenExpired() from exc
        except jwt.InvalidTokenError as exc:
            raise InvalidToken() from exc

        if (
            payload.get("sub_type") != ADMIN_SUB_TYPE
            or payload.get("role") != ADMIN_ROLE
        ):
            raise InvalidToken("Token was not issued for an administrator.")

        if payload.get("token_type") != expected_type:
            raise TokenTypeMismatch()

        try:
            subject_id = int(payload["sub"])
            issued_at = int(payload["iat"])
            expires_at = int(payload["exp"])
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidToken("Token claims are malformed.") from exc

        return TokenClaims(
            subject_id=subject_id,
            jti=str(payload["jti"]),
            token_type=expected_type,
            issued_at=datetime.fromtimestamp(issued_at, tz=timezone.utc),
            expires_at=datetime.fromtimestamp(expires_at, tz=timezone.utc),
        )
