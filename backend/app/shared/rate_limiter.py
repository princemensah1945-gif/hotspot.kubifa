"""Redis-backed sliding-window rate limiter (port + adapter).

A single Lua script prunes, counts and records the hit for **all** supplied keys
in one atomic step. Checking the identifier key and the IP key together means
an attacker cannot race two parallel login requests past the limit.

Failure policy: if Redis is unreachable the limiter fails **open** (logs a
warning and allows the request) so an infrastructure hiccup cannot lock every
administrator out. Callers that must not lose brute-force protection (the
public voucher redeem endpoint) pass `fail_closed=True` and receive a
`degraded` result instead. `/health` still reports Redis as down.
"""

from __future__ import annotations

import ipaddress
import logging
import time
from collections.abc import Mapping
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
PUBLIC_SESSION_IP_KEY = "rl:public:session:{ip}"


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


def public_session_ip_key(ip: str) -> str:
    """Rate-limit key for public session reads/logouts from one IP."""
    return PUBLIC_SESSION_IP_KEY.format(ip=ip)


def public_purchase_mac_key(mac: str) -> str:
    return f"rl:public:purchase:mac:{mac.upper()}"


def public_purchase_phone_key(phone: str) -> str:
    return f"rl:public:purchase:phone:{phone}"


def public_redeem_mac_key(mac: str) -> str:
    return f"rl:public:redeem:mac:{mac.upper()}"


def public_switch_ip_key(ip: str) -> str:
    """Rate-limit key for public voucher device switching from one IP."""
    return f"rl:public:switch:ip:{ip}"


def public_switch_mac_key(mac: str) -> str:
    return f"rl:public:switch:mac:{mac.upper()}"


def public_switch_voucher_key(code: str) -> str:
    normalised = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
    return f"rl:public:switch:voucher:{normalised or 'empty'}"


def public_session_identity_key(identity: str) -> str:
    return f"rl:public:session:identity:{identity}"


def public_session_lookup_key(code: str) -> str:
    normalised = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
    return f"rl:public:session:lookup:{normalised or 'empty'}"


def _header_value(headers: Mapping[str, str], name: str) -> str | None:
    target = name.lower()
    for key, value in headers.items():
        if str(key).lower() == target:
            return str(value)
    return None


def _valid_ip(value: str | None) -> str | None:
    candidate = (value or "").strip()
    if not candidate:
        return None
    try:
        addr = ipaddress.ip_address(candidate)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(addr)


def _is_trusted_proxy(peer_ip: str, trusted_proxies: Sequence[str]) -> bool:
    try:
        peer = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    if isinstance(peer, ipaddress.IPv6Address) and peer.ipv4_mapped:
        peer = peer.ipv4_mapped
    for entry in trusted_proxies:
        try:
            if peer in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def resolve_client_ip(
    peer_ip: str | None,
    headers: Mapping[str, str],
    trusted_proxies: Sequence[str],
) -> str:
    """Resolve the real client IP, trusting forwarding headers only from proxies."""
    peer = _valid_ip(peer_ip) or (peer_ip or "unknown")
    if peer == "unknown" or not _is_trusted_proxy(peer, trusted_proxies):
        return peer

    # Cloudflare always sets CF-Connecting-IP to the real visitor address, and
    # it is the ONLY reliable source behind its proxy: the X-Forwarded-For the
    # origin sees can contain a Cloudflare edge address instead of the client
    # (which made the portal token's IP differ from the redeem request's IP and
    # produced "Portal context does not match this client"). Prefer it whenever
    # the peer itself is a trusted proxy (Cloudflare range / Traefik).
    cf_ip = _valid_ip(_header_value(headers, "cf-connecting-ip"))
    if cf_ip and not _is_trusted_proxy(cf_ip, trusted_proxies):
        return cf_ip

    forwarded = _header_value(headers, "x-forwarded-for")
    if forwarded:
        chain = [
            candidate
            for entry in forwarded.split(",")
            if (candidate := _valid_ip(entry)) is not None
        ]
        # Walk right-to-left so spoofed left-most XFF values are ignored.
        for candidate in reversed(chain):
            if not _is_trusted_proxy(candidate, trusted_proxies):
                return candidate
        if chain:
            return chain[0]

    real_ip = _valid_ip(_header_value(headers, "x-real-ip"))
    if real_ip:
        return real_ip
    return peer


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
    #: True when Redis was unreachable and the decision was a fallback.
    degraded: bool = False


class RateLimiterUnavailable(AppError):
    """Redis is down and this endpoint must fail closed instead of open."""

    code = "rate_limiter_unavailable"
    http_status = 503
    default_message = (
        "Activation is temporarily unavailable. Please try again shortly."
    )

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message, headers={"Retry-After": "30"})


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
        self,
        keys: Sequence[str],
        *,
        policy: RateLimitPolicy,
        fail_closed: bool = False,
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
        self,
        keys: Sequence[str],
        *,
        policy: RateLimitPolicy,
        fail_closed: bool = False,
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
            if fail_closed:
                logger.error("Rate limiter unavailable - failing closed", exc_info=True)
                return RateLimitResult(
                    allowed=False,
                    remaining=0,
                    retry_after=max(1, int(policy.window_seconds)),
                    degraded=True,
                )
            logger.warning("Rate limiter unavailable - failing open", exc_info=True)
            return RateLimitResult(
                allowed=True,
                remaining=policy.limit,
                retry_after=0,
                degraded=True,
            )

        return RateLimitResult(
            allowed=bool(int(allowed)),
            remaining=int(remaining),
            retry_after=int(retry_after),
        )

    def reset(self, keys: Sequence[str]) -> None:
        if keys:
            self._client.delete(*keys)
