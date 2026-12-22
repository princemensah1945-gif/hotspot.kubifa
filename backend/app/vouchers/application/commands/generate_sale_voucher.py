"""Mint a voucher on demand for an online sale.

A plan does not need a pre-generated batch to be sold: when a customer hits
"Pay" and the plan has no UNUSED stock, this handler mints exactly one voucher
into a small batch ("Online sale - 09 Dec 2026"). That keeps three promises:

  * the checkout is never blocked by `vouchers_sold_out`;
  * the voucher appears on the admin Voucher Registry immediately (the batch
    name says where it came from);
  * the payment webhook always has a voucher to claim, even when the stock ran
    dry between checkout and payment.

The paid window is NOT consumed here - the voucher stays UNUSED until a
payment succeeds, so abandoned checkouts simply leave normal stock behind.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime

import redis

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

    def ensure_stock(self, plan_id: int) -> bool:
        """Mint one paid voucher when `plan_id` has none."""
        plan = self._plans.get(plan_id)
        if plan is not None and plan.plan_type.value == "FREE_TRIAL":
            from app.vouchers.domain.exceptions import VouchersSoldOut

            raise VouchersSoldOut(
                "Free-trial stock is not minted automatically; pre-create a "
                "capped trial batch from the admin registry."
            )
        if self._vouchers.count_available(plan_id) > 0:
            return False

        with self._lock(plan_id) as acquired:
            if not acquired:
                return False
            # Re-check under the lock: the previous holder may have just minted.
            if self._vouchers.count_available(plan_id) > 0:
                return False
            self.mint_one(plan_id)
            return True

    def mint_one(self, plan_id: int) -> None:
        """Mint a single voucher without consulting the stock counter.

        The post-payment fallback uses this: a customer has already paid, so a
        stale `count_available` reading must never be allowed to skip the mint.
        """
        with self._lock(plan_id):
            self._batches.handle(
                GenerateBatchCommand(
                    plan_id=plan_id,
                    quantity=1,
                    batch_name=f"Online sale - {self._clock():%d %b %Y %H:%M}",
                    created_by="online-checkout",
                )
            )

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
