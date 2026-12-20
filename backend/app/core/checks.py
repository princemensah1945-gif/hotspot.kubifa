"""Dependency probes used by the /health endpoint.

Each probe returns ``{"ok": bool, "detail": str, "latency_ms": int}`` and never
raises - a health check must always produce an answer.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import redis

from app.celery.celery import celery
from app.core.config import get_settings
from app.core.db import probe_database


def _timed(probe: Callable[[], str]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        detail = probe()
        ok = True
    except Exception as exc: 
        detail = f"{type(exc).__name__}: {exc}"[:300]
        ok = False
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return {"ok": ok, "detail": detail, "latency_ms": elapsed_ms}


def check_database() -> dict[str, Any]:
    """SELECT 1 round-trip against the shared MySQL instance."""
    return _timed(probe_database)


def check_redis() -> dict[str, Any]:
    """PING against the Redis instance used for cache/session state."""
    settings = get_settings()

    def probe() -> str:
        client = redis.Redis.from_url(
            settings.redis_url,
            socket_timeout=settings.redis_socket_timeout_seconds,
            socket_connect_timeout=settings.redis_socket_timeout_seconds,
        )
        try:
            client.ping()
            return "PONG"
        finally:
            client.close()

    return _timed(probe)


def check_broker() -> dict[str, Any]:
    """Open (and immediately close) one broker connection via kombu."""

    def probe() -> str:
        with celery.connection_for_read() as connection:
            connection.ensure_connection(max_retries=0)
            return f"connected to {connection.as_uri(include_password=False)}"

    return _timed(probe)


def run_all_checks() -> dict[str, dict[str, Any]]:
    """Run every probe; order is stable for humans and for tests."""
    return {
        "database": check_database(),
        "redis": check_redis(),
        "broker": check_broker(),
    }
