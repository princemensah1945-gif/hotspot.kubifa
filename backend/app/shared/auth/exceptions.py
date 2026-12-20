"""Authentication failures shared by every context."""

from __future__ import annotations

from app.shared.exceptions import AppError


class AuthError(AppError):
    """Base class for authentication/authorisation failures."""

    code = "auth_error"
    http_status = 401
    default_message = "Authentication failed."


class InvalidToken(AuthError):
    code = "invalid_token"
    default_message = "Could not validate credentials."


class TokenExpired(InvalidToken):
    code = "token_expired"
    default_message = "Token has expired."


class TokenTypeMismatch(InvalidToken):
    code = "invalid_token_type"
    default_message = "Wrong token type for this operation."


class TokenRevoked(InvalidToken):
    code = "token_revoked"
    default_message = "Refresh token is no longer valid."
