"""ExpressPay adapter for the Finance context.

Webhook parsing/verification reuses the hardened gateway already used by the
Voucher context (HMAC over the raw body). Finance adds a *verification* call so
the Celery reconciliation task can ask ExpressPay about an orphaned PENDING
payment.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import Settings, get_settings
from app.finance.domain.exceptions import PaymentGatewayError
from app.vouchers.infrastructure.payment.express_pay_gateway import (
    ExpressPayGateway,
)

_PAID_STATES = {
    "success",
    "successful",
    "paid",
    "completed",
    "complete",
    "approved",
    "1",
    "true",
}
_FAILED_STATES = {"failed", "declined", "cancelled", "canceled", "expired", "0"}


@dataclass(frozen=True, slots=True)
class WebhookPayment:
    reference: str
    successful: bool
    plan_id: int | None
    mac_address: str | None
    phone: str | None
    amount_minor: int | None
    currency: str | None
    token: str | None = None


@dataclass(frozen=True, slots=True)
class PaymentVerification:
    status: Literal["paid", "pending", "failed"]
    amount_minor: int | None = None
    currency: str | None = None
    reference: str | None = None


class FinancePaymentGateway(Protocol):
    def parse_webhook(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> WebhookPayment: ...

    def verify_payment(self, token: str) -> PaymentVerification: ...


class ExpressPayFinanceGateway:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        self._webhook = ExpressPayGateway(self._settings)

    # ------------------------------------------------------------ webhook ---
    def parse_webhook(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> WebhookPayment:
        notification = self._webhook.parse_webhook(
            raw_body=raw_body, headers=headers
        )
        return WebhookPayment(
            reference=notification.reference,
            successful=notification.successful,
            plan_id=notification.plan_id,
            mac_address=notification.mac_address,
            phone=notification.phone,
            amount_minor=notification.amount_minor,
            currency=notification.currency,
            token=notification.token,
        )

    # ------------------------------------------------------ reconciliation ---
    def verify_payment(self, token: str) -> PaymentVerification:
        settings = self._settings
        if not token:
            return PaymentVerification(status="pending")
        if not (
            settings.expresspay_base_url
            and settings.expresspay_merchant_id
            and settings.expresspay_api_key
        ):
            # Nothing to ask: keep the row PENDING for a later run.
            return PaymentVerification(status="pending")

        origin = settings.expresspay_base_url.rstrip("/")
        if origin.endswith("/api"):
            origin = origin[: -len("/api")]

        data = self._post_form(
            f"{origin}/api/query.php",
            {
                "merchant-id": settings.expresspay_merchant_id,
                "api-key": settings.expresspay_api_key,
                "token": token,
            },
        )

        result = _as_int(data.get("result"))
        amount = _as_int(data.get("amount_minor")) or _major_to_minor(
            data.get("amount")
        )
        currency_raw = data.get("currency")
        currency = (
            currency_raw.strip().upper()
            if isinstance(currency_raw, str) and currency_raw.strip()
            else None
        )
        reference_raw = (
            data.get("order-id")
            or data.get("order_id")
            or data.get("reference")
            or data.get("invoice_id")
        )
        reference = (
            str(reference_raw).strip()
            if reference_raw is not None and str(reference_raw).strip()
            else None
        )

        if result == 1:
            return PaymentVerification("paid", amount, currency, reference)
        if result == 2:
            return PaymentVerification("failed", amount, currency, reference)
        # 3 = system error, 4 = pending: both stay PENDING for the next run.
        return PaymentVerification("pending", amount, currency, reference)

    def _post_form(self, url: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        request = Request(
            url,
            data=urlencode(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urlopen(  # noqa: S310 - trusted configuration URL
                request, timeout=self._settings.expresspay_timeout_seconds
            ) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                body = response.read().decode(charset)
        except HTTPError as exc:
            raise PaymentGatewayError(
                f"ExpressPay verification failed (HTTP {exc.code})."
            ) from exc
        except (URLError, TimeoutError) as exc:
            raise PaymentGatewayError("ExpressPay is unreachable.") from exc

        try:
            data = json.loads(body)
        except json.JSONDecodeError as exc:
            raise PaymentGatewayError(
                "ExpressPay returned a non-JSON response."
            ) from exc
        if not isinstance(data, dict):
            raise PaymentGatewayError("ExpressPay returned an unexpected response.")
        return data


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _major_to_minor(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(round(float(value) * 100))
    except (TypeError, ValueError):
        return None
