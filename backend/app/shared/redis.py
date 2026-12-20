"""Shared Redis client factory.

Both the login rate limiter and the refresh-token store talk to the same
instance, so the connection pool is created once per process. `decode_responses`
is enabled because every stored value is a small string (admin id, counters).
"""

from __future__ import annotations

from functools import lru_cache

import redis
from redis import Redis

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_redis() -> Redis:
    """Return the process-wide Redis client."""
    settings = get_settings()
    return redis.Redis.from_url(
        settings.redis_url,
        socket_timeout=settings.redis_socket_timeout_seconds,
        socket_connect_timeout=settings.redis_socket_timeout_seconds,
        decode_responses=True,
        health_check_interval=30,
    )
