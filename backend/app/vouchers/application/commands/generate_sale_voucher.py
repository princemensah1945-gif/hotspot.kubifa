"""Mint a voucher on demand for an online sale or a free-trial claim.

A plan does not need a pre-generated batch to be sold: when a customer hits
"Pay" (or claims a verified free trial) and the plan has no UNUSED stock, this
handler mints exactly one voucher into a small batch ("Online sale - 09 Dec
2026" for paid plans, "Free trial - 09 Dec 2026" for FREE_TRIAL plans). That
keeps three promises:

  * checkout / claim is never blocked by `vouchers_sold_out`;
  * the voucher appears on the admin Voucher Registry immediately (the batch
    name says where it came from);
  * the payment webhook always has a voucher to claim, even when the stock ran
    dry between checkout and payment.

The paid window is NOT consumed here - the voucher stays UNUSED until a
payment succeeds (or a free-trial claim activates it), so abandoned checkouts
simply leave normal stock behind.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime

import redis

from app.plans.domain.entities.plan import PlanType
from app.plans.domain.repositories.plan_repository import PlanRepository
from app.shared.clock import utcnow
from app.shared.redis import get_redis
from app.vouchers.application.commands.generate_batch import (
    GenerateBatchCommand,
    GenerateBatchHandler,
)
from app.vouchers.domain.repositories.voucher_repository import VoucherRepository

# One plan can have only one mint in flight; 15s is far longer than a mint.
_LOCK_KEY = "voucher:mint:{plan_id}"
_LOCK_TTL_SECONDS = 15

# Batch-name prefixes so the admin registry shows where a voucher came from.
_ONLINE_SALE_LABEL = "Online sale"
_FREE_TRIAL_LABEL = "Free trial"


class GenerateSaleVoucherHandler:
    """Ensure a plan has stock, minting a single voucher when it does not."""

    def __init__(
        self,
        *,
        plans: PlanRepository,
        vouchers: VoucherRepository,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._plans = plans
        self._vouchers = vouchers
        self._clock = clock
        # A sale mints exactly one voucher, never a batch.
        self._batches = GenerateBatchHandler(
            plans=plans, vouchers=vouchers, max_quantity=1
        )

    def ensure_stock(
        self, plan_id: int, *, batch_label: str | None = None
    ) -> bool:
        """Mint one voucher when `plan_id` has no UNUSED stock."""
        if self._vouchers.count_available(plan_id) > 0:
            return False

        with self._lock(plan_id) as acquired:
            if not acquired:
                return False
            # Re-check under the lock: the previous holder may have just minted.
            if self._vouchers.count_available(plan_id) > 0:
                return False
            self.mint_one(plan_id, batch_label=batch_label)
            return True

    def mint_one(
        self, plan_id: int, *, batch_label: str | None = None
    ) -> None:
        """Mint a single voucher without consulting the stock counter.

        The post-payment fallback uses this: a customer has already paid, so a
        stale `count_available` reading must never be allowed to skip the mint.
        """
        label = batch_label or self._batch_label(plan_id)
        with self._lock(plan_id):
            self._batches.handle(
                GenerateBatchCommand(
                    plan_id=plan_id,
                    quantity=1,
                    batch_name=f"{label} - {self._clock():%d %b %Y %H:%M}",
                    created_by="online-checkout",
                )
            )

    def _batch_label(self, plan_id: int) -> str:
        """"Free trial" for FREE_TRIAL plans, "Online sale" for paid plans."""
        plan = self._plans.get(plan_id)
        if plan is not None and plan.plan_type is PlanType.FREE_TRIAL:
            return _FREE_TRIAL_LABEL
        return _ONLINE_SALE_LABEL

    @contextmanager
    def _lock(self, plan_id: int) -> Iterator[bool]:
        key = _LOCK_KEY.format(plan_id=plan_id)
        client = None
        try:
            client = get_redis()
            acquired = bool(client.set(key, "1", nx=True, ex=_LOCK_TTL_SECONDS))
        except redis.RedisError:
            # Redis down must not block a sale: one extra UNUSED voucher is
            # harmless inventory, "paid but nothing to hand out" is not.
            acquired = True
        try:
            yield acquired
        finally:
            if acquired and client is not None:
                try:
                    client.delete(key)
                except redis.RedisError:
                    pass
