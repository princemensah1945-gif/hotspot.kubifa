"""SMS gateway port and adapters.

The app depends on the `SmsGateway` shape, never on a provider. Configure
`SMS_BASE_URL` + `SMS_API_KEY` to switch from the development logger to HTTP
delivery. The HTTP adapter posts a small JSON document; adjust
`_build_payload` to the exact provider contract when the account is created.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Protocol
from urllib.request import Request, urlopen

from app.core.config import Settings, get_settings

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
    ) -> None: ...


def _message(*, code: str, plan_name: str, expires_at: datetime | None) -> str:
    validity = (
        f" Valid until {expires_at:%d %b %Y %H:%M} UTC." if expires_at else ""
    )
    return (
        f"Kojo's Hotspot: your {plan_name} voucher is {code}.{validity} "
        "Connect to the WiFi and enter the code."
    )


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
    ) -> None:
        if self._settings.is_production:
            raise SmsDeliveryError(
                "SMS is not configured: refusing to log voucher codes in production."
            )
        logger.info(
            "DEV SMS to %s: %s",
            phone,
            _message(code=code, plan_name=plan_name, expires_at=expires_at),
        )


class HttpSmsGateway:
    """Production adapter: POSTs the message to the configured provider."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send_voucher_code(
        self,
        *,
        phone: str,
        code: str,
        plan_name: str,
        expires_at: datetime | None = None,
    ) -> None:
        payload = {
            "recipient": phone,
            "sender": self._settings.sms_sender_id,
            "message": _message(
                code=code, plan_name=plan_name, expires_at=expires_at
            ),
        }
        request = Request(
            self._settings.sms_base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._settings.sms_api_key}",
            },
            method="POST",
        )
        try:
            with urlopen(  # noqa: S310 - URL comes from trusted configuration
                request, timeout=self._settings.sms_timeout_seconds
            ) as response:
                if response.status >= 400:
                    raise SmsDeliveryError(
                        f"SMS provider returned HTTP {response.status}."
                    )
        except SmsDeliveryError:
            raise
        except Exception as exc:
            raise SmsDeliveryError("SMS provider is unreachable.") from exc


def build_sms_gateway(settings: Settings | None = None) -> SmsGateway:
    settings = settings or get_settings()
    if settings.sms_base_url and settings.sms_api_key:
        return HttpSmsGateway(settings)
    return LoggingSmsGateway(settings)
