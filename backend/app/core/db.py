"""SQLAlchemy engine factory.

No models and no metadata are declared yet - Alembic owns the schema, and the
FreeRADIUS tables are created by the MySQL init scripts.

The engine is created lazily so importing the app (e.g. for linting or unit
tests) never opens a socket.
"""

from __future__ import annotations

import threading

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings

_engine: Engine | None = None
_engine_lock = threading.Lock()


def build_engine(settings: Settings | None = None) -> Engine:
    """Create a new engine (pool_pre_ping guards against MySQL idle drops)."""
    settings = settings or get_settings()
    return create_engine(
        settings.sqlalchemy_dsn,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_pre_ping=True,
        echo=settings.sql_echo,
        future=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout_seconds,
            "charset": "utf8mb4",
        },
    )


def get_engine() -> Engine:
    """Return the process-wide engine, creating it on first use."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                _engine = build_engine()
    return _engine


def dispose_engine() -> None:
    """Dispose the process-wide engine (used on shutdown and in tests)."""
    global _engine
    with _engine_lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None


def probe_database() -> str:
    """Round-trip one trivial query and return the server version string."""
    with get_engine().connect() as connection:
        version = connection.execute(text("SELECT VERSION()")).scalar_one()
    return str(version)
