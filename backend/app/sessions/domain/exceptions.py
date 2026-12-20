"""Expected failures raised by the Live Sessions context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class SessionError(AppError):
    code = "session_error"
    http_status = 422
    default_message = "The session request could not be completed."


class InvalidMac(SessionError):
    code = "invalid_mac"
    http_status = 400
    default_message = "The supplied MAC address is not valid."


class SessionNotFound(SessionError):
    code = "session_not_found"
    http_status = 404
    default_message = "That device is not connected to any active router."


class NoActiveSession(SessionError):
    code = "no_active_session"
    http_status = 409
    default_message = "That device has no hotspot login to disconnect."


class SessionActionNotConfirmed(SessionError):
    code = "session_action_not_confirmed"
    http_status = 502
    default_message = (
        "The router accepted the command but the change could not be verified."
    )


class SessionActionFailed(SessionError):
    code = "session_action_failed"
    http_status = 502
    default_message = "The router rejected the session command."
