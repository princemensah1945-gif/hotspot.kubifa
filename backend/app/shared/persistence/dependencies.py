"""FastAPI dependencies shared by every bounded context.

Keeping the request/session lifecycle in one module means every router in the
process shares one `Session` per request (FastAPI caches dependencies by
callable), so a voucher row lock, its RADIUS provisioning and the eventual
commit all participate in the same transaction.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy.orm import Session

from app.shared.persistence.base import get_session_factory


def get_db() -> Iterator[Session]:
    """One transactional session per request.

    Commits when the request handler returns, rolls back on any exception and
    always closes the session.
    """
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
