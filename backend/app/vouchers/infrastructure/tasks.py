"""Celery task: enforce Fair Usage Policy throttling for unlimited plans.

Every `FUP_CHECK_INTERVAL_SECONDS`, scan active USED vouchers whose snapshot
has FUP enabled and has not been throttled yet. Sum `radacct` octets for the
voucher's hidden RADIUS username; once the trigger is crossed, send a
CoA-Request on RADIUS_COA_PORT updating Mikrotik-Rate-Limit to the reduced
speed and persist `fup_throttled_at` plus the new reply/group attributes.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.branches.infrastructure.persistence.sqlalchemy.models import BranchModel
from app.celery.celery import celery
from app.core.config import get_settings
from app.devices.infrastructure.network.mikrotik_adapter import MikroTikAdapterFactory
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.finance.infrastructure.persistence.sqlalchemy.models import TransactionModel
from app.plans.infrastructure.persistence.sqlalchemy.models import PlanModel
from app.sessions.application.usage.voucher_usage_service import (
    VoucherUsageService,
)
from app.sessions.domain.entities.live_session import (
    ACTIVE as SESSION_ACTIVE,
)
from app.sessions.domain.entities.live_session import (
    IDLE as SESSION_IDLE,
)
from app.sessions.domain.entities.live_session import normalise_mac
from app.sessions.domain.services.session_service import SessionService
from app.sessions.domain.services.usage import (
    UsageTotals,
    latest_open_nas_ip,
    usage_seconds,
    usage_totals,
)
from app.sessions.infrastructure.network.mikrotik_session_adapter import (
    MikroTikSessionAdapterFactory,
)
from app.sessions.infrastructure.persistence.sqlalchemy.session_repo import (
    SqlAlchemySessionRepository,
)
from app.sessions.infrastructure.persistence.sqlalchemy.voucher_usage_repo import (
    SqlAlchemyVoucherUsageRepository,
)
from app.shared.clock import utcnow
from app.shared.persistence.base import session_scope
from app.shared.redis import get_redis
from app.shared.units import GIGABYTE_BYTES, gb_to_bytes
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.services.radius_limits import (
    format_rate_limit,
    total_limit_attributes,
)
from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
from app.vouchers.infrastructure.network.coa_verifier import RouterCoaVerifier
from app.vouchers.infrastructure.network.fup_live_usage import RouterFupLiveUsageReader
from app.vouchers.infrastructure.network.radius_provisioner import (
    radius_expiration,
)
from app.vouchers.infrastructure.network.routeros_binding import RouteroSTrialBinding
from app.vouchers.infrastructure.network.routeros_cap_queue import (
    RouteroSCapQueue,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadGroupReplyModel,
    RadReplyModel,
    RadUserGroupModel,
    TrialClaimModel,
    TrialPhoneOtpModel,
    VoucherDeviceBindingModel,
    VoucherHandoffTokenModel,
    VoucherModel,
)
from app.vouchers.infrastructure.persistence.sqlalchemy.voucher_repo import (
    SqlAlchemyVoucherRepository,
)

logger = logging.getLogger(__name__)

# All tasks that mutate radcheck/radreply/radgroupreply share this non-blocking
# lock so their transactions can never overlap and acquire InnoDB gap locks in
# opposite orders. The per-task key below is kept as a second guard for
# backward compatibility and self-overlap protection.
_RADIUS_REPLY_LOCK_KEY = "vouchers:radius-reply:lock"
_RADIUS_REPLY_LOCK_TTL_SECONDS = 300


def _acquire_radius_task_lock(
    redis: Any, *, own_key: str, ttl_seconds: int
) -> bool:
    """Acquire the shared RADIUS-write lock plus this task's own lock."""
    shared_ttl = max(int(ttl_seconds), _RADIUS_REPLY_LOCK_TTL_SECONDS)
    if not redis.set(
        _RADIUS_REPLY_LOCK_KEY, "1", nx=True, ex=shared_ttl
    ):
        return False
    try:
        own_acquired = bool(
            redis.set(own_key, "1", nx=True, ex=int(ttl_seconds))
        )
    except Exception:
        try:
            redis.delete(_RADIUS_REPLY_LOCK_KEY)
        except Exception:  # noqa: BLE001
            pass
        raise
    if not own_acquired:
        try:
            redis.delete(_RADIUS_REPLY_LOCK_KEY)
        except Exception:  # noqa: BLE001
            pass
        return False
    return True


def _release_radius_task_lock(redis: Any, own_key: str) -> None:
    """Release this task's lock, then the shared RADIUS-write lock."""
    for key in (own_key, _RADIUS_REPLY_LOCK_KEY):
        try:
            redis.delete(key)
        except Exception:  # noqa: BLE001 - lock TTL clears it anyway
            logger.warning("Could not release lock %s", key, exc_info=True)


def _voucher_sort_key(model: VoucherModel) -> tuple[str, int]:
    username = str(
        model.radius_username or model.hidden_username or ""
    ).lower()
    return (username, int(model.id or 0))


def _sorted_vouchers(vouchers: list[VoucherModel]) -> list[VoucherModel]:
    """Deterministic username order - prevents lock-order deadlocks."""
    return sorted(vouchers, key=_voucher_sort_key)


_LOCK_KEY = "vouchers:fup-check:lock"
_LOCK_TTL_SECONDS = 120


@celery.task(name="vouchers.enforce_fup", bind=True, max_retries=0)
def enforce_fup(self) -> dict[str, Any]:  # noqa: ANN001
    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis, own_key=_LOCK_KEY, ttl_seconds=_LOCK_TTL_SECONDS
    ):
        return {"skipped": "previous FUP check still running"}

    checked = throttled = failed = 0
    try:
        sender = PyradCoaSender()
        now = utcnow()
        settings = get_settings()
        with session_scope() as session:
            verifier = _build_coa_verifier(session)
            live_reader = _build_fup_live_reader(session)
            vouchers = (
                session.execute(
                    select(VoucherModel).where(
                        VoucherModel.status.in_(
                            [VoucherStatus.USED, VoucherStatus.IN_USE]
                        ),
                        VoucherModel.fup_enabled.is_(True),
                        VoucherModel.fup_throttled_at.is_(None),
                        VoucherModel.fup_trigger_gb.is_not(None),
                        VoucherModel.fup_reduced_upload_mbps.is_not(None),
                        VoucherModel.fup_reduced_download_mbps.is_not(None),
                        or_(
                            VoucherModel.expires_at.is_(None),
                            VoucherModel.expires_at > now,
                        ),
                    )
                )
                .scalars()
                .all()
            )
            vouchers = _sorted_vouchers(list(vouchers))
            checked = len(vouchers)
            for model in vouchers:
                snapshot = _canonical_snapshot(session, model)
                acct_nas_ip = (
                    latest_open_nas_ip(snapshot)
                    if snapshot is not None
                    else None
                )
                live = live_reader.read(
                    branch_id=model.branch_id,
                    username=model.hidden_username,
                    mac_address=model.mac_address,
                    device_ip=acct_nas_ip,
                )
                live_mac = (
                    normalise_mac(getattr(live, "mac_address", None))
                    or normalise_mac(model.mac_address)
                )
                live_in, live_out = _live_byte_pair(live)
                if snapshot is not None:
                    live_by_mac: dict[str, tuple[int, int]] = {}
                    if live.active:
                        live_key = live_mac or "live"
                        live_by_mac[live_key] = (live_in, live_out)
                    totals = usage_totals(
                        snapshot,
                        current_mac=live_mac,
                        live_by_mac=live_by_mac,
                    )
                elif live.active:
                    totals = UsageTotals(
                        bytes_in=live_in,
                        bytes_out=live_out,
                    )
                else:
                    totals = UsageTotals()
                used_bytes = totals.bytes_used
                # Live router counters are authoritative for the active session;
                # radacct is only the fallback when the router is unreachable.
                # Completed sessions + current live counters (never double
                # counted) so interim lag can not undercount the FUP trigger.
                # Do not target a stale/previous NAS when the live router says
                # this user has no active session.
                if live.reachable and not live.active:
                    continue
                nas_ip = live.device_ip if live.active else acct_nas_ip
                trigger_bytes = int(model.fup_trigger_gb or 0) * GIGABYTE_BYTES
                margin = max(0.01, min(1.0, float(settings.fup_safety_margin_ratio)))
                effective_trigger = max(1, int(trigger_bytes * margin))
                if used_bytes < effective_trigger or not nas_ip:
                    continue

                rate_limit = format_rate_limit(
                    float(model.fup_reduced_upload_mbps or 1),
                    float(model.fup_reduced_download_mbps or 1),
                )
                if not sender.change_rate_limit(
                    username=model.hidden_username,
                    device_ip=nas_ip,
                    rate_limit=rate_limit,
                ):
                    failed += 1
                    _report_coa_failure(
                        session=session,
                        redis=redis,
                        task=self,
                        model=model,
                        username=model.hidden_username,
                        device_ip=nas_ip,
                        rate_limit=rate_limit,
                        reason="CoA-Request was rejected or timed out",
                    )
                    continue
                if not verifier.verify_rate_limit(
                    branch_id=model.branch_id,
                    username=model.hidden_username,
                    rate_limit=rate_limit,
                    device_ip=nas_ip,
                    mac_address=model.mac_address,
                ):
                    failed += 1
                    _report_coa_failure(
                        session=session,
                        redis=redis,
                        task=self,
                        model=model,
                        username=model.hidden_username,
                        device_ip=nas_ip,
                        rate_limit=rate_limit,
                        reason="CoA-ACK not reflected in live router state",
                    )
                    continue

                _ensure_fallback_queue(
                    verifier=verifier,
                    model=model,
                    rate_limit=rate_limit,
                    device_ip=nas_ip,
                    live=live,
                )
                _update_radius_rate(
                    session,
                    username=model.hidden_username,
                    rate_limit=rate_limit,
                )
                model.fup_throttled_at = utcnow()
                throttled += 1
                # Release radreply/radgroupreply row locks per voucher.
                session.commit()

        return {"checked": checked, "throttled": throttled, "failed": failed}
    finally:
        _release_radius_task_lock(redis, _LOCK_KEY)


def _build_fup_live_reader(session: Session) -> RouterFupLiveUsageReader:
    """Construct the live `/ip/hotspot/active` counter reader."""
    return RouterFupLiveUsageReader(
        devices=SqlAlchemyDeviceRepository(session),
        adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
    )


def _ensure_fallback_queue(
    *,
    verifier: Any,
    model: VoucherModel,
    rate_limit: str,
    device_ip: str,
    live: Any,
) -> None:
    """Install a persistent simple-queue limit so reconnects start throttled."""
    ensure = getattr(verifier, "ensure_fallback_queue", None)
    target = getattr(live, "address", None)
    if not callable(ensure) or not target:
        return
    try:
        ensure(
            branch_id=model.branch_id,
            username=model.hidden_username,
            rate_limit=rate_limit,
            target=target,
            device_ip=device_ip,
        )
    except Exception:  # noqa: BLE001 - RADIUS reply remains the fallback
        logger.warning(
            "Could not install FUP fallback queue for %s",
            model.hidden_username,
            exc_info=True,
        )


def _build_coa_verifier(session: Session) -> RouterCoaVerifier:
    """Construct the live-state verifier; tests can monkeypatch this hook."""
    return RouterCoaVerifier(
        devices=SqlAlchemyDeviceRepository(session),
        adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
    )


def _report_coa_failure(
    *,
    session: Session,
    redis: Any,
    task: Any,
    model: VoucherModel,
    username: str,
    device_ip: str,
    rate_limit: str,
    reason: str,
) -> None:
    """Leave FUP state unchanged, raise an alert, and queue a bounded retry."""
    message = (
        f"FUP CoA did not apply for {username} on {device_ip} "
        f"(target {rate_limit}): {reason}."
    )
    logger.error(message)
    try:
        AlertService(repository=SqlAlchemyAlertRepository(session)).create_or_dedup(
            severity="WARNING",
            source="CoA Verification Failed",
            message=message[:512],
            branch_id=model.branch_id,
            dedup_key=f"coa:fup:{username}",
        )
    except Exception:  # noqa: BLE001 - alerting must not corrupt FUP state
        logger.warning("Could not record CoA failure alert", exc_info=True)
    try:
        if not getattr(getattr(task, "request", None), "is_eager", False):
            retry_key = f"vouchers:fup-retry:{model.id}"
            if redis.set(retry_key, "1", nx=True, ex=60):
                enforce_fup.apply_async(countdown=60)
    except Exception:  # noqa: BLE001 - periodic beat remains the fallback
        logger.warning("Could not queue FUP CoA retry", exc_info=True)


def _canonical_snapshot(
    session: Session, model: VoucherModel
):
    """Canonical identity resolution + one radacct read for a voucher."""
    if model.id is None:
        return None
    service = VoucherUsageService(
        SqlAlchemyVoucherUsageRepository(session=session)
    )
    return service.snapshot(int(model.id))


def _live_byte_pair(live: Any) -> tuple[int, int]:
    """Router's current-session (bytes-in, bytes-out) counters."""
    if hasattr(live, "bytes_in") or hasattr(live, "bytes_out"):
        return (
            max(0, int(getattr(live, "bytes_in", 0) or 0)),
            max(0, int(getattr(live, "bytes_out", 0) or 0)),
        )
    total = max(0, int(getattr(live, "total_bytes", 0) or 0))
    return 0, total


def _live_map_from_lives(lives: list[Any]) -> dict[str, tuple[int, int]]:
    """Map each active router session's MAC to its current byte counters."""
    live_by_mac: dict[str, tuple[int, int]] = {}
    for live in lives or []:
        mac = normalise_mac(
            getattr(live, "mac", None)
            or getattr(live, "mac_address", None)
        )
        if not mac:
            continue
        live_by_mac[mac] = _live_byte_pair(live)
    return live_by_mac


def _canonical_usage(
    session: Session,
    model: VoucherModel,
    lives: list[Any] | None = None,
) -> tuple[UsageTotals, Any]:
    """Voucher usage identical to admin Live Sessions and customer /status."""
    snapshot = _canonical_snapshot(session, model)
    if snapshot is None:
        return UsageTotals(), None
    live_by_mac = _live_map_from_lives(lives or [])
    if len(live_by_mac) == 1:
        focus_mac = next(iter(live_by_mac))
        totals = usage_totals(
            snapshot,
            current_mac=focus_mac,
            live_by_mac=live_by_mac,
        )
    elif live_by_mac:
        totals = usage_totals(
            snapshot,
            current_mac=None,
            live_by_mac=live_by_mac,
        )
    else:
        totals = usage_totals(snapshot, current_mac=None)
    return totals, snapshot


def _update_radius_rate(
    session: Session, *, username: str, rate_limit: str
) -> None:
    reply_result = session.execute(
        update(RadReplyModel)
        .where(
            RadReplyModel.username == username,
            RadReplyModel.attribute == "Mikrotik-Rate-Limit",
        )
        .values(value=rate_limit)
    )
    if reply_result.rowcount == 0:
        session.add(
            RadReplyModel(
                username=username,
                attribute="Mikrotik-Rate-Limit",
                op="=",
                value=rate_limit,
            )
        )

    groupname = session.execute(
        select(RadUserGroupModel.groupname).where(
            RadUserGroupModel.username == username
        )
    ).scalar_one_or_none()
    if not groupname:
        return
    group_result = session.execute(
        update(RadGroupReplyModel)
        .where(
            RadGroupReplyModel.groupname == groupname,
            RadGroupReplyModel.attribute == "Mikrotik-Rate-Limit",
        )
        .values(value=rate_limit)
    )
    if group_result.rowcount == 0:
        session.add(
            RadGroupReplyModel(
                groupname=groupname,
                attribute="Mikrotik-Rate-Limit",
                op="=",
                value=rate_limit,
            )
        )


# ---------------------------------------------------------------- trials ---
_TRIAL_LOCK_KEY = "vouchers:expire-trials:lock"
_TRIAL_LOCK_TTL_SECONDS = 120

# CHARGE: after the trial's hard expiry the account is deactivated and a
# PENDING charge transaction is raised. The voucher stays usable while the
# charge settles, then becomes terminally EXPIRED once this window elapses.
_CHARGE_WINDOW_SECONDS = 15 * 60
# RUN_DOWN: after trial expiry auth is removed and the live session is capped
# at 300 s; the voucher becomes terminally EXPIRED when that grace elapses.
_RUN_DOWN_GRACE_SECONDS = 300


@celery.task(name="vouchers.expire_trials", bind=True, max_retries=0)
def expire_trials(self) -> dict[str, Any]:  # noqa: ANN001
    """Apply each expired free trial's after-trial policy."""
    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis, own_key=_TRIAL_LOCK_KEY, ttl_seconds=_TRIAL_LOCK_TTL_SECONDS
    ):
        return {"skipped": "previous trial-expiry sweep still running"}

    expired = charged = run_down = failed = 0
    try:
        sender = PyradCoaSender()
        now = utcnow()
        charge_deadline = now - timedelta(seconds=_CHARGE_WINDOW_SECONDS)
        run_down_deadline = now - timedelta(seconds=_RUN_DOWN_GRACE_SECONDS)
        with session_scope() as session:
            devices = SqlAlchemyDeviceRepository(session)
            binding = RouteroSTrialBinding(
                devices=devices,
                adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
            )
            vouchers = (
                session.execute(
                    select(VoucherModel).where(
                        VoucherModel.status.in_(
                            [VoucherStatus.USED, VoucherStatus.IN_USE]
                        ),
                        VoucherModel.plan_type == "FREE_TRIAL",
                        VoucherModel.trial_expires_at.is_not(None),
                        VoucherModel.trial_expires_at <= now,
                        or_(
                            # Never expire before the voucher's actual hard
                            # expiry window has elapsed (guards against a stale
                            # trial_expires_at from an earlier claim/backfill).
                            VoucherModel.expires_at.is_(None),
                            VoucherModel.expires_at <= now,
                        ),
                        or_(
                            # First handling of an expired trial.
                            VoucherModel.deactivated_at.is_(None),
                            # CHARGE window elapsed (charge did not settle).
                            and_(
                                VoucherModel.after_trial_policy == "CHARGE",
                                VoucherModel.deactivated_at <= charge_deadline,
                            ),
                            # RUN_DOWN grace elapsed (session capped for 300 s).
                            and_(
                                VoucherModel.after_trial_policy == "RUN_DOWN",
                                VoucherModel.deactivated_at <= run_down_deadline,
                            ),
                        ),
                    )
                )
                .scalars()
                .all()
            )
            vouchers = _sorted_vouchers(list(vouchers))
            for model in vouchers:
                policy = str(model.after_trial_policy or "CUT_OFF").upper()
                username = model.radius_username or model.hidden_username
                if policy == "CHARGE" and model.deactivated_at is None:
                    _charge_trial(session, model, now)
                    charged += 1
                    session.commit()
                    continue
                if policy == "RUN_DOWN" and model.deactivated_at is None:
                    _run_down_trial(session, model, username, now=now)
                    run_down += 1
                    session.commit()
                    continue

                # CUT_OFF, or a CHARGE/RUN_DOWN grace window that has elapsed:
                # the voucher is terminal now - disconnect, strip, mark.
                active_nas = _active_nas_ip(session, username)
                device_ip = active_nas or _branch_device_ip(session, model.branch_id)
                disconnected = sender.disconnect(
                    username=username, device_ip=device_ip or ""
                )
                if active_nas and not disconnected:
                    failed += 1
                    continue

                macs = _active_binding_macs(
                    session, model.id, fallback=model.mac_address
                )
                _delete_radius_identity(session, username)
                _mark_expired(model, now)
                session.execute(
                    update(TrialClaimModel)
                    .where(TrialClaimModel.voucher_id == model.id)
                    .values(deactivated_at=now)
                )
                for mac in macs:
                    binding.unbind(
                        branch_id=model.branch_id,
                        mac_address=mac,
                        voucher_code=model.code,
                        remove_data_cap=model.data_limit_gb is not None,
                    )
                try:
                    binding.cleanup_voucher_tethering(
                        branch_id=model.branch_id, voucher_code=model.code
                    )
                except Exception:  # noqa: BLE001 - terminal expiry still wins
                    logger.warning(
                        "Anti-tethering cleanup failed for trial %s",
                        model.code,
                        exc_info=True,
                    )
                _release_voucher_bindings(session, model.id, now, "EXPIRED")
                session.commit()
                expired += 1

        return {
            "checked": len(vouchers),
            "expired": expired,
            "charged": charged,
            "run_down": run_down,
            "failed": failed,
        }
    finally:
        _release_radius_task_lock(redis, _TRIAL_LOCK_KEY)


def _active_binding_macs(
    session: Session,
    voucher_id: int | None,
    *,
    fallback: str | None = None,
) -> list[str]:
    macs: list[str] = []
    if voucher_id is not None:
        rows = session.execute(
            select(VoucherDeviceBindingModel.mac_address).where(
                VoucherDeviceBindingModel.voucher_id == voucher_id,
                VoucherDeviceBindingModel.state == "ACTIVE",
            )
        ).scalars().all()
        for raw in rows:
            value = str(raw or "").strip().upper()
            if value and value not in macs:
                macs.append(value)
    legacy = str(fallback or "").strip().upper()
    if legacy and legacy not in macs:
        macs.append(legacy)
    return macs


def _delete_calling_station_ids(
    session: Session, username: str, macs: list[str]
) -> None:
    wanted = sorted({str(mac).strip().upper() for mac in macs if mac})
    if not wanted:
        return
    session.execute(
        delete(RadCheckModel).where(
            RadCheckModel.username == username,
            RadCheckModel.attribute == "Calling-Station-Id",
            func.upper(RadCheckModel.value).in_(wanted),
        )
    )


def _release_voucher_bindings(
    session: Session, voucher_id: int | None, now: datetime, reason: str
) -> None:
    if voucher_id is None:
        return
    session.execute(
        update(VoucherDeviceBindingModel)
        .where(
            VoucherDeviceBindingModel.voucher_id == voucher_id,
            VoucherDeviceBindingModel.state == "ACTIVE",
        )
        .values(
            state="RELEASED",
            released_at=now,
            release_reason=str(reason)[:32],
            updated_at=now,
        )
    )


def _active_nas_ip(session: Session, username: str) -> str | None:
    row = session.execute(
        text(
            """
            SELECT nasipaddress
              FROM radacct
             WHERE username = :username
               AND acctstoptime IS NULL
             ORDER BY radacctid DESC
             LIMIT 1
            """
        ),
        {"username": username},
    ).scalar_one_or_none()
    return str(row) if row else None


def _branch_device_ip(session: Session, branch_id: int) -> str | None:
    value = session.execute(
        select(BranchModel.device_ip).where(BranchModel.id == branch_id)
    ).scalar_one_or_none()
    return str(value) if value else None


def _delete_radius_identity(session: Session, username: str) -> None:
    session.execute(delete(RadCheckModel).where(RadCheckModel.username == username))
    session.execute(delete(RadReplyModel).where(RadReplyModel.username == username))
    session.execute(
        delete(RadUserGroupModel).where(RadUserGroupModel.username == username)
    )


def _mark_expired(model: VoucherModel, now: datetime) -> None:
    """Terminal EXPIRED marker; fills both audit timestamps exactly once."""
    model.status = VoucherStatus.EXPIRED
    if model.deactivated_at is None:
        model.deactivated_at = now
    if model.expired_at is None:
        model.expired_at = now


def _run_down_trial(
    session: Session,
    model: VoucherModel,
    username: str,
    *,
    now: datetime | None = None,
) -> None:
    """Remove bypass auth and cap the remaining session, without deleting rows.

    `deactivated_at` marks the start of the grace window so the next sweep
    does not re-apply this every 30 s, and the voucher is expired once the
    grace has elapsed.
    """
    session.execute(
        delete(RadCheckModel).where(
            RadCheckModel.username == username,
            RadCheckModel.attribute == "Auth-Type",
        )
    )
    session.execute(
        update(RadReplyModel)
        .where(
            RadReplyModel.username == username,
            RadReplyModel.attribute == "Session-Timeout",
        )
        .values(value=str(_RUN_DOWN_GRACE_SECONDS))
    )
    if model.deactivated_at is None:
        model.deactivated_at = now or utcnow()


def _charge_trial(session: Session, model: VoucherModel, now) -> None:
    """Create a pending paid transaction and hide the expired trial."""
    claim = session.execute(
        select(TrialClaimModel)
        .where(TrialClaimModel.voucher_id == model.id)
        .order_by(TrialClaimModel.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    paid_plan = session.execute(
        select(PlanModel)
        .where(
            PlanModel.branch_id == model.branch_id,
            PlanModel.plan_type == "PAID",
            PlanModel.is_active.is_(True),
        )
        .order_by(PlanModel.price_minor.asc())
        .limit(1)
    ).scalar_one_or_none()
    plan_id = paid_plan.id if paid_plan is not None else model.plan_id
    amount = int(paid_plan.price_minor) if paid_plan is not None else 0
    session.add(
        TransactionModel(
            express_pay_ref=f"TRIAL-CHARGE-{model.id}-{uuid.uuid4().hex[:8].upper()}",
            amount_minor=amount,
            mac_address=model.mac_address,
            plan_id=plan_id,
            phone=claim.phone if claim is not None else None,
            status="PENDING",
        )
    )
    model.deactivated_at = now
    session.execute(
        update(TrialClaimModel)
        .where(TrialClaimModel.voucher_id == model.id)
        .values(deactivated_at=now)
    )


# ------------------------------------------------------- paid hard expiry ---
_PAID_EXPIRY_LOCK_KEY = "vouchers:expire-paid:lock"
_PAID_EXPIRY_LOCK_TTL_SECONDS = 120


@celery.task(name="vouchers.expire_paid", bind=True, max_retries=0)
def expire_paid(self) -> dict[str, Any]:  # noqa: ANN001
    """Expire paid vouchers whose hard expiry deadline has passed."""
    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis,
        own_key=_PAID_EXPIRY_LOCK_KEY,
        ttl_seconds=_PAID_EXPIRY_LOCK_TTL_SECONDS,
    ):
        return {"skipped": "previous paid-expiry sweep still running"}

    expired = failed = 0
    try:
        sender = PyradCoaSender()
        now = utcnow()
        with session_scope() as session:
            devices = SqlAlchemyDeviceRepository(session)
            binding = RouteroSTrialBinding(
                devices=devices,
                adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
            )
            vouchers = (
                session.execute(
                    select(VoucherModel).where(
                        VoucherModel.status.in_(
                            [VoucherStatus.USED, VoucherStatus.IN_USE]
                        ),
                        VoucherModel.plan_type != "FREE_TRIAL",
                        VoucherModel.expires_at.is_not(None),
                        VoucherModel.expires_at <= now,
                    )
                )
                .scalars()
                .all()
            )
            vouchers = _sorted_vouchers(list(vouchers))
            for model in vouchers:
                username = model.radius_username or model.hidden_username
                active_nas = _active_nas_ip(session, username)
                device_ip = active_nas or _branch_device_ip(session, model.branch_id)
                if active_nas and not sender.disconnect(
                    username=username, device_ip=device_ip or ""
                ):
                    failed += 1
                    continue
                macs = _active_binding_macs(
                    session, model.id, fallback=model.mac_address
                )
                _delete_radius_identity(session, username)
                _mark_expired(model, now)
                for mac in macs:
                    binding.unbind(
                        branch_id=model.branch_id,
                        mac_address=mac,
                        voucher_code=model.code,
                        remove_data_cap=model.data_limit_gb is not None,
                    )
                try:
                    binding.cleanup_voucher_tethering(
                        branch_id=model.branch_id, voucher_code=model.code
                    )
                except Exception:  # noqa: BLE001 - terminal expiry still wins
                    logger.warning(
                        "Anti-tethering cleanup failed for %s",
                        model.code,
                        exc_info=True,
                    )
                _release_voucher_bindings(session, model.id, now, "EXPIRED")
                expired += 1
                session.commit()

        return {"checked": len(vouchers), "expired": expired, "failed": failed}
    finally:
        _release_radius_task_lock(redis, _PAID_EXPIRY_LOCK_KEY)


# ------------------------------------------------- router reconciliation ---
_ENTITLEMENTS_LOCK_KEY = "vouchers:enforce-entitlements:lock"
_ENTITLEMENTS_LOCK_TTL_SECONDS = 120


@celery.task(
    name="vouchers.enforce_entitlements",
    bind=True,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=3,
)
def enforce_entitlements(self) -> dict[str, Any]:  # noqa: ANN001
    """Reconcile voucher state with the router and enforce exhausted limits.

    * A valid voucher with a live router session is ``IN_USE``; when the device
      is offline it falls back to ``USED`` so it can reconnect.
    * A live session whose remaining time is ``<= 0`` (allowance spent or hard
      expiry reached) is disconnected on the router (kick + CoA), its RADIUS
      identity removed, its ip-binding unbound and the voucher marked
      ``EXPIRED`` - traffic cannot continue on a 0s voucher.
    * Offline paid vouchers whose duration/expiry is used up are expired too.
    * RADIUS ``Session-Timeout`` / ``Expiration`` are refreshed to the remaining
      window so a fresh RADIUS login can never reset the allowance.
    """
    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis,
        own_key=_ENTITLEMENTS_LOCK_KEY,
        ttl_seconds=_ENTITLEMENTS_LOCK_TTL_SECONDS,
    ):
        return {"skipped": "previous entitlement sweep still running"}

    in_use = marked_used = expired = failed = 0
    checked = 0
    try:
        sender = PyradCoaSender()
        settings = get_settings()
        now = utcnow()
        with session_scope() as session:
            # Repair any legacy EXPIRED rows missing the retention timestamp so
            # the purge can age them on `expired_at` alone.
            session.execute(
                update(VoucherModel)
                .where(
                    VoucherModel.status == VoucherStatus.EXPIRED,
                    VoucherModel.expired_at.is_(None),
                )
                .values(
                    expired_at=func.coalesce(
                        VoucherModel.deactivated_at,
                        VoucherModel.expires_at,
                        VoucherModel.used_at,
                        VoucherModel.updated_at,
                        now,
                    )
                )
            )
            adapter_factory = MikroTikAdapterFactory.from_settings(settings)
            devices = SqlAlchemyDeviceRepository(session)
            binding = RouteroSTrialBinding(
                devices=devices,
                adapter_factory=adapter_factory,
            )
            cap_queue = _build_data_cap_queue(session)
            verifier = _build_coa_verifier(session)
            service = SessionService(
                devices=devices,
                vouchers=SqlAlchemySessionRepository(session),
                adapters=MikroTikSessionAdapterFactory(adapter_factory),
                max_idle_seconds=settings.live_session_max_idle_seconds,
                clock=utcnow,
            )
            try:
                overview = service.list()
            except Exception:  # noqa: BLE001 - DB sweep still runs offline
                logger.exception("Entitlement sweep could not read routers")
                overview = None

            live_by_code, live_by_username = _index_live_sessions(overview)

            vouchers = (
                session.execute(
                    select(VoucherModel).where(
                        VoucherModel.status.in_(
                            [
                                VoucherStatus.USED,
                                VoucherStatus.IN_USE,
                                VoucherStatus.EXPIRED,
                            ]
                        )
                    )
                )
                .scalars()
                .all()
            )
            vouchers = _sorted_vouchers(list(vouchers))
            checked = len(vouchers)
            handled: set[int] = set()

            for model in vouchers:
                if model.id is None:
                    continue
                username = model.radius_username or model.hidden_username
                lives = _voucher_live_sessions(
                    model.code, username, live_by_code, live_by_username
                )

                if (
                    overview is not None
                    and not lives
                    and model.status != VoucherStatus.EXPIRED
                ):
                    # Router reports no live session for any bound device: the
                    # DB permissions are stale and must not block future binds.
                    stale_macs = _active_binding_macs(session, model.id)
                    _release_voucher_bindings(session, model.id, now, "STALE")
                    _delete_calling_station_ids(session, username, stale_macs)
                    for stale_mac in stale_macs:
                        binding.unbind(
                            branch_id=model.branch_id,
                            mac_address=stale_mac,
                            voucher_code=model.code,
                            remove_data_cap=model.data_limit_gb is not None,
                        )

                if model.status == VoucherStatus.EXPIRED:
                    # EXPIRED is terminal: an on-router session that escaped
                    # the expiry sweep is kicked and stripped immediately.
                    if lives:
                        failed_lives: list[Any] = []
                        for live in lives:
                            if not _disconnect_live_session(
                                service=service,
                                sender=sender,
                                verifier=verifier,
                                session=session,
                                live=live,
                                username=username,
                                branch_id=model.branch_id,
                                devices=devices,
                                adapter_factory=adapter_factory,
                            ):
                                failed_lives.append(live)
                        macs = _active_binding_macs(
                            session, model.id, fallback=model.mac_address
                        )
                        _delete_radius_identity(session, username)
                        for mac in macs:
                            binding.unbind(
                                branch_id=model.branch_id,
                                mac_address=mac,
                                voucher_code=model.code,
                            )
                        if model.data_limit_gb is not None:
                            _remove_cap_queue(
                                cap_queue=cap_queue,
                                redis=redis,
                                model=model,
                            )
                        _release_voucher_bindings(
                            session, model.id, now, "EXPIRED"
                        )
                        if failed_lives:
                            failed += 1
                            for live in failed_lives:
                                target = getattr(live, "ip", None)
                                if target:
                                    _ensure_cap_queue(
                                        cap_queue=cap_queue,
                                        redis=redis,
                                        model=model,
                                        target=target,
                                        remaining_bytes=0,
                                        router_ip=getattr(
                                            live, "host_ip", None
                                        ),
                                    )
                                    _mark_cap_orphan(redis, model.code)
                    elif overview is not None and _has_cap_orphan(
                        redis, model.code
                    ):
                        _remove_cap_queue(
                            cap_queue=cap_queue, redis=redis, model=model
                        )
                    try:
                        binding.cleanup_voucher_tethering(
                            branch_id=model.branch_id, voucher_code=model.code
                        )
                    except Exception:  # noqa: BLE001 - cleanup is best effort
                        logger.warning(
                            "Anti-tethering cleanup failed for expired %s",
                            model.code,
                            exc_info=True,
                        )
                    handled.add(model.id)
                    session.commit()
                    continue

                if lives:
                    usage_totals_for_voucher, _ = _canonical_usage(
                        session, model, lives
                    )
                    used_bytes = usage_totals_for_voucher.bytes_used
                    remaining_values = [
                        live.remaining_seconds
                        for live in lives
                        if getattr(live, "remaining_seconds", None) is not None
                    ]
                    remaining = (
                        min(remaining_values) if remaining_values else None
                    )
                    data_exhausted = _data_exhausted(model, used_bytes)
                    # Trial after-trial policy (CHARGE / CUT_OFF / RUN_DOWN) is
                    # owned by `vouchers.expire_trials`; time exhaustion must
                    # not bypass that policy. Data caps are terminal for every
                    # plan type, including FREE_TRIAL / Free 1GB plans.
                    time_exhausted = (
                        model.plan_type != "FREE_TRIAL"
                        and remaining is not None
                        and remaining <= 0
                    )
                    if data_exhausted or time_exhausted:
                        all_disconnected = _terminate_exhausted(
                            session=session,
                            model=model,
                            lives=lives,
                            used_bytes=used_bytes,
                            reason=(
                                "data cap"
                                if data_exhausted
                                else "time allowance"
                            ),
                            sender=sender,
                            verifier=verifier,
                            service=service,
                            binding=binding,
                            cap_queue=cap_queue,
                            devices=devices,
                            adapter_factory=adapter_factory,
                            redis=redis,
                            now=now,
                        )
                        expired += 1
                        if not all_disconnected:
                            failed += 1
                        handled.add(model.id)
                        session.commit()
                        continue
                    if model.status != VoucherStatus.IN_USE:
                        model.status = VoucherStatus.IN_USE
                        in_use += 1
                    remaining_bytes = _remaining_cap_bytes_for(
                        model, used_bytes
                    )
                    _sync_radius_window(
                        session=session,
                        username=username,
                        remaining_seconds=remaining,
                        expires_at=model.expires_at,
                        remaining_bytes=remaining_bytes,
                    )
                    if remaining_bytes is not None:
                        for live in lives:
                            target = getattr(live, "ip", None)
                            if target:
                                _ensure_cap_queue(
                                    cap_queue=cap_queue,
                                    redis=redis,
                                    model=model,
                                    target=target,
                                    remaining_bytes=remaining_bytes,
                                    router_ip=getattr(live, "host_ip", None),
                                )
                    handled.add(model.id)
                # Commit each voucher's RADIUS/reply writes before moving on:
                # holding row/gap locks across the whole batch causes MySQL
                # deadlocks with provisioning/switch traffic.
                session.commit()

            for model in vouchers:
                if model.id in handled:
                    continue
                username = model.radius_username or model.hidden_username
                usage_totals_for_voucher, snapshot = _canonical_usage(
                    session, model, []
                )
                used = usage_seconds(snapshot) if snapshot is not None else 0
                used_bytes = usage_totals_for_voucher.bytes_used
                remaining = _remaining_seconds_for(model, used, now)
                data_exhausted = _data_exhausted(model, used_bytes)
                if model.plan_type == "FREE_TRIAL" and not data_exhausted:
                    # Time/after-trial policy belongs to `expire_trials`.
                    if model.status == VoucherStatus.IN_USE:
                        model.status = VoucherStatus.USED
                        marked_used += 1
                    session.commit()
                    continue
                time_exhausted = (
                    model.plan_type != "FREE_TRIAL"
                    and remaining is not None
                    and remaining <= 0
                )
                if data_exhausted or time_exhausted:
                    _expire_voucher(
                        session=session,
                        binding=binding,
                        model=model,
                        now=now,
                        cap_queue=cap_queue,
                        redis=redis,
                    )
                    expired += 1
                    session.commit()
                    continue
                if model.status == VoucherStatus.IN_USE:
                    model.status = VoucherStatus.USED
                    marked_used += 1
                remaining_bytes = _remaining_cap_bytes_for(model, used_bytes)
                _sync_radius_window(
                    session=session,
                    username=username,
                    remaining_seconds=remaining,
                    expires_at=model.expires_at,
                    remaining_bytes=remaining_bytes,
                )
                session.commit()

            # Remove any tether rules left behind by expired/inactive/missing
            # vouchers (including rules for MACs no longer in the binding table).
            active_by_branch: dict[int, set[str]] = {}
            code_rows = session.execute(
                select(VoucherModel.branch_id, VoucherModel.code).where(
                    VoucherModel.status.in_(
                        [
                            VoucherStatus.UNUSED,
                            VoucherStatus.LOCKED,
                            VoucherStatus.USED,
                            VoucherStatus.IN_USE,
                        ]
                    )
                )
            ).all()
            for branch_value, code_value in code_rows:
                active_by_branch.setdefault(int(branch_value), set()).add(
                    str(code_value)
                )
            branch_values = {
                int(value)
                for value in session.execute(
                    select(VoucherModel.branch_id).distinct()
                ).scalars()
                if value is not None
            }
            for branch_value in branch_values:
                try:
                    binding.cleanup_orphaned_tethering(
                        branch_id=branch_value,
                        active_codes=active_by_branch.get(branch_value, set()),
                    )
                except Exception:  # noqa: BLE001 - orphan cleanup is best effort
                    logger.warning(
                        "Orphan anti-tethering cleanup failed for branch %s",
                        branch_value,
                        exc_info=True,
                    )

        return {
            "checked": checked,
            "in_use": in_use,
            "used": marked_used,
            "expired": expired,
            "failed": failed,
        }
    finally:
        _release_radius_task_lock(redis, _ENTITLEMENTS_LOCK_KEY)


# --------------------------------------------------- hard data-cap watcher ---
_DATA_CAP_LOCK_KEY = "vouchers:data-cap-check:lock"
_DATA_CAP_LOCK_TTL_SECONDS = 15


@celery.task(
    name="vouchers.enforce_data_caps",
    bind=True,
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=3,
)
def enforce_data_caps(self) -> dict[str, Any]:  # noqa: ANN001
    """Fast authoritative watcher for plan data caps.

    Reads live `/ip/hotspot/active` byte counters on every branch router and
    combines them with completed `radacct` sessions (never double counting).
    Any capped voucher (paid or FREE_TRIAL) whose authoritative usage reaches
    its cap is disconnected and expired immediately, and healthy capped
    sessions get a router-native `/queue/simple limit-bytes-total` hard limit
    for the remaining allowance so the router itself stops traffic between
    polls.
    """
    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis,
        own_key=_DATA_CAP_LOCK_KEY,
        ttl_seconds=_DATA_CAP_LOCK_TTL_SECONDS,
    ):
        return {"skipped": "previous data-cap sweep still running"}

    checked = enforced = failed = 0
    try:
        sender = PyradCoaSender()
        settings = get_settings()
        now = utcnow()
        with session_scope() as session:
            adapter_factory = MikroTikAdapterFactory.from_settings(settings)
            devices = SqlAlchemyDeviceRepository(session)
            binding = RouteroSTrialBinding(
                devices=devices, adapter_factory=adapter_factory
            )
            cap_queue = _build_data_cap_queue(session)
            verifier = _build_coa_verifier(session)
            service = SessionService(
                devices=devices,
                vouchers=SqlAlchemySessionRepository(session),
                adapters=MikroTikSessionAdapterFactory(adapter_factory),
                max_idle_seconds=settings.live_session_max_idle_seconds,
                clock=utcnow,
            )
            try:
                overview = service.list()
            except Exception:  # noqa: BLE001 - DB totals still enforce offline
                logger.exception("Data-cap sweep could not read routers")
                overview = None

            live_by_code, live_by_username = _index_live_sessions(overview)

            vouchers = (
                session.execute(
                    select(VoucherModel).where(
                        VoucherModel.status.in_(
                            [VoucherStatus.USED, VoucherStatus.IN_USE]
                        ),
                        VoucherModel.data_limit_gb.is_not(None),
                        VoucherModel.data_limit_gb > 0,
                    )
                )
                .scalars()
                .all()
            )
            vouchers = _sorted_vouchers(list(vouchers))
            checked = len(vouchers)
            for model in vouchers:
                if model.id is None:
                    continue
                username = model.radius_username or model.hidden_username
                lives = _voucher_live_sessions(
                    model.code, username, live_by_code, live_by_username
                )
                usage_totals_for_voucher, _ = _canonical_usage(
                    session, model, lives
                )
                used_bytes = usage_totals_for_voucher.bytes_used
                cap_bytes = _cap_bytes_for(model)
                if cap_bytes is None:
                    continue
                if _data_exhausted(model, used_bytes):
                    all_disconnected = _terminate_exhausted(
                        session=session,
                        model=model,
                        lives=lives,
                        used_bytes=used_bytes,
                        reason="data cap",
                        sender=sender,
                        verifier=verifier,
                        service=service,
                        binding=binding,
                        cap_queue=cap_queue,
                        devices=devices,
                        adapter_factory=adapter_factory,
                        redis=redis,
                        now=now,
                    )
                    enforced += 1
                    if lives and not all_disconnected:
                        failed += 1
                    session.commit()
                    continue

                remaining = max(0, cap_bytes - int(used_bytes))
                if lives:
                    for live in lives:
                        target = getattr(live, "ip", None)
                        if not target:
                            continue
                        _ensure_cap_queue(
                            cap_queue=cap_queue,
                            redis=redis,
                            model=model,
                            target=target,
                            remaining_bytes=remaining,
                            router_ip=getattr(live, "host_ip", None),
                        )
                    _sync_radius_data_cap(
                        session,
                        username=username,
                        remaining_bytes=remaining,
                    )
                    # Commit each voucher so InnoDB gap locks on radreply /
                    # radgroupreply are released before the next username.
                    session.commit()

        return {
            "checked": checked,
            "enforced": enforced,
            "failed": failed,
        }
    finally:
        _release_radius_task_lock(redis, _DATA_CAP_LOCK_KEY)


def _build_data_cap_queue(session: Session) -> RouteroSCapQueue:
    """Construct the router-native byte-cap queue helper."""
    return RouteroSCapQueue(
        devices=SqlAlchemyDeviceRepository(session),
        adapter_factory=MikroTikAdapterFactory.from_settings(get_settings()),
    )


def _index_live_sessions(
    overview: Any,
) -> tuple[dict[str, list[Any]], dict[str, list[Any]]]:
    """Index live ACTIVE/IDLE sessions by voucher code and RADIUS username."""
    by_code: dict[str, list[Any]] = {}
    by_username: dict[str, list[Any]] = {}
    if overview is None:
        return by_code, by_username
    for live in getattr(overview, "sessions", []) or []:
        if getattr(live, "state", None) not in (SESSION_ACTIVE, SESSION_IDLE):
            continue
        code = str(getattr(live, "voucher_code", "") or "").strip()
        if code:
            by_code.setdefault(code, []).append(live)
        username = str(getattr(live, "username", "") or "").strip().lower()
        if username:
            by_username.setdefault(username, []).append(live)
    return by_code, by_username


def _voucher_live_sessions(
    code: str,
    username: str,
    live_by_code: dict[str, list[Any]],
    live_by_username: dict[str, list[Any]],
) -> list[Any]:
    merged: list[Any] = []
    seen: set[str] = set()
    sources = (
        live_by_code.get(str(code or ""), []),
        live_by_username.get(str(username or "").strip().lower(), []),
    )
    for source in sources:
        for live in source:
            key = (
                f"{getattr(live, 'device_id', None)}:"
                f"{getattr(live, 'mac', '')}"
            )
            if key in seen:
                continue
            seen.add(key)
            merged.append(live)
    return merged


def _cap_bytes_for(model: VoucherModel) -> int | None:
    return gb_to_bytes(model.data_limit_gb)


def _remaining_cap_bytes_for(
    model: VoucherModel, used_bytes: int
) -> int | None:
    cap = _cap_bytes_for(model)
    if cap is None:
        return None
    return max(0, cap - max(0, int(used_bytes)))


def _redis_set(redis: Any, key: str, value: str, *, ex: int) -> None:
    try:
        redis.set(key, value, ex=ex)
    except Exception:  # noqa: BLE001, S110 - marker is best-effort
        pass


def _redis_delete(redis: Any, key: str) -> None:
    try:
        redis.delete(key)
    except Exception:  # noqa: BLE001, S110 - marker is best-effort
        pass


def _mark_cap_orphan(redis: Any, code: str) -> None:
    _redis_set(
        redis, f"vouchers:cap-orphan:{code}", "1", ex=24 * 3600
    )


def _has_cap_orphan(redis: Any, code: str) -> bool:
    getter = getattr(redis, "get", None)
    if not callable(getter):
        return False
    try:
        return bool(getter(f"vouchers:cap-orphan:{code}"))
    except Exception:  # noqa: BLE001 - fake/unavailable cache
        return False


def _ensure_cap_queue(
    *,
    cap_queue: RouteroSCapQueue,
    redis: Any,
    model: VoucherModel,
    target: str,
    remaining_bytes: int,
    router_ip: str | None = None,
) -> bool:
    """Install/refresh the router-native `limit-bytes-total` queue."""
    try:
        ok = cap_queue.ensure(
            branch_id=model.branch_id,
            voucher_code=model.code,
            target=target,
            remaining_bytes=remaining_bytes,
            router_ip=router_ip,
        )
    except Exception:  # noqa: BLE001 - router backstop is best-effort
        logger.warning(
            "Data-cap queue install failed for %s", model.code, exc_info=True
        )
        return False
    if ok:
        _redis_set(
            redis,
            f"vouchers:cap-queue:{model.code}",
            "1",
            ex=2 * 24 * 3600,
        )
    return ok


def _remove_cap_queue(
    *, cap_queue: RouteroSCapQueue, redis: Any, model: VoucherModel
) -> int:
    removed = 0
    try:
        removed = int(
            cap_queue.remove(
                branch_id=model.branch_id, voucher_code=model.code
            )
            or 0
        )
    except Exception:  # noqa: BLE001 - cleanup must not block expiry
        logger.warning(
            "Data-cap queue cleanup failed for %s", model.code, exc_info=True
        )
    _redis_delete(redis, f"vouchers:cap-queue:{model.code}")
    _redis_delete(redis, f"vouchers:cap-orphan:{model.code}")
    return removed


def _disconnect_live_session(
    *,
    service: SessionService,
    sender: PyradCoaSender,
    session: Session,
    live: Any,
    username: str,
    verifier: Any | None = None,
    branch_id: int | None = None,
    devices: Any | None = None,
    adapter_factory: Any | None = None,
) -> bool:
    """Force-disconnect one live session: CoA -> verify -> API remove."""
    live_ip = str(getattr(live, "host_ip", "") or "")
    nas_ip = str(live_ip or _active_nas_ip(session, username) or "")
    mac = str(getattr(live, "mac", "") or "") or None

    coa_ok = False
    if nas_ip:
        try:
            coa_ok = bool(
                sender.disconnect(
                    username=username,
                    device_ip=nas_ip,
                    mac_address=mac,
                )
            )
        except TypeError:
            try:
                coa_ok = bool(
                    sender.disconnect(
                        username=username, device_ip=nas_ip
                    )
                )
            except Exception:  # noqa: BLE001
                coa_ok = False
        except Exception:  # noqa: BLE001 - fall through to API remove
            logger.warning(
                "CoA disconnect failed for %s on %s",
                username,
                nas_ip,
                exc_info=True,
            )
            coa_ok = False

    if coa_ok:
        if verifier is None or branch_id is None:
            return True
        try:
            if bool(
                verifier.verify_disconnect(
                    branch_id=branch_id,
                    username=username,
                    device_ip=nas_ip or None,
                    mac_address=mac,
                )
            ):
                return True
        except Exception:  # noqa: BLE001 - verification failure -> API
            logger.warning(
                "CoA disconnect verification failed for %s",
                username,
                exc_info=True,
            )

    # Fallback: RouterOS API `/ip/hotspot/active/remove` by session id.
    kicked = False
    active_id = getattr(live, "active_id", None)
    device_id = getattr(live, "device_id", None)
    if (
        active_id
        and device_id is not None
        and devices is not None
        and adapter_factory is not None
    ):
        try:
            getter = getattr(devices, "get", None)
            device = getter(device_id) if callable(getter) else None
            if device is not None:
                adapter = adapter_factory(device)
                try:
                    adapter.open()
                    adapter.remove_active_session(str(active_id))
                    lister = getattr(adapter, "list_active_sessions", None)
                    rows = list(lister() or []) if callable(lister) else []
                    still_present = any(
                        isinstance(row, dict)
                        and str(row.get(".id") or row.get("id"))
                        == str(active_id)
                        for row in rows
                    )
                    kicked = not still_present
                finally:
                    try:
                        adapter.close()
                    except Exception:  # noqa: BLE001
                        pass
        except Exception:  # noqa: BLE001 - try the service kick next
            logger.warning(
                "RouterOS active-session remove failed for %s",
                username,
                exc_info=True,
            )

    if not kicked and getattr(live, "can_kick", False):
        try:
            service.kick(live.mac, device_id=live.device_id)
            kicked = True
        except Exception:  # noqa: BLE001 - CoA may already have dropped it
            logger.warning(
                "Router kick failed for %s during entitlement enforcement",
                live.mac,
                exc_info=True,
            )
    if kicked:
        return True

    logger.error(
        "Could not disconnect exhausted voucher %s on %s",
        username,
        live_ip or nas_ip,
    )
    return False


def _expire_voucher(
    *,
    session: Session,
    binding: RouteroSTrialBinding,
    model: VoucherModel,
    now,
    cap_queue: RouteroSCapQueue | None = None,
    redis: Any | None = None,
) -> None:
    """Terminally expire a voucher and strip every way back onto the router."""
    username = model.radius_username or model.hidden_username
    _delete_radius_identity(session, username)
    _mark_expired(model, now)
    if model.plan_type == "FREE_TRIAL":
        session.execute(
            update(TrialClaimModel)
            .where(TrialClaimModel.voucher_id == model.id)
            .values(deactivated_at=now)
        )
    macs = _active_binding_macs(
        session, model.id, fallback=model.mac_address
    )
    for mac in macs:
        binding.unbind(
            branch_id=model.branch_id,
            mac_address=mac,
            voucher_code=model.code,
            remove_data_cap=model.data_limit_gb is not None,
        )
    try:
        binding.cleanup_voucher_tethering(
            branch_id=model.branch_id, voucher_code=model.code
        )
    except Exception:  # noqa: BLE001 - expiry must not fail on router cleanup
        logger.warning(
            "Anti-tethering cleanup failed for %s", model.code, exc_info=True
        )
    if cap_queue is not None and model.data_limit_gb is not None:
        _remove_cap_queue(
            cap_queue=cap_queue,
            redis=redis if redis is not None else get_redis(),
            model=model,
        )
    _release_voucher_bindings(session, model.id, now, "EXPIRED")


def _terminate_exhausted(
    *,
    session: Session,
    model: VoucherModel,
    lives: list[Any],
    used_bytes: int,
    reason: str,
    sender: Any,
    verifier: Any,
    service: SessionService,
    binding: RouteroSTrialBinding,
    cap_queue: RouteroSCapQueue,
    devices: Any,
    adapter_factory: Any,
    redis: Any,
    now: datetime,
) -> bool:
    """Authoritative termination sequence for a cap/time-exhausted voucher.

    Returns True when every live session was confirmed disconnected. Even when
    a router does not confirm the kick, the RADIUS identity is deleted and the
    voucher is marked EXPIRED so re-authentication is immediately rejected and
    a zero-byte queue blocks whatever traffic escaped the kick.
    """
    username = model.radius_username or model.hidden_username
    failed_lives: list[Any] = []
    for live in lives:
        if not _disconnect_live_session(
            service=service,
            sender=sender,
            verifier=verifier,
            session=session,
            live=live,
            username=username,
            branch_id=model.branch_id,
            devices=devices,
            adapter_factory=adapter_factory,
        ):
            failed_lives.append(live)

    _expire_voucher(
        session=session,
        binding=binding,
        model=model,
        now=now,
        cap_queue=cap_queue,
        redis=redis,
    )

    if failed_lives:
        for live in failed_lives:
            target = getattr(live, "ip", None)
            if target:
                _ensure_cap_queue(
                    cap_queue=cap_queue,
                    redis=redis,
                    model=model,
                    target=target,
                    remaining_bytes=0,
                    router_ip=getattr(live, "host_ip", None),
                )
                _mark_cap_orphan(redis, model.code)

    logger.warning(
        "Enforced %s for voucher %s (%s): used=%s bytes cap=%s bytes "
        "sessions=%s disconnected=%s",
        reason,
        model.code,
        username,
        int(used_bytes),
        _cap_bytes_for(model),
        len(lives),
        len(lives) - len(failed_lives),
    )
    return not failed_lives


def _sync_radius_window(
    *,
    session: Session,
    username: str,
    remaining_seconds: int | None,
    expires_at: Any,
    remaining_bytes: int | None = None,
) -> None:
    """Keep the RADIUS reply aligned with the remaining entitlement window.

    Only finite positive windows are written: an exhausted voucher is retired
    by the expiry sweep, and writing `Session-Timeout = 0` on a still-active
    trial would cut its RADIUS session/reauth off without marking it expired.
    """
    # Always mutate in the global order `radcheck -> radreply -> radgroupreply`.
    if expires_at is not None:
        result = session.execute(
            update(RadCheckModel)
            .where(
                RadCheckModel.username == username,
                RadCheckModel.attribute == "Expiration",
            )
            .values(value=radius_expiration(expires_at))
        )
        if result.rowcount == 0:
            session.add(
                RadCheckModel(
                    username=username,
                    attribute="Expiration",
                    op=":=",
                    value=radius_expiration(expires_at),
                )
            )
    if remaining_seconds is not None and int(remaining_seconds) > 0:
        value = str(max(1, int(remaining_seconds)))
        result = session.execute(
            update(RadReplyModel)
            .where(
                RadReplyModel.username == username,
                RadReplyModel.attribute == "Session-Timeout",
            )
            .values(value=value)
        )
        if result.rowcount == 0:
            session.add(
                RadReplyModel(
                    username=username,
                    attribute="Session-Timeout",
                    op="=",
                    value=value,
                )
            )
    if remaining_bytes is not None:
        _sync_radius_data_cap(
            session, username=username, remaining_bytes=remaining_bytes
        )


_DATA_CAP_ATTRIBUTES = (
    "Mikrotik-Total-Limit",
    "Mikrotik-Total-Limit-Gigawords",
)


def _sync_radius_data_cap(
    session: Session, *, username: str, remaining_bytes: int
) -> None:
    """Advertise the *remaining* bytes in `radreply` (never on the group).

    Always update `radreply` before `radgroupreply`: the same order is used by
    provisioning/renewal code, preventing lock-order cycles between sweeps.
    """
    groupnames = sorted(
        {
            str(name)
            for name in session.execute(
                select(RadUserGroupModel.groupname).where(
                    RadUserGroupModel.username == username
                )
            ).scalars().all()
            if name
        }
    )
    value = max(1, int(remaining_bytes))
    desired = dict(total_limit_attributes(value))
    existing_rows = list(
        session.execute(
            select(RadReplyModel).where(
                RadReplyModel.username == username,
                RadReplyModel.attribute.in_(_DATA_CAP_ATTRIBUTES),
            )
        ).scalars().all()
    )
    existing = {row.attribute: row.value for row in existing_rows}
    if existing != desired:
        session.execute(
            delete(RadReplyModel).where(
                RadReplyModel.username == username,
                RadReplyModel.attribute.in_(_DATA_CAP_ATTRIBUTES),
            )
        )
        for attribute, attr_value in desired.items():
            session.add(
                RadReplyModel(
                    username=username,
                    attribute=attribute,
                    op="=",
                    value=attr_value,
                )
            )
    if groupnames:
        session.execute(
            delete(RadGroupReplyModel).where(
                RadGroupReplyModel.groupname.in_(groupnames),
                RadGroupReplyModel.attribute.in_(_DATA_CAP_ATTRIBUTES),
            )
        )


def _data_exhausted(model: VoucherModel, used_bytes: int) -> bool:
    cap = _cap_bytes_for(model)
    return cap is not None and int(used_bytes) >= cap


def _remaining_seconds_for(
    model: VoucherModel, used_seconds: int, now
) -> int | None:
    hours_per_unit = 1 if str(model.billing_cycle or "HOURS").upper() == "HOURS" else 24
    allowance = int(model.duration or 0) * hours_per_unit * 3600
    limits: list[int] = []
    if allowance > 0:
        limits.append(max(0, allowance - int(used_seconds)))
    if model.expires_at is not None:
        limits.append(max(0, int((model.expires_at - now).total_seconds())))
    return min(limits) if limits else None


# ------------------------------------------------- expired-voucher purge ---
_PURGE_LOCK_KEY = "vouchers:purge-expired:lock"
_PURGE_LOCK_TTL_SECONDS = 600
# Handoff tokens and trial OTPs are useless a day after they expire.
_STALE_ARTIFACT_AGE = timedelta(days=1)


@celery.task(name="vouchers.purge_expired", bind=True, max_retries=0)
def purge_expired(
    self,  # noqa: ANN001
    dry_run: bool = False,
    cutoff_days: int | None = None,
    void_cutoff_days: int | None = None,
) -> dict[str, Any]:
    """Nightly retention purge for terminally EXPIRED vouchers.

    * Ages on `vouchers.expired_at` (set once by the expiry sweeps).
    * Never deletes `IN_USE` / `USED` / `UNUSED` / `LOCKED` rows, never a row
      with an open `radacct` session, and never `trial_claims`,
      `transactions`, `voucher_transactions`, `radacct` or `radpostauth`.
    * `dry_run=True` reports the candidate counts without deleting anything.
    * `cutoff_days` overrides `VOUCHER_EXPIRED_RETENTION_DAYS` for a manual
      one-off run (`celery call vouchers.purge_expired --kwargs '{"cutoff_days": 7}'`).
    """
    settings = get_settings()
    if cutoff_days is None:
        days = int(settings.voucher_expired_retention_days)
    else:
        days = max(0, int(cutoff_days))
    if cutoff_days is None and days <= 0:
        logger.info("Expired-voucher purge disabled (retention days=0)")
        return {
            "days": 0,
            "deleted": 0,
            "batches": 0,
            "dry_run": bool(dry_run),
            "skipped": True,
            "reason": "retention disabled",
        }

    redis = get_redis()
    if not _acquire_radius_task_lock(
        redis, own_key=_PURGE_LOCK_KEY, ttl_seconds=_PURGE_LOCK_TTL_SECONDS
    ):
        return {"skipped": "previous expired-voucher purge still running"}

    try:
        now = utcnow()
        cutoff = now - timedelta(days=days)
        if void_cutoff_days is None:
            void_days = int(settings.voucher_void_retention_days)
            void_cutoff = (
                now - timedelta(days=void_days) if void_days > 0 else None
            )
        else:
            void_days = max(0, int(void_cutoff_days))
            void_cutoff = now - timedelta(days=void_days)
        stale_before = now - _STALE_ARTIFACT_AGE

        with session_scope() as session:
            counts = SqlAlchemyVoucherRepository(session).purge_expired_before(
                cutoff,
                batch_size=int(settings.voucher_purge_batch_size),
                max_batches=int(settings.voucher_purge_max_batches),
                dry_run=bool(dry_run),
                void_cutoff=void_cutoff,
            )
            stale_tokens = stale_otps = orphan_radius_rows = 0
            if not dry_run:
                stale_tokens = int(
                    session.execute(
                        delete(VoucherHandoffTokenModel).where(
                            VoucherHandoffTokenModel.expires_at < stale_before
                        )
                    ).rowcount
                    or 0
                )
                stale_otps = int(
                    session.execute(
                        delete(TrialPhoneOtpModel).where(
                            TrialPhoneOtpModel.expires_at < stale_before
                        )
                    ).rowcount
                    or 0
                )
                orphan_radius_rows = _reconcile_orphan_radius(session)

        fup_queues_removed = 0
        if not dry_run and counts.get("fup_targets"):
            fup_queues_removed = _remove_fup_queues(counts["fup_targets"])

        logger.info(
            "Expired-voucher purge: days=%s cutoff=%s dry_run=%s deleted=%s "
            "void_deleted=%s batches=%s candidates=%s skipped_open_sessions=%s "
            "radius_rows_removed=%s handoff_tokens_deleted=%s "
            "stale_handoff_tokens_deleted=%s stale_trial_otps_deleted=%s "
            "orphan_radius_rows_removed=%s fup_queues_removed=%s "
            "oldest_deleted_id=%s newest_deleted_id=%s",
            days,
            cutoff.isoformat(timespec="seconds"),
            bool(dry_run),
            counts.get("deleted", 0),
            counts.get("void_deleted", 0),
            counts.get("batches", 0),
            counts.get("candidates", 0),
            counts.get("skipped_open_sessions", 0),
            counts.get("radius_rows_removed", 0),
            counts.get("handoff_tokens_deleted", 0),
            stale_tokens,
            stale_otps,
            orphan_radius_rows,
            fup_queues_removed,
            counts.get("oldest_deleted_id"),
            counts.get("newest_deleted_id"),
        )
        return {
            "days": days,
            "cutoff": cutoff.isoformat(timespec="seconds"),
            "dry_run": bool(dry_run),
            "deleted": int(counts.get("deleted", 0)),
            "void_deleted": int(counts.get("void_deleted", 0)),
            "batches": int(counts.get("batches", 0)),
            "candidates": int(counts.get("candidates", 0)),
            "skipped_open_sessions": int(
                counts.get("skipped_open_sessions", 0)
            ),
            "radius_rows_removed": int(counts.get("radius_rows_removed", 0)),
            "handoff_tokens_deleted": int(
                counts.get("handoff_tokens_deleted", 0)
            ),
            "oldest_deleted_id": counts.get("oldest_deleted_id"),
            "newest_deleted_id": counts.get("newest_deleted_id"),
            "stale_handoff_tokens_deleted": stale_tokens,
            "stale_trial_otps_deleted": stale_otps,
            "orphan_radius_rows_removed": orphan_radius_rows,
            "fup_queues_removed": fup_queues_removed,
        }
    finally:
        _release_radius_task_lock(redis, _PURGE_LOCK_KEY)


def _reconcile_orphan_radius(session: Session) -> int:
    """Remove RADIUS identities that no voucher row owns any more.

    Vouchers are the only writers of `radcheck`/`radreply`/`radusergroup`
    (session reset also removes, never adds), so an unknown username is
    always residue from a manual deletion or a crashed cleanup.
    """
    live_usernames = select(
        func.coalesce(VoucherModel.radius_username, VoucherModel.hidden_username)
    )
    removed = 0
    for model in (RadCheckModel, RadReplyModel, RadUserGroupModel):
        result = session.execute(
            delete(model)
            .where(~model.username.in_(live_usernames))
            .execution_options(synchronize_session=False)
        )
        removed += int(result.rowcount or 0)
    return removed


def _remove_fup_queues(targets: list[tuple[int, str]]) -> int:
    """Best-effort removal of `fup-<username>` fallback queues on routers."""
    removed = 0
    try:
        with session_scope() as session:
            devices = SqlAlchemyDeviceRepository(session)
            factory = MikroTikAdapterFactory.from_settings(get_settings())
            for branch_id, username in targets:
                try:
                    routers, _ = devices.list(
                        branch_id=branch_id,
                        status=None,
                        search=None,
                        offset=0,
                        limit=50,
                    )
                except Exception:  # noqa: BLE001 - router cleanup never blocks
                    logger.warning(
                        "FUP queue cleanup could not list branch %s routers",
                        branch_id,
                        exc_info=True,
                    )
                    continue
                for router in routers:
                    adapter = factory(router)
                    try:
                        adapter.open()
                        remove = getattr(adapter, "remove_simple_queue", None)
                        if callable(remove):
                            removed += int(
                                remove(
                                    name=f"fup-{username}",
                                    comment=f"fup:{username}",
                                )
                                or 0
                            )
                    except Exception:  # noqa: BLE001 - best-effort
                        logger.warning(
                            "FUP queue cleanup failed for %s on router %s",
                            username,
                            getattr(router, "host_ip", "?"),
                            exc_info=True,
                        )
                    finally:
                        try:
                            adapter.close()
                        except Exception:  # noqa: BLE001
                            pass
    except Exception:  # noqa: BLE001 - router cleanup never blocks the purge
        logger.warning("FUP queue cleanup skipped", exc_info=True)
    return removed
