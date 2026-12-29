"""SMS gateway port and adapters.

The app depends on the `SmsGateway` shape, never on a provider. Configure
`SMS_BASE_URL` + `SMS_API_KEY` to switch from the development logger to HTTP
delivery. The production adapter delegates to `SmsOnlineGhAdapter`, which owns
the SMSEOnlineGH v5 wire contract (payload shape, `Authorization: key ...`
header and `HSHK_OK` handshake), so OTP and voucher SMS use the same protocol
as the alert/VPN notifications.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Protocol
from urllib.parse import quote

from app.core.config import Settings, get_settings
from app.shared.customer_auth import issue_status_view_token
from app.sms.infrastructure.smsonlinegh_adapter import SmsOnlineGhAdapter

logger = logging.getLogger(__name__)


class SmsDeliveryError(RuntimeError):
    """Raised when the provider rejects or cannot receive the message."""


class SmsGateway(Protocol):
    def send_voucher_code(
        self,
        *,
        phone: str,
        code: str,
        plan_name: str,
        expires_at: datetime | None = None,
        voucher_id: int | None = None,
        branch_id: int | None = None,
        mac_address: str | None = None,
        duration_seconds: int | None = None,
        switch_secret: str | None = None,
    ) -> None: ...

    def send_otp(
        self, *, phone: str, code: str, ttl_seconds: int = 300
    ) -> None: ...


def _status_url(
    settings: Settings,
    *,
    code: str | None = None,
    voucher_id: int | None = None,
    branch_id: int | None = None,
    mac_address: str | None = None,
    expires_at: datetime | None = None,
    duration_seconds: int | None = None,
) -> str:
    base = f"{settings.portal_base_url.rstrip('/')}/status"
    if not (voucher_id and branch_id and mac_address and code):
        return base
    token = issue_status_view_token(
        voucher_id=int(voucher_id),
        voucher_code=code,
        mac=mac_address,
        branch_id=int(branch_id),
        expires_at=expires_at,
        duration_seconds=duration_seconds,
        fallback_seconds=settings.resolved_customer_cookie_ttl_seconds,
    )
    return f"{base}?t={quote(token, safe='')}"


def _message(
    *,
    code: str,
    plan_name: str,
    expires_at: datetime | None,
    status_url: str,
    switch_secret: str | None = None,
) -> str:
    validity = (
        f", valid until {expires_at:%d %b %Y %H:%M} UTC" if expires_at else ""
    )
    if switch_secret:
        return (
            f"Hey, your {plan_name} voucher is {code}{validity}. "
            f"Switch Secret: {switch_secret}. "
            "Connect to Wi-Fi and enter the voucher. "
            f"Visit {status_url} to check your balance."
        )
    return (
        f"Hey, your {plan_name} voucher is {code}{validity}. "
        "Connect to Wi-Fi and enter the password. "
        f"Visit {status_url} to check your balance."
    )


def _redact_secret(message: str, secret: str | None) -> str:
    if not secret:
        return message
    return message.replace(str(secret), "********")



class LoggingSmsGateway:
    """Development adapter: writes the message to the application log."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send_voucher_code(
        self,
        *,
        phone: str,
        code: str,
        plan_name: str,
        expires_at: datetime | None = None,
        voucher_id: int | None = None,
        branch_id: int | None = None,
        mac_address: str | None = None,
        duration_seconds: int | None = None,
        switch_secret: str | None = None,
    ) -> None:
        if self._settings.is_production:
            raise SmsDeliveryError(
                "SMS is not configured: refusing to log voucher codes in production."
            )
        message = _message(
            code=code,
            plan_name=plan_name,
            expires_at=expires_at,
            status_url=_status_url(
                self._settings,
                code=code,
                voucher_id=voucher_id,
                branch_id=branch_id,
                mac_address=mac_address,
                expires_at=expires_at,
                duration_seconds=duration_seconds,
            ),
            switch_secret=switch_secret,
        )
        logger.info(
            "DEV SMS to %s: %s",
            phone,
            _redact_secret(message, switch_secret),
        )

    def send_otp(
        self, *, phone: str, code: str, ttl_seconds: int = 300
    ) -> None:
        if self._settings.is_production:
            raise SmsDeliveryError(
                "SMS is not configured: refusing to log OTP codes in production."
            )
        logger.info(
            "DEV OTP SMS to %s: your free-trial verification code is %s. "
            "Valid for %s minutes.",
            phone,
            code,
            max(1, ttl_seconds // 60),
        )


class HttpSmsGateway:
    """Production adapter: delivers via the SMSEOnlineGH v5 REST API.

    Delegates to `SmsOnlineGhAdapter` so the provider contract lives in one
    place. A rejected delivery is surfaced as `SmsDeliveryError`.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._adapter = SmsOnlineGhAdapter.from_settings(settings)

    def _deliver(self, *, phone: str, message: str) -> None:
        result = self._adapter.send(recipient=phone, message=message)
        if not result.ok:
            raise SmsDeliveryError(result.detail or "SMS delivery failed.")

    def send_voucher_code(
        self,
        *,
        phone: str,
        code: str,
        plan_name: str,
        expires_at: datetime | None = None,
        voucher_id: int | None = None,
        branch_id: int | None = None,
        mac_address: str | None = None,
        duration_seconds: int | None = None,
        switch_secret: str | None = None,
    ) -> None:
        self._deliver(
            phone=phone,
            message=_message(
                code=code,
                plan_name=plan_name,
                expires_at=expires_at,
                status_url=_status_url(
                    self._settings,
                    code=code,
                    voucher_id=voucher_id,
                    branch_id=branch_id,
                    mac_address=mac_address,
                    expires_at=expires_at,
                    duration_seconds=duration_seconds,
                ),
                switch_secret=switch_secret,
            ),
        )

    def send_otp(
        self, *, phone: str, code: str, ttl_seconds: int = 300
    ) -> None:
        self._deliver(
            phone=phone,
            message=(
                f"{self._settings.hotspot_brand_name}: your free-trial "
                f"verification code is {code}. "
                f"Valid for {max(1, ttl_seconds // 60)} minutes."
            ),
        )


def build_sms_gateway(settings: Settings | None = None) -> SmsGateway:
    settings = settings or get_settings()
    if settings.sms_base_url and settings.sms_api_key:
        return HttpSmsGateway(settings)
    return LoggingSmsGateway(settings)
