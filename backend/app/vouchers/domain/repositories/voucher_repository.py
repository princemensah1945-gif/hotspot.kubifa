"""Voucher repository port."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Protocol

from app.vouchers.domain.entities.voucher import Voucher, VoucherStatus
from app.vouchers.domain.entities.voucher_batch import VoucherBatch
from app.vouchers.domain.entities.voucher_device_binding import VoucherDeviceBinding


class VoucherRepository(Protocol):
    """Persistence port.

    The `claim_*` methods must be *atomic*: a single conditional UPDATE
    (`WHERE status = 'UNUSED'`) or a `SELECT ... FOR UPDATE SKIP LOCKED`
    followed by an UPDATE in the same transaction. Two concurrent redemptions
    must never claim the same row.
    """

    def add_batch(
        self, batch: VoucherBatch, vouchers: list[Voucher]
    ) -> tuple[VoucherBatch, list[Voucher]]:
        """Persist a batch and its vouchers; returns them with ids."""
        ...

    def get(self, voucher_id: int) -> Voucher | None: ...

    def get_by_code(self, code: str) -> Voucher | None: ...

    def get_by_id(self, voucher_id: int) -> Voucher | None: ...

    def hidden_username_exists(self, hidden_username: str) -> bool:
        """Whether the RADIUS username is already used by another voucher."""
        ...

    def list(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        search: str | None = None,
        offset: int,
        limit: int,
    ) -> tuple[list[Voucher], int]: ...

    def list_for_export(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        search: str | None = None,
        limit: int,
    ) -> list[Voucher]: ...

    def batch_names(self, batch_ids: set[int]) -> dict[int, str]:
        """Return the name of each requested batch (missing names omitted)."""
        ...

    def summary(self) -> dict[str, int]:
        """Count vouchers per status (UNUSED/LOCKED/USED/IN_USE/VOID/EXPIRED)."""
        ...

    def purge_expired_before(
        self,
        cutoff: datetime,
        *,
        batch_size: int = 1000,
        max_batches: int = 50,
        dry_run: bool = False,
        void_cutoff: datetime | None = None,
    ) -> dict[str, Any]:
        """Delete terminally EXPIRED vouchers older than `cutoff` in batches.

        Only `EXPIRED` rows whose `expired_at < cutoff` and that have no open
        `radacct` session are eligible. When `void_cutoff` is not None, `VOID`
        rows older than that are purged in the same batched run. `trial_claims`,
        `voucher_transactions`, `transactions` and `radacct` are never touched.

        Returns counts: `deleted`, `batches`, `radius_rows_removed`,
        `skipped_open_sessions`, `handoff_tokens_deleted`, `oldest_deleted_id`,
        `newest_deleted_id`, `void_deleted`, `dry_run`, `candidates` and
        `fup_targets` (list of ``(branch_id, username)`` pairs for router
        cleanup, populated only on a real run).
        """
        ...

    def code_seen_before(self, code: str) -> bool:
        """Whether `code` ever appeared in the audit history (never reissue)."""
        ...

    def has_branch_trial_claim(self, *, branch_id: int, mac_address: str) -> bool:
        """Whether this MAC has any free-trial claim in the branch."""
        ...


    def count_available(self, plan_id: int) -> int:
        """Number of UNUSED vouchers for a plan (inventory check)."""
        ...

    def trial_claim_exists(
        self,
        *,
        plan_id: int,
        branch_id: int | None = None,
        mac_address: str,
        phone: str | None = None,
        exclude_voucher_id: int | None = None,
    ) -> bool:
        """Whether a free trial was already claimed by this phone/MAC."""
        ...

    def reserve_trial_claim(
        self,
        *,
        plan_id: int,
        branch_id: int,
        voucher_id: int,
        mac_address: str,
        phone: str,
        claimed_at: datetime,
        trial_expires_at: datetime | None = None,
        after_trial_policy: str = "CUT_OFF",
    ) -> None:
        """Atomically reserve a trial claim before RADIUS provisioning."""
        ...

    def release_trial_claim(self, *, voucher_id: int) -> None:
        """Remove a trial claim when provisioning rolls back."""
        ...

    def count_trial_claims_since(
        self, *, plan_id: int, branch_id: int, since: datetime
    ) -> int:
        ...

    def count_trial_claims_between(
        self,
        *,
        plan_id: int,
        branch_id: int,
        start: datetime,
        end: datetime,
        lock: bool = False,
    ) -> int:
        """Claims of one ``(plan, branch)`` bucket inside ``[start, end)``.

        `lock=True` issues a locking read (`SELECT ... FOR UPDATE`) so the
        count is a *current* read: inside the claim lock it always sees the
        claim a concurrent request committed a moment ago.
        """
        ...

    def trial_claims_by_plan(
        self,
        *,
        plan_ids: Sequence[int],
        start: datetime,
        end: datetime,
    ) -> dict[tuple[int, int], int]:
        """Claims per ``(plan_id, branch_id)`` bucket inside ``[start, end)``."""
        ...

    def acquire_trial_cap_lock(
        self,
        *,
        plan_id: int,
        branch_id: int,
        day: str,
        timeout_seconds: int = 10,
    ) -> bool:
        """Take the per ``(plan, branch, local day)`` claim lock.

        Returns False when another request still holds it after the timeout.
        """
        ...

    def release_trial_cap_lock(
        self, *, plan_id: int, branch_id: int, day: str
    ) -> None:
        """Release the claim lock taken by `acquire_trial_cap_lock`."""
        ...

    def find_resumable_trial_voucher(
        self,
        *,
        plan_id: int,
        branch_id: int | None = None,
        mac_address: str,
        phone: str | None = None,
        now: datetime | None = None,
    ) -> Voucher | None:
        """The still-active trial voucher behind an existing claim, if any."""
        ...

    def phone_is_verified(
        self, *, phone: str, plan_id: int, branch_id: int, now: datetime
    ) -> bool:
        ...

    def create_phone_otp(
        self,
        *,
        phone: str,
        plan_id: int,
        branch_id: int,
        mac_address: str | None,
        code: str,
        expires_at: datetime,
    ) -> None:
        ...

    def verify_phone_otp(
        self,
        *,
        phone: str,
        plan_id: int,
        branch_id: int,
        code: str,
        now: datetime,
    ) -> bool:
        ...

    def create_handoff_token(
        self, *, voucher_id: int, expires_at: datetime
    ) -> str:
        ...

    def consume_handoff_token(
        self, *, token: str, voucher_id: int, now: datetime
    ) -> bool:
        ...

    def record_trial_claim(
        self,
        *,
        plan_id: int,
        branch_id: int,
        voucher_id: int,
        mac_address: str,
        phone: str,
        claimed_at: datetime,
        trial_expires_at: datetime | None = None,
        after_trial_policy: str = "CUT_OFF",
    ) -> None:
        ...

    def claim_by_code(
        self,
        *,
        code: str,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        """Atomically claim one specific voucher, or return None."""
        ...

    def claim_next_unused(
        self,
        *,
        plan_id: int,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        """Atomically claim any available voucher for a plan, or return None."""
        ...

    def used_session_seconds(self, username: str) -> int:
        """Total accounted session seconds for a RADIUS username."""
        ...

    def regenerate_switch_secret(
        self, voucher_id: int, *, now: datetime | None = None
    ) -> Voucher:
        """Rotate the per-voucher device-switch secret."""
        ...

    def record_switch_failure(
        self,
        voucher_id: int,
        *,
        now: datetime | None = None,
        max_attempts: int = 5,
        lock_seconds: int = 900,
    ) -> dict[str, Any]:
        """Count a wrong switch secret and lock after max attempts."""
        ...

    def clear_switch_failures(
        self, voucher_id: int, *, now: datetime | None = None
    ) -> None:
        """Reset switch-secret failed attempts after a successful check."""
        ...

    def backfill_switch_secrets(self) -> int:
        """Generate switch secrets for legacy rows missing one."""
        ...

    def active_session_nas_ips(self, username: str) -> list[str]:
        """Current open-session NAS IPs for a RADIUS username."""
        ...

    def mark_used(
        self,
        voucher_id: int,
        *,
        activated_at: datetime,
        expires_at: datetime,
        trial_expires_at: datetime | None = None,
    ) -> Voucher:
        """Transition LOCKED -> USED."""
        ...

    def release_lock(self, voucher_id: int) -> None:
        """Transition LOCKED -> UNUSED (rollback of a failed provisioning)."""
        ...

    def rebind_active_mac(
        self, voucher_id: int, *, active_mac: str, at: datetime
    ) -> Voucher:
        """Point a USED voucher at a new device after a successful CoA kick."""
        ...

    def set_last_switched_at(self, voucher_id: int, *, at: datetime) -> Voucher: ...

    def list_active_bindings(
        self, voucher_id: int
    ) -> list[VoucherDeviceBinding]: ...

    def count_active_bindings(self, voucher_id: int) -> int: ...

    def get_active_binding(
        self, voucher_id: int, mac_address: str
    ) -> VoucherDeviceBinding | None: ...

    def upsert_active_binding(
        self,
        voucher_id: int,
        branch_id: int,
        mac_address: str,
        at: datetime | None = None,
        bound_at: datetime | None = None,
        router_id: int | None = None,
        ip_address: str | None = None,
        seen_at: datetime | None = None,
        last_seen_at: datetime | None = None,
    ) -> VoucherDeviceBinding: ...

    def release_binding(
        self,
        voucher_id: int,
        mac_address: str | None = None,
        reason_or_time: Any = None,
        *,
        released_at: datetime | None = None,
        reason: str | None = None,
        now: datetime | None = None,
        binding_id: int | None = None,
    ) -> bool: ...

    def release_binding_by_mac(
        self,
        voucher_id: int,
        mac_address: str,
        *,
        released_at: datetime,
        reason: str,
    ) -> bool: ...

    def release_all_bindings(
        self,
        voucher_id: int,
        *,
        released_at: datetime,
        reason: str,
    ) -> int: ...

    def reconcile_bindings(
        self,
        voucher_id: int,
        live_sessions: Sequence[Any] | None = None,
        *,
        branch_id: int | None = None,
        at: datetime | None = None,
    ) -> list[VoucherDeviceBinding]: ...

    def acquire_switch_lock(
        self, voucher_id: int, *, timeout_seconds: int = 5
    ) -> bool: ...

    def release_switch_lock(self, voucher_id: int) -> None: ...

    def void(self, voucher_id: int, *, voided_at: datetime) -> Voucher:
        """Transition UNUSED/LOCKED -> VOID."""
        ...
