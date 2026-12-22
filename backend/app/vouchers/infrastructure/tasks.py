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
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, or_, select, text, update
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
from app.shared.clock import utcnow
from app.shared.persistence.base import session_scope
from app.shared.redis import get_redis
from app.shared.units import GIGABYTE_BYTES
from app.vouchers.domain.entities.voucher import VoucherStatus
from app.vouchers.domain.services.radius_limits import format_rate_limit
from app.vouchers.infrastructure.network.coa_sender import PyradCoaSender
from app.vouchers.infrastructure.network.coa_verifier import RouterCoaVerifier
from app.vouchers.infrastructure.network.fup_live_usage import RouterFupLiveUsageReader
from app.vouchers.infrastructure.network.routeros_binding import RouteroSTrialBinding
from app.vouchers.infrastructure.persistence.sqlalchemy.models import (
    RadCheckModel,
    RadGroupReplyModel,
    RadReplyModel,
    RadUserGroupModel,
    TrialClaimModel,
    VoucherModel,
)

logger = logging.getLogger(__name__)

_LOCK_KEY = "vouchers:fup-check:lock"
_LOCK_TTL_SECONDS = 120


@celery.task(name="vouchers.enforce_fup", bind=True, max_retries=0)
def enforce_fup(self) -> dict[str, Any]:  # noqa: ANN001
    redis = get_redis()
    if not redis.set(_LOCK_KEY, "1", nx=True, ex=_LOCK_TTL_SECONDS):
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
                        VoucherModel.status == VoucherStatus.USED,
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
            checked = len(vouchers)
            for model in vouchers:
                used_bytes, acct_nas_ip = _usage(session, model.hidden_username)
                live = live_reader.read(
                    branch_id=model.branch_id,
                    username=model.hidden_username,
                    mac_address=model.mac_address,
                    device_ip=acct_nas_ip,
                )
                # Live router counters are authoritative for the active session;
                # radacct is only the fallback when the router is unreachable.
                if live.active:
                    used_bytes = max(used_bytes, live.total_bytes)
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
                    int(model.fup_reduced_upload_mbps or 1),
                    int(model.fup_reduced_download_mbps or 1),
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

        return {"checked": checked, "throttled": throttled, "failed": failed}
    finally:
        try:
            redis.delete(_LOCK_KEY)
        except Exception:  # noqa: BLE001 - lock TTL clears it anyway
            logger.warning("Could not release the FUP lock", exc_info=True)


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


def _usage(session: Session, username: str) -> tuple[int, str | None]:
    total = session.execute(
        text(
            """
            SELECT COALESCE(
                       SUM(COALESCE(acctinputoctets, 0)
                           + COALESCE(acctoutputoctets, 0)),
                       0
                   ) AS used_bytes
              FROM radacct
             WHERE username = :username
            """
        ),
        {"username": username},
    ).scalar_one()
    # Only the currently-open session's NAS is relevant; never pick an old
    # session's nasipaddress with MAX().
    nas_ip = session.execute(
        text(
            """
            SELECT nasipaddress
              FROM radacct
             WHERE username = :username
               AND acctstoptime IS NULL
             ORDER BY acctstarttime DESC, radacctid DESC
             LIMIT 1
            """
        ),
        {"username": username},
    ).scalar_one_or_none()
    return int(total or 0), str(nas_ip) if nas_ip else None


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


@celery.task(name="vouchers.expire_trials", bind=True, max_retries=0)
def expire_trials(self) -> dict[str, Any]:  # noqa: ANN001
    """Apply each expired free trial's after-trial policy."""
    redis = get_redis()
    if not redis.set(_TRIAL_LOCK_KEY, "1", nx=True, ex=_TRIAL_LOCK_TTL_SECONDS):
        return {"skipped": "previous trial-expiry sweep still running"}

    expired = charged = run_down = failed = 0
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
                        VoucherModel.status == VoucherStatus.USED,
                        VoucherModel.plan_type == "FREE_TRIAL",
                        VoucherModel.trial_expires_at.is_not(None),
                        VoucherModel.trial_expires_at <= now,
                        VoucherModel.deactivated_at.is_(None),
                    )
                )
                .scalars()
                .all()
            )
            for model in vouchers:
                policy = str(model.after_trial_policy or "CUT_OFF").upper()
                username = model.radius_username or model.hidden_username
                if policy == "CHARGE":
                    _charge_trial(session, model, now)
                    charged += 1
                    continue
                if policy == "RUN_DOWN":
                    _run_down_trial(session, model, username)
                    run_down += 1
                    continue

                active_nas = _active_nas_ip(session, username)
                device_ip = active_nas or _branch_device_ip(session, model.branch_id)
                disconnected = sender.disconnect(
                    username=username, device_ip=device_ip or ""
                )
                if active_nas and not disconnected:
                    failed += 1
                    continue

                _delete_radius_identity(session, username)
                model.status = VoucherStatus.EXPIRED
                model.deactivated_at = now
                session.execute(
                    update(TrialClaimModel)
                    .where(TrialClaimModel.voucher_id == model.id)
                    .values(deactivated_at=now)
                )
                if model.mac_address:
                    binding.unbind(
                        branch_id=model.branch_id,
                        mac_address=model.mac_address,
                        voucher_code=model.code,
                    )
                expired += 1

        return {
            "checked": len(vouchers),
            "expired": expired,
            "charged": charged,
            "run_down": run_down,
            "failed": failed,
        }
    finally:
        try:
            redis.delete(_TRIAL_LOCK_KEY)
        except Exception:  # noqa: BLE001
            logger.warning("Could not release the trial-expiry lock", exc_info=True)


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


def _run_down_trial(session: Session, model: VoucherModel, username: str) -> None:
    """Remove bypass auth and cap the remaining session, without deleting rows."""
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
        .values(value=str(300))
    )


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
    if not redis.set(
        _PAID_EXPIRY_LOCK_KEY, "1", nx=True, ex=_PAID_EXPIRY_LOCK_TTL_SECONDS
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
                        VoucherModel.status == VoucherStatus.USED,
                        VoucherModel.plan_type != "FREE_TRIAL",
                        VoucherModel.expires_at.is_not(None),
                        VoucherModel.expires_at <= now,
                    )
                )
                .scalars()
                .all()
            )
            for model in vouchers:
                username = model.radius_username or model.hidden_username
                active_nas = _active_nas_ip(session, username)
                device_ip = active_nas or _branch_device_ip(session, model.branch_id)
                if active_nas and not sender.disconnect(
                    username=username, device_ip=device_ip or ""
                ):
                    failed += 1
                    continue
                _delete_radius_identity(session, username)
                model.status = VoucherStatus.EXPIRED
                if model.mac_address:
                    binding.unbind(
                        branch_id=model.branch_id,
                        mac_address=model.mac_address,
                        voucher_code=model.code,
                    )
                expired += 1

        return {"checked": len(vouchers), "expired": expired, "failed": failed}
    finally:
        try:
            redis.delete(_PAID_EXPIRY_LOCK_KEY)
        except Exception:  # noqa: BLE001 - lock TTL clears it anyway
            logger.warning("Could not release the paid-expiry lock", exc_info=True)
