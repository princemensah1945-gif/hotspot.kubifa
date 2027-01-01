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
import math
import time
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings

CUSTOMER_SESSION_COOKIE = "customer_session"
HANDOFF_TOKEN_TTL_SECONDS = 5 * 60


def _secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"customer-session:{secret}".encode()).digest()


def _handoff_secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"customer-handoff:{secret}".encode()).digest()


def _status_view_secret() -> bytes:
    settings = get_settings()
    secret = settings.backend_secret_key or "dev-customer-session-secret"
    return hashlib.sha256(f"customer-status-view:{secret}".encode()).digest()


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


def _decode_signed_details(
    token: str | None, secret: bytes
) -> tuple[dict[str, Any] | None, str | None]:
    if not token:
        return None, "missing_token"
    if "." not in token:
        return None, "malformed_token"
    raw, provided = token.split(".", 1)
    try:
        expected = hmac.new(secret, raw.encode(), hashlib.sha256).digest()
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


def _decode_signed(token: str | None, secret: bytes) -> dict[str, Any] | None:
    payload, _reason = _decode_signed_details(token, secret)
    return payload


def _naive_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


def _as_datetime(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _naive_utc(value)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), UTC).replace(tzinfo=None)
    return None


def plan_ttl_seconds(
    *,
    expires_at: datetime | None = None,
    duration_seconds: int | None = None,
    now: datetime | None = None,
    fallback_seconds: int | None = None,
) -> int:
    """TTL for a customer token/cookie from the plan's remaining lifetime.

    Priority: explicit expiry (`expires_at - now`), then plan duration, then
    the configured cookie fallback. Returns a value <= 0 when the plan has
    already expired so callers can reject issuance/exchange.
    """
    parsed_expiry = _as_datetime(expires_at)
    if parsed_expiry is not None:
        current = _naive_utc(now) if now is not None else _naive_utc(datetime.now(UTC))
        return math.ceil((parsed_expiry - current).total_seconds())
    if duration_seconds is not None and int(duration_seconds) > 0:
        return int(duration_seconds)
    if fallback_seconds is not None and int(fallback_seconds) > 0:
        return int(fallback_seconds)
    return int(get_settings().resolved_customer_cookie_ttl_seconds)


def voucher_session_expiry(voucher: Any) -> datetime | None:
    """Earliest active deadline on a voucher (trial expiry included)."""
    parsed: list[datetime] = []
    for value in (
        getattr(voucher, "expires_at", None),
        getattr(voucher, "trial_expires_at", None),
    ):
        candidate = _as_datetime(value)
        if candidate is not None:
            parsed.append(_naive_utc(candidate))
    return min(parsed) if parsed else None


def voucher_session_duration_seconds(voucher: Any) -> int | None:
    value = getattr(voucher, "duration_seconds", None)
    if value is not None:
        try:
            seconds = int(value)
            if seconds > 0:
                return seconds
        except (TypeError, ValueError):
            pass
    duration = getattr(voucher, "duration", None)
    cycle = str(getattr(voucher, "billing_cycle", "") or "").upper()
    if duration is None or not cycle:
        return None
    try:
        units = int(duration)
    except (TypeError, ValueError):
        return None
    hours = 1 if cycle == "HOURS" else 24
    return units * hours * 3600 if units > 0 else None


def voucher_session_ttl_seconds(
    voucher: Any,
    *,
    now: datetime | None = None,
    fallback_seconds: int | None = None,
) -> int:
    return plan_ttl_seconds(
        expires_at=voucher_session_expiry(voucher),
        duration_seconds=voucher_session_duration_seconds(voucher),
        now=now,
        fallback_seconds=fallback_seconds,
    )


def _epoch(value: datetime | None) -> int | None:
    parsed = _as_datetime(value)
    if parsed is None:
        return None
    return int(parsed.replace(tzinfo=UTC).timestamp())


def _plan_payload_fields(
    *, expires_at: datetime | None, duration_seconds: int | None
) -> dict[str, Any]:
    return {
        "plan_expires_at": _epoch(expires_at),
        "duration_seconds": (
            int(duration_seconds) if duration_seconds is not None else None
        ),
    }


def issue_status_handoff_token(
    *,
    voucher_id: int,
    voucher_code: str,
    mac: str,
    branch_id: int,
    router_id: int | None = None,
    expires_at: datetime | None = None,
    duration_seconds: int | None = None,
    ttl_seconds: int = HANDOFF_TOKEN_TTL_SECONDS,
    now: datetime | None = None,
) -> str:
    """Short-lived token carried through the router redirect to /status."""
    base_epoch = (
        _epoch(now) if now is not None else int(time.time())
    )
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "status_handoff",
        "scope": "full",
        "voucher_id": int(voucher_id),
        "voucher_code": str(voucher_code),
        "mac": str(mac).upper(),
        "branch_id": int(branch_id),
        "router_id": router_id,
        "exp": int(base_epoch or 0) + int(ttl_seconds),
        "iat": int(base_epoch or 0),
    }
    payload.update(
        _plan_payload_fields(
            expires_at=expires_at, duration_seconds=duration_seconds
        )
    )
    return _encode_signed(payload, _handoff_secret())


def verify_status_handoff_token(token: str | None) -> dict[str, Any] | None:
    payload, _reason = _decode_signed_details(token, _handoff_secret())
    if payload is None or payload.get("kind") != "status_handoff":
        return None
    return payload


def issue_status_view_token(
    *,
    voucher_id: int,
    voucher_code: str,
    mac: str,
    branch_id: int,
    router_id: int | None = None,
    expires_at: datetime | None = None,
    duration_seconds: int | None = None,
    ttl_seconds: int | None = None,
    now: datetime | None = None,
    fallback_seconds: int | None = None,
) -> str:
    """Read-only SMS status token valid for the plan's lifetime."""
    current = _naive_utc(now) if now is not None else _naive_utc(datetime.now(UTC))
    if ttl_seconds is None:
        ttl_seconds = plan_ttl_seconds(
            expires_at=expires_at,
            duration_seconds=duration_seconds,
            now=current,
            fallback_seconds=fallback_seconds,
        )
    base_epoch = int(current.replace(tzinfo=UTC).timestamp())
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "status_view",
        "scope": "read",
        "voucher_id": int(voucher_id),
        "voucher_code": str(voucher_code),
        "mac": str(mac).upper(),
        "branch_id": int(branch_id),
        "router_id": router_id,
        "exp": base_epoch + int(ttl_seconds),
        "iat": base_epoch,
    }
    payload.update(
        _plan_payload_fields(
            expires_at=expires_at, duration_seconds=duration_seconds
        )
    )
    return _encode_signed(payload, _status_view_secret())


def verify_status_view_token(token: str | None) -> dict[str, Any] | None:
    payload, _reason = _decode_signed_details(token, _status_view_secret())
    if payload is None or payload.get("kind") != "status_view":
        return None
    return payload


def verify_status_exchange_token(
    token: str | None,
) -> tuple[dict[str, Any] | None, str | None, str | None]:
    """Return `(payload, scope, failure_reason)` for an exchange URL token."""
    last_reason: str | None = None
    for secret, kind, scope in (
        (_handoff_secret(), "status_handoff", "full"),
        (_status_view_secret(), "status_view", "read"),
    ):
        payload, reason = _decode_signed_details(token, secret)
        if payload is None:
            last_reason = reason
            continue
        if payload.get("kind") != kind:
            last_reason = "wrong_token_type"
            continue
        return payload, str(payload.get("scope") or scope), None
    return None, None, last_reason or "invalid_token"


def customer_token_is_read_only(session: dict[str, Any]) -> bool:
    return str(session.get("scope") or "full").lower() == "read"


def set_customer_session_cookie(
    response: Any, token: str, *, max_age: int | None = None
) -> None:
    settings = get_settings()
    ttl = (
        int(max_age)
        if max_age is not None
        else int(settings.resolved_customer_cookie_ttl_seconds)
    )
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=token,
        max_age=max(0, ttl),
        httponly=True,
        secure=settings.resolved_customer_cookie_secure,
        samesite=settings.customer_cookie_samesite,
        path="/",
        domain=settings.resolved_customer_cookie_domain,
    )


def issue_portal_context_token(
    *,
    branch_id: int,
    mac: str,
    client_ip: str | None,
    ttl_seconds: int = 600,
    branch_slug: str | None = None,
    portal_key: str | None = None,
) -> str:
    """Short-lived signed context binding branch + MAC + issuing client IP."""
    payload: dict[str, Any] = {
        "v": 1,
        "kind": "portal_context",
        "branch_id": int(branch_id),
        "branch_slug": str(branch_slug or ""),
        "portal_key": str(portal_key or ""),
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
    scope: str = "full",
) -> str:
    settings = get_settings()
    ttl = (
        int(ttl_seconds)
        if ttl_seconds is not None
        else int(settings.resolved_customer_cookie_ttl_seconds)
    )
    payload: dict[str, Any] = {
        "v": 1,
        "voucher_id": int(voucher_id),
        "mac": mac,
        "branch_id": int(branch_id),
        "router_id": router_id,
        "ip": client_ip,
        "scope": str(scope or "full"),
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
