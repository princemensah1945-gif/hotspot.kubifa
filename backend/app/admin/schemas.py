"""Pydantic v2 HTTP contracts for the admin auth routes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.shared.auth.token_issuer import TokenPair


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    identifier: str = Field(
        min_length=3,
        max_length=320,
        description="Admin email address or phone number.",
        examples=["admin@hotspot.kubifa.local"],
    )
    password: str = Field(min_length=1, max_length=256, repr=False)


class RefreshRequest(BaseModel):
    """Optional body; the token normally arrives as an HttpOnly cookie."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int = Field(description="Access-token lifetime in seconds.")
    refresh_expires_in: int = Field(description="Refresh-token lifetime in seconds.")

    @classmethod
    def from_pair(cls, pair: TokenPair) -> "TokenResponse":
        return cls(
            access_token=pair.access_token,
            refresh_token=pair.refresh_token,
            expires_in=pair.access_expires_in,
            refresh_expires_in=pair.refresh_expires_in,
        )


class AdminProfile(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    phone: str | None
    is_active: bool
