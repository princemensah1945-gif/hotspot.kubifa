"""Redis-backed sliding-window rate limiter (port + adapter).

A single Lua script prunes, counts and records the hit for **all** supplied keys
in one atomic step. Checking the identifier key and the IP key together means
an attacker cannot race two parallel login requests past the limit.

Failure policy: if Redis is unreachable the limiter fails **open** (logs a
warning and allows the request) so an infrastructure hiccup cannot lock every
administrator out. `/health` still reports Redis as down.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Protocol, Sequence
from uuid import uuid4

import redis

from app.shared.exceptions import AppError

logger = logging.getLogger(__name__)

# Key shapes are part of the security contract - do not rename them.
ADMIN_LOGIN_IDENTIFIER_KEY = "rl:admin:login:{identifier}"
ADMIN_LOGIN_IP_KEY = "rl:admin:login:{ip}"
PUBLIC_PURCHASE_IP_KEY = "rl:public:purchase:{ip}"
PUBLIC_REDEEM_IP_KEY = "rl:public:redeem:{ip}"


def admin_login_identifier_key(identifier: str) -> str:
    """Rate-limit key for one login identifier (already normalised)."""
    return ADMIN_LOGIN_IDENTIFIER_KEY.format(identifier=identifier)


def admin_login_ip_key(ip: str) -> str:
    """Rate-limit key for one client IP address."""
    return ADMIN_LOGIN_IP_KEY.format(ip=ip)


def public_purchase_ip_key(ip: str) -> str:
    """Rate-limit key for public checkout creation from one IP."""
    return PUBLIC_PURCHASE_IP_KEY.format(ip=ip)


def public_redeem_ip_key(ip: str) -> str:
    """Rate-limit key for public manual voucher redemption from one IP."""
    return PUBLIC_REDEEM_IP_KEY.format(ip=ip)


@dataclass(frozen=True, slots=True)
class RateLimitPolicy:
    """Maximum number of events allowed inside a rolling window."""

    limit: int
    window_seconds: int


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    """Outcome of one `consume` call."""

    allowed: bool
    remaining: int
    retry_after: int


class RateLimitExceeded(AppError):
    """Raised when a policy is exhausted; carries a `Retry-After` header.

    `cooldown_seconds` is the longer, client-facing lock (e.g. the public
    voucher portal disables Activate for 5 minutes) while `Retry-After` stays
    the honest server-side wait until the sliding window frees a slot.
    """

    code = "rate_limited"
    http_status = 429
    default_message = "Too many login attempts. Please try again later."

    def __init__(
        self,
        *,
        retry_after: int,
        message: str | None = None,
        cooldown_seconds: int | None = None,
    ) -> None:
        seconds = max(1, int(retry_after))
        extra: dict[str, object] = {"retry_after": seconds}
        if cooldown_seconds is not None:
            extra["cooldown_seconds"] = max(1, int(cooldown_seconds))
        super().__init__(
            message=message,
            headers={"Retry-After": str(seconds)},
            extra=extra,
        )


class RateLimiter(Protocol):
    """Port: count one event against every key under a single policy."""

    def consume(
        self, keys: Sequence[str], *, policy: RateLimitPolicy
    ) -> RateLimitResult: ...

    def reset(self, keys: Sequence[str]) -> None: ...


# KEYS = every key to check/record, ARGV = now, window, limit, unique member.
_SLIDING_WINDOW_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
local blocked_for = 0

for index = 1, #KEYS do
  local key = KEYS[index]
  redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
  local count = redis.call('ZCARD', key)
  if count >= limit then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_after = window
    if oldest[2] ~= nil then
      retry_after = math.ceil(window - (now - tonumber(oldest[2])))
    end
    if retry_after < 1 then retry_after = 1 end
    if retry_after > blocked_for then blocked_for = retry_after end
  end
end

if blocked_for > 0 then
  return {0, 0, blocked_for}
end

local remaining = limit
for index = 1, #KEYS do
  local key = KEYS[index]
  redis.call('ZADD', key, now, member .. ':' .. index)
  redis.call('PEXPIRE', key, window * 1000)
  local key_remaining = limit - redis.call('ZCARD', key)
  if key_remaining < 0 then key_remaining = 0 end
  if key_remaining < remaining then remaining = key_remaining end
end

return {1, remaining, 0}
"""


class RedisRateLimiter:
    """Adapter: atomic multi-key sliding window implemented in Lua."""

    def __init__(self, client: redis.Redis) -> None:
        self._client = client
        self._script = client.register_script(_SLIDING_WINDOW_SCRIPT)

    def consume(
        self, keys: Sequence[str], *, policy: RateLimitPolicy
    ) -> RateLimitResult:
        if policy.limit <= 0 or policy.window_seconds <= 0:
            raise ValueError("Rate limit policy must be positive.")

        now = time.time()
        unique_member = f"{now:.6f}:{uuid4().hex}"
        try:
            allowed, remaining, retry_after = self._script(
                keys=list(keys),
                args=[f"{now:.6f}", policy.window_seconds, policy.limit, unique_member],
            )
        except redis.RedisError:
            logger.warning("Rate limiter unavailable - failing open", exc_info=True)
            return RateLimitResult(
                allowed=True, remaining=policy.limit, retry_after=0
            )

        return RateLimitResult(
            allowed=bool(int(allowed)),
            remaining=int(remaining),
            retry_after=int(retry_after),
        )

    def reset(self, keys: Sequence[str]) -> None:
        if keys:
            self._client.delete(*keys)
