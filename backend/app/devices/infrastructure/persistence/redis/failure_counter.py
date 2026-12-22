"""Redis adapter for `DeviceFailureCounter`.

The key is separate from the old alerts-specific counter so the health check
owns one authoritative failure streak. The TTL means a stale streak cannot
trigger an alert forever if the health task stops running.
"""

from __future__ import annotations

from redis import Redis

from app.shared.redis import get_redis

_DEFAULT_KEY_PREFIX = "devices:health-failures"


class RedisDeviceFailureCounter:
    def __init__(
        self,
        client: Redis | None = None,
        *,
        key_prefix: str = _DEFAULT_KEY_PREFIX,
    ) -> None:
        self._redis = client or get_redis()
        self._key_prefix = key_prefix

    def _key(self, device_id: int) -> str:
        return f"{self._key_prefix}:{int(device_id)}"

    def increment(self, device_id: int, ttl_seconds: int) -> int:
        key = self._key(device_id)
        failures = int(self._redis.incr(key))
        self._redis.expire(key, max(1, int(ttl_seconds)))
        return failures

    def reset(self, device_id: int) -> None:
        self._redis.delete(self._key(device_id))
