"""SQLAlchemy implementation of `VoucherRepository`.

Every claim is an atomic database operation; nothing here relies on a
read-then-write race staying benign.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel
from app.sessions.domain.services.usage import usage_seconds, usage_totals
from app.sessions.infrastructure.persistence.sqlalchemy.voucher_usage_repo import (
    SqlAlchemyVoucherUsageRepository,
)
from app.shared.clock import utcnow
from app.shared.crypto import get_secret_box
from app.vouchers.domain.entities.voucher import BillingCycle, Voucher, VoucherStatus
from app.vouchers.domain.entities.voucher_batch import VoucherBatch
from app.vouchers.domain.entities.voucher_device_binding import (
    ACTIVE,
    RELEASED,
    VoucherDeviceBinding,
)
from app.vouchers.domain.exceptions import (
    TrialAlreadyClaimed,
    VoucherLocked,
    VoucherNotFound,
    VoucherNotVoidable,
)
from app.vouchers.domain.value_objects.mac_address import MacAddress
from app.vouchers.domain.value_objects.switch_secret import (
    generate_switch_secret,
)
from app.vouchers.domain.value_objects.voucher_code import VoucherCode
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadReplyModel,
    RadUserGroupModel,
    TrialClaimModel,
    TrialPhoneOtpModel,
    VoucherBatchModel,
    VoucherDeviceBindingModel,
    VoucherHandoffTokenModel,
    VoucherModel,
    VoucherTransactionModel,
)

logger = logging.getLogger(__name__)

# Retention predicate: a voucher with an open accounting session is still on
# (or just left) a router - never delete it.
_NO_OPEN_SESSION_SQL = (
    "NOT EXISTS (SELECT 1 FROM radacct r WHERE r.username IN "
    "(COALESCE(vouchers.radius_username, vouchers.hidden_username), "
    "vouchers.hidden_username) AND r.acctstoptime IS NULL)"
)
_HAS_OPEN_SESSION_SQL = (
    "EXISTS (SELECT 1 FROM radacct r WHERE r.username IN "
    "(COALESCE(vouchers.radius_username, vouchers.hidden_username), "
    "vouchers.hidden_username) AND r.acctstoptime IS NULL)"
)


class SqlAlchemyVoucherRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def commit(self) -> None:
        """Commit the current transaction (used while holding switch lock)."""
        self._session.commit()

    def rollback(self) -> None:
        """Rollback the current transaction after a failed switch."""
        self._session.rollback()

    # ----------------------------------------------------------- mutations --
    def add_batch(
        self, batch: VoucherBatch, vouchers: list[Voucher]
    ) -> tuple[VoucherBatch, list[Voucher]]:
        now = utcnow()
        batch_model = VoucherBatchModel(
            branch_id=batch.branch_id,
            plan_id=batch.plan_id,
            quantity=batch.quantity,
            name=batch.name,
            created_by=batch.created_by,
            created_at=now,
            updated_at=now,
        )
        self._session.add(batch_model)
        self._session.flush()

        batch.id = batch_model.id
        batch.created_at = now

        models = []
        for voucher in vouchers:
            voucher.batch_id = batch_model.id
            voucher.created_at = now
            voucher.updated_at = now
            if voucher.switch_secret_regenerated_at is None:
                voucher.switch_secret_regenerated_at = now
            models.append(
                VoucherModel(
                    branch_id=voucher.branch_id,
                    batch_id=batch_model.id,
                    plan_id=voucher.plan_id,
                    code=voucher.code.value,
                    hidden_username=voucher.radius_username or voucher.code.value,
                    radius_username=voucher.radius_username,
                    radius_password_encrypted=(
                        get_secret_box().encrypt(voucher.radius_password)
                        if voucher.radius_password
                        else None
                    ),
                    status=voucher.status,
                    mac_address=None,
                    switch_secret="",
                    switch_secret_enc=(
                        get_secret_box().encrypt(voucher.switch_secret)
                        if voucher.switch_secret
                        else None
                    ),
                    switch_secret_regenerated_at=(
                        voucher.switch_secret_regenerated_at or now
                    ),
                    switch_failed_attempts=0,
                    switch_locked_until=None,
                    trial_expires_at=voucher.trial_expires_at,
                    deactivated_at=voucher.deactivated_at,
                    after_trial_policy=voucher.after_trial_policy,
                    billing_cycle=voucher.billing_cycle.value,
                    duration=voucher.duration,
                    expiry_days=voucher.expiry_days,
                    upload_speed_mbps=voucher.upload_speed_mbps,
                    download_speed_mbps=voucher.download_speed_mbps,
                    max_devices=voucher.max_devices,
                    plan_type=voucher.plan_type.value,
                    idle_timeout_minutes=voucher.idle_timeout_minutes,
                    data_limit_gb=voucher.data_limit_gb,
                    burst_enabled=voucher.burst_enabled,
                    burst_multiplier=voucher.burst_multiplier,
                    burst_upload_mbps=voucher.burst_upload_mbps,
                    burst_download_mbps=voucher.burst_download_mbps,
                    burst_threshold_upload_mbps=(
                        voucher.burst_threshold_upload_mbps
                    ),
                    burst_threshold_download_mbps=(
                        voucher.burst_threshold_download_mbps
                    ),
                    burst_time_seconds=voucher.burst_time_seconds,
                    fup_enabled=voucher.fup_enabled,
                    fup_trigger_gb=voucher.fup_trigger_gb,
                    fup_reduced_upload_mbps=voucher.fup_reduced_upload_mbps,
                    fup_reduced_download_mbps=voucher.fup_reduced_download_mbps,
                    fup_throttled_at=voucher.fup_throttled_at,
                    created_at=now,
                    updated_at=now,
                )
            )

        self._session.add_all(models)
        self._session.flush()
        for voucher, model in zip(vouchers, models, strict=True):
            voucher.id = model.id

        return batch, vouchers

    def _usage_snapshot_for_username(self, username: str):
        """Resolve any voucher username form, then read its canonical usage."""
        if not username:
            return None
        voucher_id = self._session.execute(
            text(
                """
                SELECT id
                  FROM vouchers
                 WHERE hidden_username = :username
                    OR radius_username = :username
                    OR code = :username
                 ORDER BY id DESC
                 LIMIT 1
                """
            ),
            {"username": username},
        ).scalar_one_or_none()
        if voucher_id is None:
            return None
        return SqlAlchemyVoucherUsageRepository(session=self._session).read(
            int(voucher_id)
        )

    def used_session_seconds(self, username: str) -> int:
        """Total accounted session seconds for a RADIUS username/alias."""
        snapshot = self._usage_snapshot_for_username(username)
        return usage_seconds(snapshot) if snapshot is not None else 0

    def used_data_bytes(self, username: str) -> int:
        """Total accounted bytes (in + out) for a RADIUS username/alias."""
        snapshot = self._usage_snapshot_for_username(username)
        if snapshot is None:
            return 0
        return usage_totals(snapshot, current_mac=None).bytes_used

    def active_session_nas_ips(self, username: str) -> list[str]:
        """Current open-session NAS IPs for a RADIUS username/alias."""
        snapshot = self._usage_snapshot_for_username(username)
        if snapshot is None:
            return []
        return sorted(
            {
                row.nas_ip
                for row in snapshot.open_by_mac.values()
                if row.nas_ip
            }
        )

    def mark_used(
        self,
        voucher_id: int,
        *,
        activated_at: datetime,
        expires_at: datetime,
        trial_expires_at: datetime | None = None,
    ) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status == VoucherStatus.LOCKED,
            )
            .values(
                status=VoucherStatus.USED,
                used_at=activated_at,
                expires_at=expires_at,
                trial_expires_at=trial_expires_at,
                updated_at=activated_at,
            )
        )
        if result.rowcount != 1:
            raise VoucherLocked("The voucher is no longer locked for activation.")
        return self._fresh(voucher_id)

    def release_lock(self, voucher_id: int) -> None:
        self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status == VoucherStatus.LOCKED,
            )
            .values(
                status=VoucherStatus.UNUSED,
                mac_address=None,
                locked_at=None,
                updated_at=utcnow(),
            )
        )

    def rebind_active_mac(
        self, voucher_id: int, *, active_mac: str, at: datetime
    ) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status.in_(
                    [VoucherStatus.USED, VoucherStatus.IN_USE]
                ),
            )
            .values(mac_address=active_mac, updated_at=at)
        )
        if result.rowcount != 1:
            raise VoucherNotFound()
        return self._fresh(voucher_id)

    def set_last_switched_at(self, voucher_id: int, *, at: datetime) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .values(last_switched_at=at, updated_at=at)
        )
        if result.rowcount != 1:
            raise VoucherNotFound()
        return self._fresh(voucher_id)

    # ------------------------------------------- multi-device bindings -----
    def list_active_bindings(self, voucher_id: int) -> list[VoucherDeviceBinding]:
        rows = self._session.execute(
            select(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
            .order_by(
                VoucherDeviceBindingModel.bound_at.asc(),
                VoucherDeviceBindingModel.id.asc(),
            )
        ).scalars().all()
        return [_binding_to_entity(row) for row in rows]

    def count_active_bindings(self, voucher_id: int) -> int:
        value = self._session.execute(
            select(func.count())
            .select_from(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
        ).scalar_one()
        return int(value or 0)

    def get_active_binding(
        self, voucher_id: int, mac_address: str
    ) -> VoucherDeviceBinding | None:
        normalized = str(mac_address).upper()
        row = self._session.execute(
            select(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.mac_address == normalized,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
            .order_by(VoucherDeviceBindingModel.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        return _binding_to_entity(row) if row is not None else None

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
    ) -> VoucherDeviceBinding:
        at = at or utcnow()
        seen_at = seen_at or last_seen_at
        normalized = str(mac_address).upper()
        row = self._session.execute(
            select(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.mac_address == normalized,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
            .order_by(VoucherDeviceBindingModel.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            row = VoucherDeviceBindingModel(
                voucher_id=voucher_id,
                branch_id=branch_id,
                mac_address=normalized,
                state=ACTIVE,
                router_id=router_id,
                ip_address=ip_address,
                bound_at=bound_at or at,
                last_seen_at=seen_at or at,
                created_at=at,
                updated_at=at,
            )
            self._session.add(row)
        else:
            row.branch_id = branch_id
            if router_id is not None:
                row.router_id = router_id
            if ip_address is not None:
                row.ip_address = ip_address
            if seen_at is not None:
                row.last_seen_at = seen_at
            row.updated_at = at
        self._session.flush()
        return _binding_to_entity(row)

    def touch_bindings(
        self, voucher_id: int, min_seen_at: datetime
    ) -> None:
        """Touch active bindings to keep lifecycle timestamps fresh."""
        self._session.execute(
            update(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
            .values(updated_at=min_seen_at)
        )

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
    ) -> bool:
        """Release one active binding.

        Supports `release_binding(voucher_id, mac, released_at=..., reason=...)`,
        `release_binding(binding_id, reason=..., now=...)`, and the positional
        `release_binding(binding_id, reason, now)` form.
        """
        if mac_address is not None and ":" not in str(mac_address):
            if reason is None:
                reason = str(mac_address)
            mac_address = None
            binding_id = int(voucher_id)
            if isinstance(reason_or_time, datetime):
                now = now or reason_or_time
        elif reason_or_time is not None:
            if isinstance(reason_or_time, datetime):
                now = now or reason_or_time
            elif reason is None:
                reason = str(reason_or_time)
        released_at = released_at or now or utcnow()
        reason_value = str(reason or "RELEASED")[:32]
        if binding_id is None and mac_address is None:
            binding_id = int(voucher_id)
        if binding_id is not None:
            result = self._session.execute(
                update(VoucherDeviceBindingModel)
                .where(
                    VoucherDeviceBindingModel.id == int(binding_id),
                    VoucherDeviceBindingModel.state == ACTIVE,
                )
                .values(
                    state=RELEASED,
                    released_at=released_at,
                    release_reason=reason_value,
                    updated_at=released_at,
                )
            )
        else:
            normalized = str(mac_address).upper()
            result = self._session.execute(
                update(VoucherDeviceBindingModel)
                .where(
                    VoucherDeviceBindingModel.voucher_id == voucher_id,
                    VoucherDeviceBindingModel.mac_address == normalized,
                    VoucherDeviceBindingModel.state == ACTIVE,
                )
                .values(
                    state=RELEASED,
                    released_at=released_at,
                    release_reason=reason_value,
                    updated_at=released_at,
                )
            )
        self._session.flush()
        return bool(result.rowcount)

    def release_binding_by_mac(
        self,
        voucher_id: int,
        mac_address: str,
        *,
        released_at: datetime,
        reason: str,
    ) -> bool:
        return self.release_binding(
            voucher_id,
            mac_address,
            released_at=released_at,
            reason=reason,
        )

    def release_all_bindings(
        self,
        voucher_id: int,
        *,
        released_at: datetime,
        reason: str,
    ) -> int:
        result = self._session.execute(
            update(VoucherDeviceBindingModel)
            .where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.state == ACTIVE,
            )
            .values(
                state=RELEASED,
                released_at=released_at,
                release_reason=str(reason)[:32],
                updated_at=released_at,
            )
        )
        self._session.flush()
        return int(result.rowcount or 0)

    def reconcile_bindings(
        self,
        voucher_id: int,
        live_sessions: Sequence[Any] | None = None,
        *,
        branch_id: int | None = None,
        at: datetime | None = None,
    ) -> list[VoucherDeviceBinding]:
        """Make ACTIVE bindings match router-authoritative live MACs.

        A router that reports no live sessions reconciles every active binding
        away (release reason STALE). Live MACs are upserted as ACTIVE.
        """
        at = at or utcnow()
        if branch_id is None:
            voucher = self.get(voucher_id)
            branch_id = int(voucher.branch_id) if voucher is not None else 0
        live_by_mac: dict[str, dict[str, Any]] = {}
        for item in live_sessions or ():
            if isinstance(item, str):
                raw_mac = item
                ip_address = None
                router_id = None
                last_seen_at = None
            elif isinstance(item, dict):
                raw_mac = item.get("mac_address") or item.get("mac")
                ip_address = item.get("ip_address") or item.get("address")
                router_id = item.get("router_id")
                last_seen_at = item.get("last_seen_at")
            else:
                raw_mac = getattr(item, "mac_address", None) or getattr(
                    item, "mac", None
                )
                ip_address = getattr(item, "ip_address", None) or getattr(
                    item, "address", None
                )
                router_id = getattr(item, "router_id", None)
                last_seen_at = getattr(item, "last_seen_at", None)
            if not raw_mac:
                continue
            mac = str(raw_mac).upper()
            live_by_mac[mac] = {
                "ip_address": ip_address,
                "router_id": router_id,
                "last_seen_at": last_seen_at,
            }

        existing = self.list_active_bindings(voucher_id)
        existing_macs = {binding.mac_address.upper(): binding for binding in existing}
        for mac in existing_macs:
            if mac not in live_by_mac:
                self.release_binding_by_mac(
                    voucher_id,
                    mac,
                    released_at=at,
                    reason="STALE",
                )

        for mac, details in live_by_mac.items():
            obs = details.get("last_seen_at") or at
            self.upsert_active_binding(
                voucher_id=voucher_id,
                branch_id=branch_id,
                mac_address=mac,
                at=at,
                bound_at=(existing_macs[mac].bound_at if mac in existing_macs else at),
                router_id=details.get("router_id"),
                ip_address=details.get("ip_address"),
                seen_at=obs,
            )
        return self.list_active_bindings(voucher_id)

    # ---------------------------------------------- switch advisory lock ---
    @staticmethod
    def _switch_lock_name(voucher_id: int) -> str:
        return f"switch:{int(voucher_id)}"[:64]

    def acquire_switch_lock(
        self, voucher_id: int, *, timeout_seconds: int = 5
    ) -> bool:
        acquired = self._session.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {
                "name": self._switch_lock_name(voucher_id),
                "timeout": max(0, int(timeout_seconds)),
            },
        ).scalar_one()
        return int(acquired or 0) == 1

    def release_switch_lock(self, voucher_id: int) -> None:
        try:
            self._session.execute(
                text("SELECT RELEASE_LOCK(:name)"),
                {"name": self._switch_lock_name(voucher_id)},
            )
        except Exception:  # noqa: BLE001 - connection close frees it anyway
            logger.warning("Could not release switch lock for voucher %s", voucher_id)

    def void(self, voucher_id: int, *, voided_at: datetime) -> Voucher:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.id == voucher_id,
                VoucherModel.status.in_(
                    [VoucherStatus.UNUSED, VoucherStatus.LOCKED]
                ),
            )
            .values(
                status=VoucherStatus.VOID,
                voided_at=voided_at,
                updated_at=voided_at,
            )
        )
        if result.rowcount == 1:
            return self._fresh(voucher_id)

        existing = self._session.get(VoucherModel, voucher_id)
        if existing is None:
            raise VoucherNotFound()
        if existing.status == VoucherStatus.VOID:
            return _to_entity(existing)
        raise VoucherNotVoidable()

    # ------------------------------------------------------------- claims ---
    def claim_by_code(
        self,
        *,
        code: str,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        result = self._session.execute(
            update(VoucherModel)
            .where(
                VoucherModel.code == code,
                or_(
                    VoucherModel.status == VoucherStatus.UNUSED,
                    and_(
                        VoucherModel.status == VoucherStatus.LOCKED,
                        VoucherModel.locked_at < stale_before,
                    ),
                ),
                or_(
                    VoucherModel.mac_address.is_(None),
                    VoucherModel.mac_address == mac_address,
                ),
            )
            .values(
                status=VoucherStatus.LOCKED,
                mac_address=mac_address,
                locked_at=locked_at,
                updated_at=locked_at,
            )
        )
        if result.rowcount != 1:
            return None
        return self._fresh_by_code(code)

    def claim_next_unused(
        self,
        *,
        plan_id: int,
        mac_address: str,
        locked_at: datetime,
        stale_before: datetime,
    ) -> Voucher | None:
        model = self._session.execute(
            select(VoucherModel)
            .where(
                VoucherModel.plan_id == plan_id,
                or_(
                    VoucherModel.status == VoucherStatus.UNUSED,
                    and_(
                        VoucherModel.status == VoucherStatus.LOCKED,
                        VoucherModel.locked_at < stale_before,
                    ),
                ),
            )
            .order_by(VoucherModel.id.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        ).scalar_one_or_none()

        if model is None:
            return None

        model.status = VoucherStatus.LOCKED
        model.mac_address = mac_address
        model.locked_at = locked_at
        model.updated_at = locked_at
        self._session.flush()
        return _to_entity(model)

    # ------------------------------------------------------------ queries ---
    def get(self, voucher_id: int) -> Voucher | None:
        model = self._session.get(VoucherModel, voucher_id)
        return _to_entity(model) if model is not None else None

    def get_by_id(self, voucher_id: int) -> Voucher | None:
        model = self._session.get(VoucherModel, voucher_id)
        return _to_entity(model) if model is not None else None

    def get_by_code(self, code: str) -> Voucher | None:
        model = self._session.execute(
            select(VoucherModel).where(VoucherModel.code == code)
        ).scalar_one_or_none()
        return _to_entity(model) if model is not None else None

    def hidden_username_exists(self, hidden_username: str) -> bool:
        return (
            self._session.execute(
                select(VoucherModel.id).where(
                    VoucherModel.hidden_username == hidden_username
                )
            ).scalar_one_or_none()
            is not None
        )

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
    ) -> tuple[list[Voucher], int]:
        base_filters = _filters(
            branch_id=branch_id, plan_id=plan_id, status=status, batch_id=batch_id
        )
        term = str(search or "").strip()
        if term:
            rows = (
                self._session.execute(
                    select(VoucherModel)
                    .where(*base_filters)
                    .order_by(VoucherModel.id.desc())
                )
                .scalars()
                .all()
            )
            matched = self._filter_search(rows, term)
            total = len(matched)
            return matched[offset : offset + limit], int(total)
        total = self._session.execute(
            select(func.count()).select_from(VoucherModel).where(*base_filters)
        ).scalar_one()
        rows = (
            self._session.execute(
                select(VoucherModel)
                .where(*base_filters)
                .order_by(VoucherModel.id.desc())
                .offset(offset)
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [_to_entity(row) for row in rows], int(total)

    def list_for_export(
        self,
        *,
        branch_id: int | None,
        plan_id: int | None,
        status: VoucherStatus | None,
        batch_id: int | None,
        search: str | None = None,
        limit: int,
    ) -> list[Voucher]:
        base_filters = _filters(
            branch_id=branch_id, plan_id=plan_id, status=status, batch_id=batch_id
        )
        term = str(search or "").strip()
        rows = (
            self._session.execute(
                select(VoucherModel)
                .where(*base_filters)
                .order_by(VoucherModel.id.asc())
            )
            .scalars()
            .all()
        )
        if term:
            matched = self._filter_search(rows, term)
            return matched[:limit]
        return [_to_entity(row) for row in rows[:limit]]

    def _filter_search(
        self, rows: Sequence[VoucherModel], term: str
    ) -> list[Voucher]:
        """Filter vouchers by code, switch secret, batch name or plan name.

        Switch secrets are Fernet-encrypted in ``switch_secret_enc`` so they
        cannot be matched in SQL; filter the already-narrowed candidate set in
        Python after decrypting via ``_to_entity``.
        """
        entities = [_to_entity(row) for row in rows]
        if not entities:
            return []
        batch_names = self.batch_names(
            {item.batch_id for item in entities if item.batch_id is not None}
        )
        plan_ids = {item.plan_id for item in entities}
        plan_names: dict[int, str] = {}
        if plan_ids:
            plan_names = {
                int(plan_id): str(name)
                for plan_id, name in self._session.execute(
                    select(PlanModel.id, PlanModel.name).where(
                        PlanModel.id.in_(plan_ids)
                    )
                ).all()
            }
        raw = term.lower()
        compact = "".join(ch for ch in term.upper() if ch.isalnum())
        matched: list[Voucher] = []
        for entity in entities:
            batch_name = (batch_names.get(entity.batch_id) or "") if entity.batch_id else ""
            plan_name = plan_names.get(int(entity.plan_id), "") if entity.plan_id else ""
            code = str(entity.code.value or "").upper()
            secret = str(entity.switch_secret or "").upper()
            if raw and (
                raw in batch_name.lower()
                or raw in plan_name.lower()
                or raw in code.lower()
                or raw in secret.lower()
            ):
                matched.append(entity)
                continue
            if compact and (compact in code or compact in secret):
                matched.append(entity)
        return matched

    def batch_names(self, batch_ids: set[int]) -> dict[int, str]:
        if not batch_ids:
            return {}
        rows = self._session.execute(
            select(VoucherBatchModel.id, VoucherBatchModel.name).where(
                VoucherBatchModel.id.in_(batch_ids)
            )
        ).all()
        return {int(batch_id): name for batch_id, name in rows if name}

    def summary(self) -> dict[str, int]:
        rows = self._session.execute(
            select(VoucherModel.status, func.count()).group_by(VoucherModel.status)
        ).all()
        counts = {str(status.value): int(count) for status, count in rows}
        return {
            "UNUSED": counts.get("UNUSED", 0),
            "LOCKED": counts.get("LOCKED", 0),
            "USED": counts.get("USED", 0),
            "IN_USE": counts.get("IN_USE", 0),
            "VOID": counts.get("VOID", 0),
            "EXPIRED": counts.get("EXPIRED", 0),
        }

    # ------------------------------------------------------- retention ------
    def code_seen_before(self, code: str) -> bool:
        """Whether the code already exists in the never-purged audit."""
        return (
            self._session.execute(
                select(VoucherTransactionModel.id)
                .where(VoucherTransactionModel.code == code)
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )

    def has_branch_trial_claim(self, *, branch_id: int, mac_address: str) -> bool:
        """Whether this MAC already claimed a free trial in the branch."""
        return (
            self._session.execute(
                select(TrialClaimModel.id)
                .where(
                    TrialClaimModel.branch_id == branch_id,
                    TrialClaimModel.mac_address == mac_address,
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )

    def purge_expired_before(
        self,
        cutoff: datetime,
        *,
        batch_size: int = 1000,
        max_batches: int = 50,
        dry_run: bool = False,
        void_cutoff: datetime | None = None,
    ) -> dict[str, Any]:
        """Delete terminal EXPIRED vouchers older than `cutoff`, in batches.

        Safety rules: only `EXPIRED` rows with `expired_at < cutoff` and no
        open `radacct` session are eligible. `trial_claims`,
        `voucher_transactions`, `transactions`, `radacct` and `radpostauth`
        are never touched. Each batch commits on its own so a large backlog
        never holds long locks.
        """
        batch_size = max(1, int(batch_size))
        max_batches = max(1, int(max_batches))
        skipped_open_sessions = int(
            self._session.execute(
                select(func.count())
                .select_from(VoucherModel)
                .where(
                    VoucherModel.status == VoucherStatus.EXPIRED,
                    VoucherModel.expired_at.is_not(None),
                    VoucherModel.expired_at < cutoff,
                    text(_HAS_OPEN_SESSION_SQL),
                )
            ).scalar_one()
            or 0
        )
        fup_targets: list[tuple[int, str]] = []

        expired = self._purge_old_vouchers(
            status=VoucherStatus.EXPIRED,
            age_column=VoucherModel.expired_at,
            cutoff=cutoff,
            batch_size=batch_size,
            max_batches=max_batches,
            dry_run=dry_run,
            fup_targets=fup_targets,
        )
        void = {
            "deleted": 0,
            "batches": 0,
            "radius_rows_removed": 0,
            "handoff_tokens_deleted": 0,
            "candidates": 0,
            "oldest_deleted_id": None,
            "newest_deleted_id": None,
        }
        if void_cutoff is not None:
            void = self._purge_old_vouchers(
                status=VoucherStatus.VOID,
                age_column=VoucherModel.voided_at,
                cutoff=void_cutoff,
                batch_size=batch_size,
                max_batches=max_batches,
                dry_run=dry_run,
                fup_targets=fup_targets,
            )
        oldest = [
            value
            for value in (expired["oldest_deleted_id"], void["oldest_deleted_id"])
            if value is not None
        ]
        newest = [
            value
            for value in (expired["newest_deleted_id"], void["newest_deleted_id"])
            if value is not None
        ]
        return {
            "deleted": int(expired["deleted"]) + int(void["deleted"]),
            "batches": int(expired["batches"]) + int(void["batches"]),
            "radius_rows_removed": int(expired["radius_rows_removed"])
            + int(void["radius_rows_removed"]),
            "skipped_open_sessions": skipped_open_sessions,
            "handoff_tokens_deleted": int(expired["handoff_tokens_deleted"])
            + int(void["handoff_tokens_deleted"]),
            "oldest_deleted_id": min(oldest) if oldest else None,
            "newest_deleted_id": max(newest) if newest else None,
            "void_deleted": int(void["deleted"]),
            "candidates": int(expired["candidates"]) + int(void["candidates"]),
            "dry_run": bool(dry_run),
            "fup_targets": fup_targets,
        }

    def _purge_old_vouchers(
        self,
        *,
        status: VoucherStatus,
        age_column: Any,
        cutoff: datetime,
        batch_size: int,
        max_batches: int,
        dry_run: bool,
        fup_targets: list[tuple[int, str]],
    ) -> dict[str, Any]:
        deleted = batches = radius_rows_removed = handoff_tokens_deleted = 0
        candidates = 0
        oldest_id: int | None = None
        newest_id: int | None = None
        last_id = 0
        for _ in range(max_batches):
            rows = self._session.execute(
                select(
                    VoucherModel.id,
                    VoucherModel.branch_id,
                    VoucherModel.radius_username,
                    VoucherModel.hidden_username,
                )
                .where(
                    VoucherModel.status == status,
                    age_column.is_not(None),
                    age_column < cutoff,
                    VoucherModel.id > last_id,
                    text(_NO_OPEN_SESSION_SQL),
                )
                .order_by(VoucherModel.id.asc())
                .limit(batch_size)
            ).all()
            if not rows:
                break
            batches += 1
            ids = [int(row.id) for row in rows]
            last_id = ids[-1]
            candidates += len(ids)
            if oldest_id is None:
                oldest_id = ids[0]
            newest_id = ids[-1]
            if dry_run:
                continue
            usernames = sorted(
                {
                    str(row.radius_username or row.hidden_username)
                    for row in rows
                }
                | {str(row.hidden_username) for row in rows}
            )
            if usernames:
                for model in (RadCheckModel, RadReplyModel, RadUserGroupModel):
                    removed = self._session.execute(
                        delete(model).where(model.username.in_(usernames))
                    )
                    radius_rows_removed += int(removed.rowcount or 0)
            tokens = self._session.execute(
                delete(VoucherHandoffTokenModel).where(
                    VoucherHandoffTokenModel.voucher_id.in_(ids)
                )
            )
            handoff_tokens_deleted += int(tokens.rowcount or 0)
            self._session.execute(
                delete(VoucherDeviceBindingModel).where(
                    VoucherDeviceBindingModel.voucher_id.in_(ids)
                )
            )
            result = self._session.execute(
                delete(VoucherModel).where(
                    VoucherModel.id.in_(ids),
                    VoucherModel.status == status,
                )
            )
            deleted += int(result.rowcount or 0)
            for row in rows:
                fup_targets.append(
                    (
                        int(row.branch_id),
                        str(row.radius_username or row.hidden_username),
                    )
                )
            self._session.commit()
        return {
            "deleted": deleted,
            "batches": batches,
            "radius_rows_removed": radius_rows_removed,
            "handoff_tokens_deleted": handoff_tokens_deleted,
            "candidates": candidates,
            "oldest_deleted_id": oldest_id,
            "newest_deleted_id": newest_id,
        }

    def count_available(self, plan_id: int) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(VoucherModel)
                .where(
                    VoucherModel.plan_id == plan_id,
                    VoucherModel.status == VoucherStatus.UNUSED,
                )
            ).scalar_one()
        )

    # ------------------------------------------------------- trial claims ---
    def trial_claim_exists(
        self,
        *,
        plan_id: int,
        branch_id: int | None = None,
        mac_address: str,
        phone: str | None = None,
        exclude_voucher_id: int | None = None,
    ) -> bool:
        identity = [TrialClaimModel.mac_address == mac_address]
        if phone:
            identity.append(TrialClaimModel.phone == phone)
        conditions: list[Any] = [
            TrialClaimModel.plan_id == plan_id,
            or_(*identity),
        ]
        if branch_id is not None:
            conditions.append(TrialClaimModel.branch_id == branch_id)
        if exclude_voucher_id is not None:
            conditions.append(
                or_(
                    TrialClaimModel.voucher_id.is_(None),
                    TrialClaimModel.voucher_id != exclude_voucher_id,
                )
            )
        return (
            self._session.execute(
                select(TrialClaimModel.id).where(*conditions).limit(1)
            ).scalar_one_or_none()
            is not None
        )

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
        """Insert a trial claim before provisioning; unique keys are atomic."""
        try:
            with self._session.begin_nested():
                self._session.add(
                    TrialClaimModel(
                        plan_id=plan_id,
                        branch_id=branch_id,
                        voucher_id=voucher_id,
                        mac_address=mac_address,
                        phone=phone,
                        trial_expires_at=trial_expires_at,
                        after_trial_policy=after_trial_policy,
                        claimed_at=claimed_at,
                    )
                )
                self._session.flush()
        except IntegrityError as exc:
            raise TrialAlreadyClaimed() from exc

    def release_trial_claim(self, *, voucher_id: int) -> None:
        self._session.execute(
            delete(TrialClaimModel).where(TrialClaimModel.voucher_id == voucher_id)
        )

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
        self.reserve_trial_claim(
            plan_id=plan_id,
            branch_id=branch_id,
            voucher_id=voucher_id,
            mac_address=mac_address,
            phone=phone,
            claimed_at=claimed_at,
            trial_expires_at=trial_expires_at,
            after_trial_policy=after_trial_policy,
        )

    def count_trial_claims_since(
        self, *, plan_id: int, branch_id: int, since: datetime
    ) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(TrialClaimModel)
                .where(
                    TrialClaimModel.plan_id == plan_id,
                    TrialClaimModel.branch_id == branch_id,
                    TrialClaimModel.claimed_at >= since,
                )
            ).scalar_one()
        )

    def count_trial_claims_between(
        self,
        *,
        plan_id: int,
        branch_id: int,
        start: datetime,
        end: datetime,
        lock: bool = False,
    ) -> int:
        """Claims of one bucket inside the local calendar day.

        With `lock=True` the rows are read with `FOR UPDATE`, which turns the
        statement into a current read (it waits for, and then sees, a claim a
        concurrent request just committed) and pins the bucket until commit.
        The cap check then happens serialised under `acquire_trial_cap_lock`.
        """
        conditions = (
            TrialClaimModel.plan_id == plan_id,
            TrialClaimModel.branch_id == branch_id,
            TrialClaimModel.claimed_at >= start,
            TrialClaimModel.claimed_at < end,
        )
        if lock:
            rows = self._session.execute(
                select(TrialClaimModel.id)
                .where(*conditions)
                .with_for_update()
            ).all()
            return len(rows)
        return int(
            self._session.execute(
                select(func.count())
                .select_from(TrialClaimModel)
                .where(*conditions)
            ).scalar_one()
        )

    def trial_claims_by_plan(
        self,
        *,
        plan_ids: Sequence[int],
        start: datetime,
        end: datetime,
    ) -> dict[tuple[int, int], int]:
        ids = [int(plan_id) for plan_id in plan_ids]
        if not ids:
            return {}
        rows = self._session.execute(
            select(
                TrialClaimModel.plan_id,
                TrialClaimModel.branch_id,
                func.count(),
            )
            .where(
                TrialClaimModel.plan_id.in_(ids),
                TrialClaimModel.claimed_at >= start,
                TrialClaimModel.claimed_at < end,
            )
            .group_by(TrialClaimModel.plan_id, TrialClaimModel.branch_id)
        ).all()
        return {
            (int(plan_id), int(branch_id)): int(count)
            for plan_id, branch_id, count in rows
        }

    # ---------------------------------------------- trial cap advisory lock --
    @staticmethod
    def _trial_lock_name(*, plan_id: int, branch_id: int, day: str) -> str:
        # MySQL GET_LOCK names are limited to 64 characters.
        return f"trial-cap:{int(plan_id)}:{int(branch_id)}:{day}"[:64]

    def acquire_trial_cap_lock(
        self,
        *,
        plan_id: int,
        branch_id: int,
        day: str,
        timeout_seconds: int = 10,
    ) -> bool:
        name = self._trial_lock_name(
            plan_id=plan_id, branch_id=branch_id, day=day
        )
        acquired = self._session.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": name, "timeout": max(0, int(timeout_seconds))},
        ).scalar_one()
        return int(acquired or 0) == 1

    def release_trial_cap_lock(
        self, *, plan_id: int, branch_id: int, day: str
    ) -> None:
        name = self._trial_lock_name(
            plan_id=plan_id, branch_id=branch_id, day=day
        )
        try:
            self._session.execute(
                text("SELECT RELEASE_LOCK(:name)"), {"name": name}
            )
        except Exception:  # noqa: BLE001 - the connection close frees it anyway
            logger.warning("Could not release the trial cap lock %s", name)

    def find_resumable_trial_voucher(
        self,
        *,
        plan_id: int,
        branch_id: int | None = None,
        mac_address: str,
        phone: str | None = None,
        now: datetime | None = None,
    ) -> Voucher | None:
        """The still-active trial voucher behind an existing claim, if any.

        `trial_claim_exists` is True both for a genuine re-claim and for a
        previous attempt whose response was lost (slow RADIUS provisioning,
        network drop). In the second case the voucher is already bound to this
        device and still valid - resume it instead of rejecting.
        """
        now = now or utcnow()
        identity = [TrialClaimModel.mac_address == mac_address]
        if phone:
            identity.append(TrialClaimModel.phone == phone)
        conditions: list[Any] = [
            TrialClaimModel.plan_id == plan_id,
            or_(*identity),
            TrialClaimModel.voucher_id.is_not(None),
        ]
        if branch_id is not None:
            conditions.append(TrialClaimModel.branch_id == branch_id)
        claim = self._session.execute(
            select(TrialClaimModel)
            .where(*conditions)
            .order_by(TrialClaimModel.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if claim is None or claim.voucher_id is None:
            return None
        model = self._session.get(VoucherModel, claim.voucher_id)
        if model is None:
            return None
        if model.status not in (
            VoucherStatus.USED,
            VoucherStatus.IN_USE,
            VoucherStatus.LOCKED,
        ):
            return None
        if (model.mac_address or "") != mac_address:
            return None
        if model.deactivated_at is not None:
            return None
        deadline = (
            claim.trial_expires_at
            or model.trial_expires_at
            or model.expires_at
        )
        if deadline is not None and deadline <= now:
            return None
        return _to_entity(model)

    # ------------------------------------------------------- handoff/OTP ----
    def create_handoff_token(
        self, *, voucher_id: int, expires_at: datetime
    ) -> str:
        token = secrets.token_urlsafe(24)
        self._session.add(
            VoucherHandoffTokenModel(
                token=token,
                voucher_id=voucher_id,
                expires_at=expires_at,
            )
        )
        self._session.flush()
        return token

    def consume_handoff_token(
        self, *, token: str, voucher_id: int, now: datetime
    ) -> bool:
        result = self._session.execute(
            update(VoucherHandoffTokenModel)
            .where(
                VoucherHandoffTokenModel.token == token,
                VoucherHandoffTokenModel.voucher_id == voucher_id,
                VoucherHandoffTokenModel.used_at.is_(None),
                VoucherHandoffTokenModel.expires_at > now,
            )
            .values(used_at=now)
        )
        return result.rowcount == 1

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
        self._session.add(
            TrialPhoneOtpModel(
                phone=phone,
                plan_id=plan_id,
                branch_id=branch_id,
                mac_address=mac_address,
                code_hash=hashlib.sha256(code.encode()).hexdigest(),
                expires_at=expires_at,
            )
        )
        self._session.flush()

    def verify_phone_otp(
        self,
        *,
        phone: str,
        plan_id: int,
        branch_id: int,
        code: str,
        now: datetime,
    ) -> bool:
        code_hash = hashlib.sha256(code.encode()).hexdigest()
        row = self._session.execute(
            select(TrialPhoneOtpModel)
            .where(
                TrialPhoneOtpModel.phone == phone,
                TrialPhoneOtpModel.plan_id == plan_id,
                TrialPhoneOtpModel.branch_id == branch_id,
                TrialPhoneOtpModel.code_hash == code_hash,
                TrialPhoneOtpModel.expires_at > now,
                TrialPhoneOtpModel.verified_at.is_(None),
            )
            .order_by(TrialPhoneOtpModel.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            return False
        row.verified_at = now
        self._session.flush()
        return True

    def phone_is_verified(
        self, *, phone: str, plan_id: int, branch_id: int, now: datetime
    ) -> bool:
        row = self._session.execute(
            select(TrialPhoneOtpModel.id)
            .where(
                TrialPhoneOtpModel.phone == phone,
                TrialPhoneOtpModel.plan_id == plan_id,
                TrialPhoneOtpModel.branch_id == branch_id,
                TrialPhoneOtpModel.verified_at.is_not(None),
                TrialPhoneOtpModel.expires_at > now,
            )
            .limit(1)
        ).scalar_one_or_none()
        return row is not None

    # ------------------------------------------------- switch secret -------
    def regenerate_switch_secret(
        self, voucher_id: int, *, now: datetime | None = None
    ) -> Voucher:
        """Rotate a voucher's switch secret and clear any lockout state."""
        at = now or utcnow()
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .with_for_update()
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        secret = generate_switch_secret()
        model.switch_secret_enc = get_secret_box().encrypt(secret)
        model.switch_secret = ""
        model.switch_secret_regenerated_at = at
        model.switch_failed_attempts = 0
        model.switch_locked_until = None
        model.updated_at = at
        self._session.flush()
        return _to_entity(model)

    def record_switch_failure(
        self,
        voucher_id: int,
        *,
        now: datetime | None = None,
        max_attempts: int = 5,
        lock_seconds: int = 900,
    ) -> dict[str, Any]:
        """Increment failed switch-secret attempts and lock after the limit."""
        at = now or utcnow()
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .with_for_update()
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        locked_until = model.switch_locked_until
        if locked_until is not None and locked_until > at:
            return {
                "locked": True,
                "attempts": int(model.switch_failed_attempts or 0),
                "locked_until": locked_until,
            }
        attempts = int(model.switch_failed_attempts or 0) + 1
        if attempts >= max(1, int(max_attempts)):
            model.switch_failed_attempts = 0
            model.switch_locked_until = at + timedelta(
                seconds=max(1, int(lock_seconds))
            )
            locked = True
        else:
            model.switch_failed_attempts = attempts
            model.switch_locked_until = None
            locked = False
        model.updated_at = at
        self._session.flush()
        return {
            "locked": locked,
            "attempts": attempts,
            "locked_until": model.switch_locked_until,
        }

    def clear_switch_failures(
        self, voucher_id: int, *, now: datetime | None = None
    ) -> None:
        at = now or utcnow()
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .with_for_update()
        ).scalar_one_or_none()
        if model is None:
            return
        if (
            int(model.switch_failed_attempts or 0) == 0
            and model.switch_locked_until is None
        ):
            return
        model.switch_failed_attempts = 0
        model.switch_locked_until = None
        model.updated_at = at
        self._session.flush()

    def backfill_switch_secrets(self) -> int:
        """One-off idempotent backfill for legacy rows without a secret."""
        rows = self._session.execute(
            select(VoucherModel).where(
                or_(
                    VoucherModel.switch_secret_enc.is_(None),
                    VoucherModel.switch_secret_enc == "",
                ),
                or_(
                    VoucherModel.switch_secret.is_(None),
                    VoucherModel.switch_secret == "",
                ),
            )
        ).scalars().all()
        now = utcnow()
        for model in rows:
            secret = generate_switch_secret()
            model.switch_secret_enc = get_secret_box().encrypt(secret)
            model.switch_secret = ""
            if model.switch_secret_regenerated_at is None:
                model.switch_secret_regenerated_at = now
        if rows:
            self._session.flush()
        return len(rows)

    # ------------------------------------------------------------ internal --
    def _fresh(self, voucher_id: int) -> Voucher:
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.id == voucher_id)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        return _to_entity(model)

    def _fresh_by_code(self, code: str) -> Voucher:
        model = self._session.execute(
            select(VoucherModel)
            .where(VoucherModel.code == code)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if model is None:
            raise VoucherNotFound()
        return _to_entity(model)


def _filters(
    *,
    branch_id: int | None,
    plan_id: int | None,
    status: VoucherStatus | None,
    batch_id: int | None,
) -> list[Any]:
    """Row filters for the admin registry - every status is visible.

    EXPIRED vouchers (paid or trial) stay in the registry so counts, filters
    and table rows always reconcile.
    """
    filters: list[Any] = []
    if branch_id is not None:
        filters.append(VoucherModel.branch_id == branch_id)
    if plan_id is not None:
        filters.append(VoucherModel.plan_id == plan_id)
    if status is not None:
        filters.append(VoucherModel.status == status)
    if batch_id is not None:
        filters.append(VoucherModel.batch_id == batch_id)
    return filters


def _to_entity(model: VoucherModel) -> Voucher:
    status = (
        model.status
        if isinstance(model.status, VoucherStatus)
        else VoucherStatus(str(model.status))
    )
    radius_password = None
    if model.radius_password_encrypted:
        try:
            radius_password = get_secret_box().decrypt(
                model.radius_password_encrypted
            )
        except Exception:  # noqa: BLE001 - legacy/corrupt row; regenerate below
            radius_password = None
    switch_secret = None
    if model.switch_secret_enc:
        try:
            switch_secret = get_secret_box().decrypt(model.switch_secret_enc)
        except Exception:  # noqa: BLE001 - fall back to legacy plaintext
            switch_secret = None
    if not switch_secret and model.switch_secret:
        switch_secret = str(model.switch_secret)
    if switch_secret:
        switch_secret = switch_secret.strip().upper()
    else:
        # Legacy row that missed the SQL backfill: generate now so the row is
        # immediately usable. The owner of the transaction (admin request,
        # switch handler, claim, ...) persists the encrypted value on commit.
        switch_secret = generate_switch_secret()
        model.switch_secret_enc = get_secret_box().encrypt(switch_secret)
        model.switch_secret = ""
        if model.switch_secret_regenerated_at is None:
            model.switch_secret_regenerated_at = utcnow()
    return Voucher(
        id=model.id,
        code=VoucherCode(model.code),
        branch_id=model.branch_id,
        plan_id=model.plan_id,
        status=status,
        billing_cycle=BillingCycle(model.billing_cycle),
        duration=model.duration,
        expiry_days=int(model.expiry_days or 30),
        upload_speed_mbps=float(model.upload_speed_mbps),
        download_speed_mbps=float(model.download_speed_mbps),
        max_devices=model.max_devices,
        plan_type=model.plan_type or "PAID",
        after_trial_policy=model.after_trial_policy or "CUT_OFF",
        trial_expires_at=model.trial_expires_at,
        deactivated_at=model.deactivated_at,
        radius_username=model.radius_username,
        radius_password=radius_password,
        idle_timeout_minutes=model.idle_timeout_minutes,
        data_limit_gb=(
            float(model.data_limit_gb)
            if model.data_limit_gb is not None
            else None
        ),
        burst_enabled=bool(model.burst_enabled),
        burst_multiplier=model.burst_multiplier,
        burst_upload_mbps=(
            float(model.burst_upload_mbps)
            if model.burst_upload_mbps is not None
            else None
        ),
        burst_download_mbps=(
            float(model.burst_download_mbps)
            if model.burst_download_mbps is not None
            else None
        ),
        burst_threshold_upload_mbps=(
            float(model.burst_threshold_upload_mbps)
            if model.burst_threshold_upload_mbps is not None
            else None
        ),
        burst_threshold_download_mbps=(
            float(model.burst_threshold_download_mbps)
            if model.burst_threshold_download_mbps is not None
            else None
        ),
        burst_time_seconds=model.burst_time_seconds,
        fup_enabled=bool(model.fup_enabled),
        fup_trigger_gb=model.fup_trigger_gb,
        fup_reduced_upload_mbps=(
            float(model.fup_reduced_upload_mbps)
            if model.fup_reduced_upload_mbps is not None
            else None
        ),
        fup_reduced_download_mbps=(
            float(model.fup_reduced_download_mbps)
            if model.fup_reduced_download_mbps is not None
            else None
        ),
        fup_throttled_at=model.fup_throttled_at,
        batch_id=model.batch_id,
        active_mac=(
            MacAddress(model.mac_address) if model.mac_address else None
        ),
        locked_at=model.locked_at,
        used_at=model.used_at,
        voided_at=model.voided_at,
        expires_at=model.expires_at,
        last_switched_at=getattr(model, "last_switched_at", None),
        switch_secret=switch_secret,
        switch_secret_regenerated_at=getattr(
            model, "switch_secret_regenerated_at", None
        ),
        switch_failed_attempts=int(
            getattr(model, "switch_failed_attempts", 0) or 0
        ),
        switch_locked_until=getattr(model, "switch_locked_until", None),
        expired_at=model.expired_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _binding_to_entity(model: VoucherDeviceBindingModel) -> VoucherDeviceBinding:
    return VoucherDeviceBinding(
        id=model.id,
        voucher_id=model.voucher_id,
        branch_id=model.branch_id,
        mac_address=model.mac_address,
        state=model.state,
        router_id=model.router_id,
        ip_address=model.ip_address,
        bound_at=model.bound_at,
        released_at=model.released_at,
        release_reason=model.release_reason,
        last_seen_at=model.last_seen_at,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
