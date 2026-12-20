"""JWT issuance port and its PyJWT adapter.

Every admin token is signed with `JWT_ADMIN_SECRET` and carries the mandatory
claims: `sub`, `sub_type`, `role`, `jti`, `iat`, `exp` (plus `token_type` so an
access token can never be replayed as a refresh token).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Protocol
from uuid import uuid4

from app.shared.auth.utils.jwt import encode_claims, utcnow

ADMIN_SUB_TYPE = "admin"
ADMIN_ROLE = "admin"

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


@dataclass(frozen=True, slots=True)
class TokenPair:
    """A freshly minted access/refresh pair plus the metadata Redis needs."""

    access_token: str
    refresh_token: str
    access_jti: str
    refresh_jti: str
    access_expires_in: int
    refresh_expires_in: int


class TokenIssuer(Protocol):
    """Port: mint a signed admin session."""

    def issue_admin_tokens(self, *, admin_id: int) -> TokenPair: ...


class JwtTokenIssuer:
    """HS256 adapter; swap for RS256 by changing the algorithm and key."""

    def __init__(
        self,
        *,
        secret: str,
        algorithm: str = "HS256",
        access_ttl_seconds: int = 900,
        refresh_ttl_seconds: int = 604800,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        if not secret:
            raise ValueError("JWT_ADMIN_SECRET is not configured.")
        if access_ttl_seconds <= 0 or refresh_ttl_seconds <= access_ttl_seconds:
            raise ValueError(
                "Refresh TTL must be greater than a positive access TTL."
            )
        self._secret = secret
        self._algorithm = algorithm
        self._access_ttl = access_ttl_seconds
        self._refresh_ttl = refresh_ttl_seconds
        self._clock = clock

    def issue_admin_tokens(self, *, admin_id: int) -> TokenPair:
        issued_at = self._clock()
        access_jti = uuid4().hex
        refresh_jti = uuid4().hex
        access_expires_at = issued_at + timedelta(seconds=self._access_ttl)
        refresh_expires_at = issued_at + timedelta(seconds=self._refresh_ttl)

        access_token = encode_claims(
            claims=self._claims(
                admin_id, access_jti, issued_at, access_expires_at, ACCESS_TOKEN_TYPE
            ),
            secret=self._secret,
            algorithm=self._algorithm,
        )
        refresh_token = encode_claims(
            claims=self._claims(
                admin_id,
                refresh_jti,
                issued_at,
                refresh_expires_at,
                REFRESH_TOKEN_TYPE,
            ),
            secret=self._secret,
            algorithm=self._algorithm,
        )

        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            access_jti=access_jti,
            refresh_jti=refresh_jti,
            access_expires_in=self._access_ttl,
            refresh_expires_in=self._refresh_ttl,
        )

    @staticmethod
    def _claims(
        admin_id: int,
        jti: str,
        issued_at: datetime,
        expires_at: datetime,
        token_type: str,
    ) -> dict[str, object]:
        return {
            "sub": str(admin_id),
            "sub_type": ADMIN_SUB_TYPE,
            "role": ADMIN_ROLE,
            "jti": jti,
            "iat": int(issued_at.timestamp()),
            "exp": int(expires_at.timestamp()),
            "token_type": token_type,
        }
