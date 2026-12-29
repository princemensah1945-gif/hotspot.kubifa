"""ProcessPaymentWebhook use case.

ExpressPay has no local payment table (requirement: no local payment models).
This command is the orchestrator:

    verify webhook -> idempotency guard -> claim voucher (UNUSED -> LOCKED)
    -> provision MAC in FreeRADIUS -> mark USED -> SMS the voucher code

The Redis ledger makes retries safe: a reference that already produced a
voucher is a no-op, while a failed attempt releases its in-flight lock so the
provider's next retry can succeed.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from app.plans.domain.repositories.plan_repository import PlanRepository
from app.plans.domain.exceptions import PlanNotFound
from app.vouchers.domain.exceptions import InvalidWebhookPayload
from app.vouchers.domain.services.redemption_service import RedemptionService

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids outer-layer import
    from app.vouchers.infrastructure.payment.express_pay_gateway import (
        PaymentGateway,
        PaymentNotification,
    )
    from app.vouchers.infrastructure.sms.sms_gateway import SmsGateway

logger = logging.getLogger(__name__)


class WebhookEventLedger(Protocol):
    """Idempotency port backed by Redis in production."""

    def is_processed(self, event_key: str) -> bool: ...

    def acquire(self, event_key: str, ttl_seconds: int) -> bool: ...

    def release(self, event_key: str) -> None: ...

    def mark_processed(self, event_key: str, ttl_seconds: int) -> None: ...


@dataclass(frozen=True, slots=True)
class ProcessPaymentWebhookResult:
    status: str  # "processed" | "duplicate" | "ignored"
    voucher_code: str | None = None
    plan_id: int | None = None
    mac_address: str | None = None
    sms_sent: bool = False


class ProcessPaymentWebhook:
    def __init__(
        self,
        *,
        payment_gateway: "PaymentGateway",
        plans: PlanRepository,
        redemption: RedemptionService,
        sms: "SmsGateway",
        ledger: WebhookEventLedger,
        processed_ttl_seconds: int = 7 * 24 * 3600,
        in_flight_ttl_seconds: int = 60,
    ) -> None:
        self._payment_gateway = payment_gateway
        self._plans = plans
        self._redemption = redemption
        self._sms = sms
        self._ledger = ledger
        self._processed_ttl_seconds = processed_ttl_seconds
        self._in_flight_ttl_seconds = in_flight_ttl_seconds

    def execute(
        self, *, raw_body: bytes, headers: Mapping[str, str]
    ) -> ProcessPaymentWebhookResult:
        notification = self._payment_gateway.parse_webhook(
            raw_body=raw_body, headers=headers
        )

        reference = (notification.reference or "").strip()
        if not reference:
            raise InvalidWebhookPayload("Payment reference is missing.")

        if self._ledger.is_processed(reference):
            return ProcessPaymentWebhookResult(status="duplicate")
        if not notification.successful:
            return ProcessPaymentWebhookResult(status="ignored")

        if notification.plan_id is None or not notification.mac_address:
            raise InvalidWebhookPayload(
                "plan_id and mac_address are required in the payment metadata."
            )

        if not self._ledger.acquire(reference, self._in_flight_ttl_seconds):
            # Another worker is already processing this exact event.
            return ProcessPaymentWebhookResult(status="duplicate")

        try:
            plan = self._plans.get(notification.plan_id)
            if plan is None:
                raise PlanNotFound("The plan referenced by the payment no longer exists.")
            if plan.id is None:  # pragma: no cover
                raise PlanNotFound()

            voucher = self._redemption.redeem_available(
                plan_id=plan.id, mac=notification.mac_address
            )
            # The customer is now online: record success before trying SMS so
            # a provider retry can never allocate a second voucher.
            self._ledger.mark_processed(reference, self._processed_ttl_seconds)
        except Exception:
            self._ledger.release(reference)
            raise

        sms_sent = self._send_sms(notification, plan.name, voucher)
        return ProcessPaymentWebhookResult(
            status="processed",
            voucher_code=voucher.code.formatted,
            plan_id=plan.id,
            mac_address=str(voucher.active_mac),
            sms_sent=sms_sent,
        )

    def _send_sms(
        self,
        notification: "PaymentNotification",
        plan_name: str,
        voucher,
    ) -> bool:
        phone = (notification.phone or "").strip()
        if not phone:
            logger.warning(
                "Payment %s has no customer phone; voucher not sent by SMS.",
                notification.reference,
            )
            return False
        try:
            self._sms.send_voucher_code(
                phone=phone,
                code=voucher.code.formatted,
                plan_name=plan_name,
                expires_at=voucher.expires_at,
                voucher_id=voucher.id,
                branch_id=voucher.branch_id,
                mac_address=(
                    str(voucher.active_mac)
                    if voucher.active_mac is not None
                    else None
                ),
                duration_seconds=voucher.duration_seconds,
                switch_secret=voucher.switch_secret,
            )
        except Exception:
            # Internet access must not depend on the SMS provider being up.
            logger.exception(
                "SMS delivery failed for payment %s", notification.reference
            )
            return False
        return True
