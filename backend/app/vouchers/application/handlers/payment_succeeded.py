"""Subscriber for `PaymentSucceededEvent` (Finance -> Voucher provisioning).

Finance records the money; this adapter allocates a voucher, provisions RADIUS
and sends the full code by SMS. Any failure here is the Voucher context's
problem - Finance has already committed the SUCCESS row.
"""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.finance.application.events import PaymentSucceededEvent
from app.plans.domain.exceptions import PlanNotFound
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.vouchers.application.commands.generate_sale_voucher import (
    GenerateSaleVoucherHandler,
)
from app.vouchers.application.voucher_activity import (
    failure_reason,
    record_attempt,
)
from app.vouchers.domain.entities.voucher import Voucher
from app.vouchers.domain.entities.voucher_transaction import (
    CHANNEL_ONLINE,
    RESULT_FAILED,
    RESULT_SUCCESS,
)
from app.vouchers.domain.exceptions import NoVoucherAvailable
from app.vouchers.domain.repositories.voucher_transaction_repository import (
    VoucherTransactionRepository,
)
from app.vouchers.domain.services.redemption_service import RedemptionService
from app.vouchers.infrastructure.sms.sms_gateway import SmsGateway

logger = logging.getLogger(__name__)


class VoucherPaymentSucceededHandler:
    def __init__(
        self,
        *,
        plans: PlanRepository,
        redemption: RedemptionService,
        sms: SmsGateway,
        mint: GenerateSaleVoucherHandler | None = None,
        activity: VoucherTransactionRepository | None = None,
    ) -> None:
        self._plans = plans
        self._redemption = redemption
        self._sms = sms
        self._mint = mint
        self._activity = activity

    def publish(self, event: PaymentSucceededEvent) -> int | None:
        existing = self._existing_success(event.reference)
        if existing is not None:
            logger.info(
                "Payment %s already fulfilled by voucher %s; skipping.",
                event.reference,
                existing.voucher_id,
            )
            return existing.voucher_id

        plan = self._plans.get(event.plan_id)
        if plan is None:
            raise PlanNotFound(
                "The plan referenced by the payment no longer exists."
            )

        try:
            voucher = self._claim(event)
        except Exception as error:
            # Paid but not provisioned: keep the failure in the audit trail so
            # support can see why the customer got no code.
            self._record(
                event,
                voucher=None,
                result=RESULT_FAILED,
                reason=failure_reason(error),
            )
            raise

        self._record(event, voucher=voucher, result=RESULT_SUCCESS)

        phone = (event.phone or "").strip()
        if not phone:
            logger.warning(
                "Payment %s has no phone; voucher %s not sent by SMS.",
                event.reference,
                voucher.code.masked,
            )
            return voucher.id
        try:
            self._sms.send_voucher_code(
                phone=phone,
                code=voucher.code.formatted,
                plan_name=plan.name,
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
                "SMS delivery failed for payment %s", event.reference
            )
        return voucher.id

    def _existing_success(self, payment_ref: str):
        if self._activity is None:
            return None
        return self._activity.get_success_by_payment_ref(payment_ref)

    def _claim(self, event: PaymentSucceededEvent) -> Voucher:
        """Claim a voucher, minting one if the plan sold out meanwhile."""
        try:
            return self._redemption.redeem_available(
                plan_id=event.plan_id,
                mac=event.mac_address,
                phone=event.phone,
            )
        except NoVoucherAvailable:
            if self._mint is None:
                raise
            # Finance already recorded the money: never leave the customer
            # without a code because another buyer took the last voucher.
            # `mint_one` skips the stock counter, which can still hold a
            # pre-payment snapshot inside this transaction.
            logger.warning(
                "Plan %s sold out before payment %s; minting a voucher.",
                event.plan_id,
                event.reference,
            )
            self._mint.mint_one(event.plan_id)
            return self._redemption.redeem_available(
                plan_id=event.plan_id,
                mac=event.mac_address,
                phone=event.phone,
            )

    def _record(
        self,
        event: PaymentSucceededEvent,
        *,
        voucher: Voucher | None,
        result: str,
        reason: str | None = None,
    ) -> None:
        """Best-effort audit row: the ONLINE channel is never revenue."""
        if self._activity is None:
            return
        record_attempt(
            self._activity,
            code=voucher.code.value if voucher is not None else "UNASSIGNED",
            channel=CHANNEL_ONLINE,
            result=result,
            mac_address=event.mac_address,
            voucher_id=voucher.id if voucher is not None else None,
            branch_id=voucher.branch_id if voucher is not None else None,
            plan_id=event.plan_id,
            amount_minor=event.amount_minor,
            payment_ref=event.reference,
            failure_reason=reason,
        )


def build_payment_succeeded_publisher(
    session: Session,
) -> VoucherPaymentSucceededHandler:
    """Wire the Voucher adapter using the request/task session."""
    from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
        SqlAlchemyBranchRepository,
    )
    from app.plans.infrastructure.persistence.sqlalchemy.plan_repo import (
        SqlAlchemyPlanRepository,
    )
    from app.devices.infrastructure.network.mikrotik_adapter import (
        MikroTikAdapterFactory,
    )
    from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
        SqlAlchemyDeviceRepository,
    )
    from app.vouchers.infrastructure.network.coa_verifier import RouterCoaVerifier
    from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
    from app.vouchers.infrastructure.network.radius_provisioner import (
        SqlRadiusProvisioner,
    )
    from app.vouchers.infrastructure.network.routeros_binding import (
        RouteroSTrialBinding,
    )
    from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_repo import (
        SqlAlchemyVoucherRepository,
    )
    from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_transaction_repo import (
        SqlAlchemyVoucherTransactionRepository,
    )
    from app.vouchers.infrastructure.sms.sms_gateway import build_sms_gateway

    settings = get_settings()
    plan_repo = SqlAlchemyPlanRepository(session)
    voucher_repo = SqlAlchemyVoucherRepository(session)
    adapter_factory = MikroTikAdapterFactory.from_settings(settings)
    device_repo = SqlAlchemyDeviceRepository(session)
    redemption = RedemptionService(
        voucher_repo,
        SqlRadiusProvisioner(session),
        coa_sender=PyradCoaSender(),
        coa_verifier=RouterCoaVerifier(device_repo, adapter_factory),
        branches=SqlAlchemyBranchRepository(session),
        router_binding=RouteroSTrialBinding(device_repo, adapter_factory),
        lock_ttl_seconds=settings.voucher_lock_ttl_seconds,
    )
    return VoucherPaymentSucceededHandler(
        plans=plan_repo,
        redemption=redemption,
        sms=build_sms_gateway(),
        # A plan with no stock must not swallow the customer's payment.
        mint=GenerateSaleVoucherHandler(
            plans=plan_repo, vouchers=voucher_repo
        ),
        activity=SqlAlchemyVoucherTransactionRepository(session),
    )
