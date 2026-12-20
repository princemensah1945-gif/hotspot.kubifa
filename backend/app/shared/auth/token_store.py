"""Refresh-token state: port and Redis adapter.

Redis is the source of truth for *which* refresh tokens are still alive **and
for how long an idle admin may keep the session**:

    rt:admin:{jti} -> "<admin_id>"   (TTL = idle session timeout, 15 min)

The refresh JWT itself is long-lived (it may carry a 14-day `exp`), but the
Redis key is written with the *idle* TTL. Every successful refresh stores the
new `jti` with a full idle TTL, which is the sliding expiration that keeps an
active admin signed in. An admin who walks away for 15 minutes loses the key
and the next refresh is rejected with 401 even though the JWT is still
cryptographically valid.

`consume` is a single atomic GETDEL, so a replayed refresh token can never mint
a second session - the first caller wins and every later call sees `None`.
"""

from __future__ import annotations

from typing import Protocol

from redis import Redis

REFRESH_TOKEN_KEY_PREFIX = "rt:admin:"


def refresh_token_key(jti: str) -> str:
    """Redis key for one refresh-token id."""
    return f"{REFRESH_TOKEN_KEY_PREFIX}{jti}"


class RefreshTokenStore(Protocol):
    """Port: persist, rotate (consume) and revoke refresh tokens."""

    def save(self, *, jti: str, admin_id: int, ttl_seconds: int) -> None: ...

    def consume(self, jti: str) -> int | None:
        """Atomically read-and-delete; returns the owning admin id."""
        ...

    def revoke(self, jti: str) -> None: ...

    def hard_delete(self, jti: str) -> None:
        """Unconditionally remove every trace of an expired/revoked token."""
        ...


class RedisRefreshTokenStore:
    """Adapter backed by Redis (`getdel` requires Redis >= 6.2)."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    def save(self, *, jti: str, admin_id: int, ttl_seconds: int) -> None:
        # `ex` is the *idle* timeout, never the refresh JWT's `exp`.
        self._client.set(
            refresh_token_key(jti),
            str(admin_id),
            ex=max(1, int(ttl_seconds)),
        )

    def consume(self, jti: str) -> int | None:
        raw = self._client.getdel(refresh_token_key(jti))
        if raw is None:
            return None
        try:
            return int(raw)
        except (TypeError, ValueError):
            return None

    def revoke(self, jti: str) -> None:
        self._client.delete(refresh_token_key(jti))

    def hard_delete(self, jti: str) -> None:
        # DEL is idempotent, so an already-expired key is not an error.
        self._client.delete(refresh_token_key(jti))
