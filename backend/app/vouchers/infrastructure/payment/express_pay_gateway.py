"""ExpressPay adapter + webhook idempotency ledger.

No payment state is stored locally: the checkout request carries `plan_id`,
`mac_address` and `phone` inside the provider metadata, and the webhook hands
that metadata back to `ProcessPaymentWebhook`.

Webhook authenticity is an HMAC-SHA256 of the *raw* request body using
`PAYMENT_WEBHOOK_SECRET`, compared in constant time. In production a missing
secret is a hard failure rather than an insecure default.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass
from typing import Any, Mapping, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode
from urllib.request import Request, urlopen

from redis import Redis

from app.core.config import Settings, get_settings
from app.vouchers.domain.exceptions import (
    InvalidWebhookPayload,
    InvalidWebhookSignature,
    PaymentGatewayError,
)

logger = logging.getLogger(__name__)

_SUCCESS_STATES = {
    "success",
    "successful",
    "paid",
    "completed",
    "complete",
    "approved",
    "1",
    "true",
}


@dataclass(frozen=True, slots=True)
class CheckoutSession:
    checkout_url: str
    reference: str
    token: str = ""


@dataclass(frozen=True, slots=True)
class PaymentNotification:
    reference: str
    successful: bool
    plan_id: int | None
    mac_address: str | None
    phone: str | None = None
    amount_minor: int | None = None
    currency: str | None = None
    token: str | None = None


class PaymentGateway(Protocol):
    def create_checkout(
        self,
        *,
        plan_id: int,
        plan_name: str,
        price_minor: int,
        currency: str,
        mac_address: str,
        phone: str | None,
        reference: str,
        return_url: str | None = None,
    ) -> CheckoutSession: ...

    def parse_webhook(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> PaymentNotification: ...


class ExpressPayGateway:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    # ----------------------------------------------------------- checkout ---
    def create_checkout(
        self,
        *,
        plan_id: int,
        plan_name: str,
        price_minor: int,
        currency: str,
        mac_address: str,
        phone: str | None,
        reference: str,
        return_url: str | None = None,
    ) -> CheckoutSession:
        settings = self._settings
        if not (
            settings.expresspay_base_url
            and settings.expresspay_merchant_id
            and settings.expresspay_api_key
        ):
            raise PaymentGatewayError(
                "ExpressPay is not configured (base URL, merchant id, api key)."
            )

        origin = settings.expresspay_base_url.rstrip("/")
        if origin.endswith("/api"):
            origin = origin[: -len("/api")]

        handle = (phone or "customer").replace("+", "")
        payload = {
            "merchant-id": settings.expresspay_merchant_id,
            "api-key": settings.expresspay_api_key,
            "firstname": "softenprise.hotspot.kubifa",
            "lastname": "softenprise.hotspot.kubifa",
            "email": f"{handle}@softenprise.hotspot.kubifa",
            "phonenumber": phone or "0000000000",
            "username": f"{handle}@softenprise.hotspot.kubifa",
            "accountnumber": "001",
            "currency": currency,
            "amount": _amount(price_minor),
            "order-id": reference,
            "order-desc": plan_name,
            "redirect-url": return_url or settings.expresspay_return_url,
        }
        # expressPay requires an HTTPS post-url; when running locally we omit
        # it and let the Celery reconciliation task Query the token instead.
        if settings.expresspay_callback_url.startswith("https://"):
            payload["post-url"] = settings.expresspay_callback_url

        data = self._post_form(f"{origin}/api/submit.php", payload)
        if _as_int(data.get("status")) != 1:
            message = str(data.get("message") or "ExpressPay rejected the checkout request.")
            raise PaymentGatewayError(message)

        token = str(data.get("token") or "").strip()
        if not token:
            raise PaymentGatewayError("ExpressPay did not return a payment token.")
        return CheckoutSession(
            checkout_url=f"{origin}/payment?token={token}",
            reference=reference,
            token=token,
        )

    # ------------------------------------------------------------ webhook ---
    def parse_webhook(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> PaymentNotification:
        content_type = (_header(headers, "content-type") or "").lower()
        if "application/x-www-form-urlencoded" in content_type:
            # ExpressPay's post-url form body carries no result and may be
            # unsigned. It is only a hint; ProcessWebhook must query the
            # provider using the transaction's stored token before marking
            # anything SUCCESS. Still validate a signature if one is present.
            if _header(headers, "x-expresspay-signature") or _header(
                headers, "x-signature"
            ):
                self._verify_signature(raw_body, headers)
            return self._parse_form_post(raw_body)

        self._verify_signature(raw_body, headers)

        try:
            data = json.loads(raw_body or b"{}")
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise InvalidWebhookPayload() from exc
        if not isinstance(data, dict):
            raise InvalidWebhookPayload()

        metadata = _metadata(data)
        status_raw = (
            data.get("status")
            or data.get("payment_status")
            or data.get("result")
            or ""
        )
        reference = str(
            data.get("order_id")
            or data.get("reference")
            or data.get("invoice_id")
            or data.get("transaction_id")
            or ""
        ).strip()

        return PaymentNotification(
            reference=reference,
            successful=str(status_raw).strip().lower() in _SUCCESS_STATES,
            plan_id=_as_int(metadata.get("plan_id") or data.get("plan_id")),
            mac_address=_first_text(
                metadata.get("mac_address"), data.get("mac_address"), data.get("mac")
            ),
            phone=_first_text(
                metadata.get("phone"),
                data.get("phone"),
                data.get("customer_phone"),
            ),
            amount_minor=_as_int(data.get("amount_minor")),
            currency=_first_text(data.get("currency")),
            token=_first_text(data.get("token")),
        )

    def _parse_form_post(self, raw_body: bytes) -> PaymentNotification:
        """Parse the post-url form as an untrusted reference/token hint."""
        try:
            parsed = parse_qs(raw_body.decode("utf-8", errors="replace"))
        except Exception as exc:  # pragma: no cover - defensive
            raise InvalidWebhookPayload() from exc
        data = {key: values[-1] for key, values in parsed.items() if values}

        reference = str(
            data.get("order-id") or data.get("order_id") or ""
        ).strip()
        if not reference:
            raise InvalidWebhookPayload("Payment reference is missing.")

        return PaymentNotification(
            reference=reference,
            successful=False,  # untrusted hint: requires query.php verification
            plan_id=None,
            mac_address=None,
            token=str(data.get("token") or "").strip() or None,
        )

    # ------------------------------------------------------------ internal --
    def _verify_signature(
        self, raw_body: bytes, headers: Mapping[str, str]
    ) -> None:
        secret = self._settings.payment_webhook_secret
        signature = _header(headers, "x-expresspay-signature") or _header(
            headers, "x-signature"
        )

        if not secret:
            if self._settings.is_production:
                raise PaymentGatewayError(
                    "PAYMENT_WEBHOOK_SECRET must be set in production."
                )
            logger.warning(
                "Webhook signature verification skipped: PAYMENT_WEBHOOK_SECRET is empty."
            )
            return

        if not signature:
            raise InvalidWebhookSignature()

        expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
        provided = signature.removeprefix("sha256=").strip().lower()
        if not hmac.compare_digest(expected, provided):
            raise InvalidWebhookSignature()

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
            with urlopen(  # noqa: S310 - URL comes from trusted configuration
                request, timeout=self._settings.expresspay_timeout_seconds
            ) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                body = response.read().decode(charset)
        except HTTPError as exc:
            raise PaymentGatewayError(
                f"ExpressPay rejected the checkout request (HTTP {exc.code})."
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

    def _post_json(self, url: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urlopen(  # noqa: S310 - URL comes from trusted configuration
                request, timeout=self._settings.expresspay_timeout_seconds
            ) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                body = response.read().decode(charset)
        except HTTPError as exc:
            raise PaymentGatewayError(
                f"ExpressPay rejected the checkout request (HTTP {exc.code})."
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


class RedisWebhookEventLedger:
    """Redis-backed idempotency store for webhook references."""

    def __init__(self, client: Redis, *, prefix: str = "webhook:expresspay") -> None:
        self._client = client
        self._prefix = prefix

    def is_processed(self, event_key: str) -> bool:
        return bool(self._client.exists(self._done_key(event_key)))

    def acquire(self, event_key: str, ttl_seconds: int) -> bool:
        return bool(
            self._client.set(
                self._lock_key(event_key),
                "1",
                nx=True,
                ex=max(1, ttl_seconds),
            )
        )

    def release(self, event_key: str) -> None:
        self._client.delete(self._lock_key(event_key))

    def mark_processed(self, event_key: str, ttl_seconds: int) -> None:
        self._client.set(
            self._done_key(event_key), "1", ex=max(1, ttl_seconds)
        )
        self._client.delete(self._lock_key(event_key))

    def _done_key(self, event_key: str) -> str:
        return f"{self._prefix}:done:{event_key}"

    def _lock_key(self, event_key: str) -> str:
        return f"{self._prefix}:lock:{event_key}"


# ------------------------------------------------------------------ utils ---
def _amount(price_minor: int) -> str:
    """Render minor units as a decimal string without floating point."""
    return f"{price_minor // 100}.{price_minor % 100:02d}"


def _header(headers: Mapping[str, str], name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name:
            return value
    return None


def _metadata(data: Mapping[str, Any]) -> Mapping[str, Any]:
    metadata = data.get("metadata") or data.get("meta") or {}
    if isinstance(metadata, str):
        try:
            metadata = json.loads(metadata)
        except json.JSONDecodeError:
            return {}
    return metadata if isinstance(metadata, dict) else {}


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _first_text(*values: Any) -> str | None:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None
