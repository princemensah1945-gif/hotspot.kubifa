"""Finance domain event: emitted once the money is confirmed.

The Voucher context subscribes through `PaymentSucceededPublisher`; Finance
never waits for provisioning to finish.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class PaymentSucceededEvent:
    transaction_id: int
    reference: str
    mac_address: str
    plan_id: int
    amount_minor: int
    phone: str | None = None


class PaymentSucceededPublisher(Protocol):
    """Port implemented by the subscriber (Voucher provisioning adapter)."""

    def publish(self, event: PaymentSucceededEvent) -> int | None: ...
