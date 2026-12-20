"""Base application error hierarchy.

Domain and application layers raise `AppError` subclasses. The HTTP layer
translates them exactly once (see `app.main`), which keeps use cases free of
framework imports while still letting an error carry its own status code and
response headers (`Retry-After` for rate limiting).
"""

from __future__ import annotations

from typing import Any, Mapping


class AppError(Exception):
    """Base class for every expected (non-bug) application failure."""

    code: str = "app_error"
    http_status: int = 500
    default_message: str = "Unexpected application error."

    def __init__(
        self,
        message: str | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.headers: dict[str, str] = dict(headers or {})
        self.extra: dict[str, Any] = dict(extra or {})
        super().__init__(self.message)

    def to_payload(self) -> dict[str, Any]:
        """Return a stable JSON error envelope for API clients."""
        return {"error": {"code": self.code, "message": self.message, **self.extra}}
