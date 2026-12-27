"""Signed customer session cookie for the public portal.

The token is an HMAC-signed JSON payload binding the voucher, MAC, branch,
router and issuing IP. It is not an admin credential and never uses the
admin JWT secret.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from app.core.config import get_settings

CUSTOMER_SESSION_COOKIE = "customer_session"


def _secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"customer-session:{secret}".encode()).digest()


def _portal_context_secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"portal-context:{secret}".encode()).digest()


def _payment_return_secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"payment-return:{secret}".encode()).digest()


def _encode_signed(payload: dict[str, Any], secret: bytes) -> str:
    raw = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=")
    sig = hmac.new(secret, raw, hashlib.sha256).digest()
    return f"{raw.decode()}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"


def _decode_signed(token: str | None, secret: bytes) -> dict[str, Any] | None:
    if not token or "." not in token:
        return None
    raw, provided = token.split(".", 1)
    try:
        expected = hmac.new(secret, raw.encode(), hashlib.sha256).digest()
        provided_bytes = base64.urlsafe_b64decode(
            provided + "=" * (-len(provided) % 4)
        )
        if not hmac.compare_digest(expected, provided_bytes):
            return None
        payload = json.loads(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        )
    except Exception:  # noqa: BLE001 - malformed token is simply invalid
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get("exp") or 0) <= int(time.time()):
        return None
    return payload


def issue_portal_context_token(
    *,
    branch_id: int,
    mac: str,
    client_ip: str | None,
    ttl_seconds: int = 600,
) -> str:
    """Short-lived signed context binding branch + MAC + issuing client IP."""
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "portal_context",
        "branch_id": int(branch_id),
        "mac": str(mac).upper(),
        "ip": client_ip,
        "exp": int(time.time()) + int(ttl_seconds),
    }
    return _encode_signed(payload, _portal_context_secret())


def verify_portal_context_token(token: str | None) -> dict[str, Any] | None:
    payload = _decode_signed(token, _portal_context_secret())
    if payload is None or payload.get("kind") != "portal_context":
        return None
    return payload


def issue_payment_return_token(
    *,
    reference: str,
    branch_id: int,
    mac: str,
    client_ip: str | None,
    ttl_seconds: int = 3600,
) -> str:
    """Bind a paid checkout return to its payment reference and device."""
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "payment_return",
        "reference": str(reference),
        "branch_id": int(branch_id),
        "mac": str(mac).upper(),
        "ip": client_ip,
        "exp": int(time.time()) + int(ttl_seconds),
    }
    return _encode_signed(payload, _payment_return_secret())


def verify_payment_return_token(token: str | None) -> dict[str, Any] | None:
    payload = _decode_signed(token, _payment_return_secret())
    if payload is None or payload.get("kind") != "payment_return":
        return None
    return payload


def issue_customer_token(
    *,
    voucher_id: int,
    mac: str,
    branch_id: int,
    router_id: int | None = None,
    client_ip: str | None = None,
    ttl_seconds: int | None = None,
) -> str:
    settings = get_settings()
    ttl = (
        int(ttl_seconds)
        if ttl_seconds is not None
        else int(settings.customer_session_ttl_seconds)
    )
    payload: dict[str, Any] = {
        "v": 1,
        "voucher_id": int(voucher_id),
        "mac": mac,
        "branch_id": int(branch_id),
        "router_id": router_id,
        "ip": client_ip,
        "exp": int(time.time()) + ttl,
    }
    raw = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).rstrip(b"=")
    sig = hmac.new(_secret(), raw, hashlib.sha256).digest()
    return f"{raw.decode()}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"


def _decode_customer_token(
    token: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    """Return `(payload, rejection_reason)` without exposing token details."""
    if not token:
        return None, "missing_cookie"
    if "." not in token:
        return None, "malformed_token"
    raw, provided = token.split(".", 1)
    try:
        expected = hmac.new(_secret(), raw.encode(), hashlib.sha256).digest()
        provided_bytes = base64.urlsafe_b64decode(
            provided + "=" * (-len(provided) % 4)
        )
        if not hmac.compare_digest(expected, provided_bytes):
            return None, "bad_signature"
        payload = json.loads(
            base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        )
    except Exception:  # noqa: BLE001 - malformed token is simply invalid
        return None, "malformed_token"
    if not isinstance(payload, dict):
        return None, "malformed_token"
    try:
        expires_at = int(payload.get("exp") or 0)
    except (TypeError, ValueError):
        return None, "malformed_token"
    if expires_at <= int(time.time()):
        return None, "expired_token"
    return payload, None


def verify_customer_token(token: str | None) -> dict[str, Any] | None:
    payload, _reason = _decode_customer_token(token)
    return payload


def customer_token_failure_reason(token: str | None) -> str:
    """Safe diagnostic label for a rejected customer cookie token."""
    _payload, reason = _decode_customer_token(token)
    return reason or "invalid_token"
