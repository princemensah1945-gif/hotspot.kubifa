"""Thin PyJWT wrapper.

Keeps the third-party API in one place so the issuer/verifier adapters only
deal with claims dictionaries and our own exception types.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

import jwt

# Claims every admin token must carry; PyJWT enforces their presence.
REQUIRED_CLAIMS = ("sub", "sub_type", "role", "jti", "iat", "exp")


def utcnow() -> datetime:
    """Timezone-aware UTC clock (injectable for tests)."""
    return datetime.now(timezone.utc)


def encode_claims(*, claims: dict[str, Any], secret: str, algorithm: str) -> str:
    """Sign a claims dictionary into a compact JWT."""
    return jwt.encode(claims, secret, algorithm=algorithm)


def decode_claims(
    *,
    token: str,
    secret: str,
    algorithms: Iterable[str],
    leeway_seconds: int = 0,
    verify_exp: bool = True,
) -> dict[str, Any]:
    """Verify the signature/expiry and return the payload.

    Raises the original `jwt.InvalidTokenError` subclasses so the calling
    adapter can map them onto domain exceptions. `verify_exp=False` is reserved
    for cleanup paths that must read an expired token's `jti` without ever
    accepting it as a session.
    """
    return jwt.decode(
        token,
        secret,
        algorithms=list(algorithms),
        leeway=leeway_seconds,
        options={
            "require": list(REQUIRED_CLAIMS),
            "verify_exp": verify_exp,
        },
    )
