"""Single source of truth for a voucher's cumulative byte usage.

All usage surfaces resolve voucher identities and combine accounting through
this service:

* customer `GET /api/v1/public/session`,
* admin `GET /api/v1/sessions` and Session Details,
* voucher FUP / data-cap enforcement and remaining-byte advertisement.

The combination formula lives in `app.sessions.domain.services.usage` so the
service and its callers always take the same per-direction maximum between an
open interim `radacct` row and the router's live `/ip/hotspot/active` counters.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from app.sessions.domain.entities.voucher_usage import VoucherUsageSnapshot
from app.sessions.domain.repositories.voucher_usage_repository import (
    VoucherUsageRepository,
)
from app.sessions.domain.services.usage import UsageTotals, usage_totals

LiveBytesByMac = Mapping[str, tuple[int, int]]


class VoucherUsageService:
    def __init__(self, repository: VoucherUsageRepository) -> None:
        self._repository = repository

    def snapshot(self, voucher_id: int) -> VoucherUsageSnapshot | None:
        return self._repository.read(int(voucher_id))

    def snapshots(
        self, voucher_ids: Iterable[int]
    ) -> dict[int, VoucherUsageSnapshot]:
        ids = sorted({int(value) for value in voucher_ids})
        if not ids:
            return {}
        return self._repository.read_many(ids)

    @staticmethod
    def totals(
        snapshot: VoucherUsageSnapshot,
        *,
        current_mac: str | None = None,
        live_by_mac: LiveBytesByMac | None = None,
    ) -> UsageTotals:
        return usage_totals(
            snapshot,
            current_mac=current_mac,
            live_by_mac=live_by_mac,
        )

    def totals_for(
        self,
        voucher_id: int,
        *,
        current_mac: str | None = None,
        live_by_mac: LiveBytesByMac | None = None,
    ) -> UsageTotals | None:
        snapshot = self.snapshot(voucher_id)
        if snapshot is None:
            return None
        return self.totals(
            snapshot,
            current_mac=current_mac,
            live_by_mac=live_by_mac,
        )

    def totals_for_many(
        self,
        voucher_ids: Sequence[int],
        *,
        current_mac_by_voucher: Mapping[int, str] | None = None,
        live_by_mac_by_voucher: Mapping[int, LiveBytesByMac] | None = None,
    ) -> dict[int, UsageTotals]:
        snapshots = self.snapshots(voucher_ids)
        totals: dict[int, UsageTotals] = {}
        for voucher_id, snapshot in snapshots.items():
            totals[voucher_id] = self.totals(
                snapshot,
                current_mac=(current_mac_by_voucher or {}).get(voucher_id),
                live_by_mac=(live_by_mac_by_voucher or {}).get(voucher_id),
            )
        return totals
