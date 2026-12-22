"""Celery task: run the centralized device health check and manage alerts.

The health decision (connect + `identity()`, status/last_check write, failure
streak) lives in `DeviceHealthService` in the Devices context. This task only
orchestrates the fleet and turns the outcome into CRITICAL Device Offline
alerts / auto-resolutions.
"""

from __future__ import annotations

import logging
from typing import Any

from app.alerts.domain.entities.alert import (
    CRITICAL,
    SOURCE_DEVICE_OFFLINE,
)
from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.branches.infrastructure.persistence.sqlalchemy.branch_repo import (
    SqlAlchemyBranchRepository,
)
from app.celery.celery import celery
from app.core.config import get_settings
from app.dashboard.application.cache import invalidate_dashboard_health_cache
from app.devices.application.branch_queue import BranchQueueProvisioner
from app.devices.domain.entities.device import INACTIVE
from app.devices.domain.entities.infrastructure_device import ONLINE, UNKNOWN
from app.devices.domain.services.device_health_service import DeviceHealthService
from app.devices.domain.services.device_status_writer import DeviceStatusWriter
from app.devices.domain.services.infrastructure_health_service import (
    InfrastructureHealthService,
)
from app.devices.infrastructure.network.mikrotik_adapter import MikroTikAdapterFactory
from app.devices.infrastructure.persistence.redis.failure_counter import (
    RedisDeviceFailureCounter,
)
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.infrastructure_repo import (
    SqlAlchemyInfrastructureDeviceRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.reachability_repo import (
    SqlAlchemyReachabilityRepository,
)
from app.shared.persistence.base import session_scope
from app.shared.redis import get_redis
from app.sms.infrastructure.smsonlinegh_adapter import SmsOnlineGhAdapter

logger = logging.getLogger(__name__)

_MAX_DEVICES = 500
_LOCK_KEY = "devices:health-check:lock"
_LOCK_TTL_SECONDS = 300


@celery.task(name="alerts.device_ping", bind=True, max_retries=0)
def device_ping(self) -> dict[str, Any]:  # noqa: ANN001
    redis = get_redis()
    # Prevent overlapping runs when a slow/offline router makes one pass take
    # longer than the beat interval.
    if not redis.set(_LOCK_KEY, "1", nx=True, ex=_LOCK_TTL_SECONDS):
        return {"skipped": "previous health check still running"}

    try:
        settings = get_settings()
        sms = SmsOnlineGhAdapter.from_settings(settings)
        adapter_factory = MikroTikAdapterFactory.from_settings(settings)
        health = DeviceHealthService(
            adapters=adapter_factory,
            status_writer=DeviceStatusWriter(
                reachability=SqlAlchemyReachabilityRepository(),
                on_change=lambda _device_id: invalidate_dashboard_health_cache(),
            ),
            failures=RedisDeviceFailureCounter(),
            alert_threshold=settings.alert_ping_threshold,
            failure_ttl_seconds=settings.alert_ping_failure_ttl_seconds,
            ping_target=settings.device_ping_target,
            ping_count=settings.device_ping_count,
        )

        checked = online = offline = raised = resolved = 0
        queues_verified = 0
        infra_checked = infra_online = infra_offline = infra_unknown = 0

        with session_scope() as session:
            devices_repo = SqlAlchemyDeviceRepository(session)
            branch_repo = SqlAlchemyBranchRepository(session)
            queue_provisioner = BranchQueueProvisioner(
                devices=devices_repo, adapter_factory=adapter_factory
            )
            infra_repo = SqlAlchemyInfrastructureDeviceRepository(session)
            alert_repo = SqlAlchemyAlertRepository(session)
            service = AlertService(
                repository=alert_repo,
                sms=sms,
                notify_phone=settings.admin_seed_phone,
            )
            devices, _ = devices_repo.list(
                branch_id=None,
                status=None,
                search=None,
                offset=0,
                limit=_MAX_DEVICES,
            )
            router_online: dict[int, bool] = {}

            for device in devices:
                if device.id is None:
                    continue
                if device.status == INACTIVE:
                    router_online[device.id] = False
                    continue
                checked += 1
                outcome = health.check(device)
                router_online[device.id] = outcome.online
                if outcome.online:
                    online += 1
                    resolved += service.auto_resolve(
                        source=SOURCE_DEVICE_OFFLINE, device_id=device.id
                    )
                    try:
                        branch = branch_repo.get(device.branch_id)
                        if branch is not None and queue_provisioner.ensure_for_branch(
                            branch
                        ):
                            queues_verified += 1
                    except Exception:  # noqa: BLE001 - queue repair must not fail health
                        logger.warning(
                            "Could not verify branch PCQ queue for branch %s",
                            device.branch_id,
                            exc_info=True,
                        )
                else:
                    offline += 1
                    logger.warning(
                        "Device %s health check failed: %s",
                        device.host_ip,
                        outcome.detail,
                    )
                    if outcome.should_alert:
                        _alert, created = service.create_or_dedup(
                            severity=CRITICAL,
                            source=SOURCE_DEVICE_OFFLINE,
                            message=(
                                f"Router {device.host_ip} has failed "
                                f"{outcome.consecutive_failures} consecutive health checks."
                            ),
                            branch_id=device.branch_id,
                            device_id=device.id,
                            dedup_key=f"device-offline:{device.id}",
                        )
                        if created:
                            raised += 1

            # Downstream hardware: ping from the parent MikroTik router and
            # reuse the same AlertService / admin SMS template.
            infra_devices = infra_repo.list()
            if infra_devices:
                infra_health = InfrastructureHealthService(
                    repository=infra_repo,
                    adapters=adapter_factory,
                    routers_by_id={
                        device.id: device
                        for device in devices
                        if device.id is not None
                    },
                    router_online=router_online,
                    failures=RedisDeviceFailureCounter(
                        key_prefix="infrastructure:health-failures"
                    ),
                    alert_threshold=settings.alert_ping_threshold,
                    failure_ttl_seconds=settings.alert_ping_failure_ttl_seconds,
                    ping_count=settings.device_ping_count,
                )
                for infra_outcome in infra_health.check_all(infra_devices):
                    infra_checked += 1
                    dedup_key = f"infra-offline:{infra_outcome.device_id}"
                    if infra_outcome.status == ONLINE:
                        infra_online += 1
                        resolved += service.auto_resolve(
                            source=SOURCE_DEVICE_OFFLINE,
                            dedup_key=dedup_key,
                        )
                        continue

                    if infra_outcome.status == UNKNOWN:
                        # Parent router/route was unavailable; this is not
                        # evidence that the child device is offline.
                        infra_unknown += 1
                        continue

                    infra_offline += 1
                    if not infra_outcome.should_alert:
                        continue
                    branch_label = (
                        infra_outcome.branch_name
                        or f"branch #{infra_outcome.branch_id}"
                    )
                    message = (
                        f"{infra_outcome.device_type_label} "
                        f"'{infra_outcome.name}' "
                        f"(IP: {infra_outcome.static_ip or 'no IP'}) at "
                        f"{branch_label} is offline after "
                        f"{infra_outcome.consecutive_failures} consecutive "
                        "failed health checks."
                    )[:512]
                    _alert, created = service.create_or_dedup(
                        severity=CRITICAL,
                        source=SOURCE_DEVICE_OFFLINE,
                        message=message,
                        branch_id=infra_outcome.branch_id,
                        device_id=None,
                        dedup_key=dedup_key,
                    )
                    if created:
                        raised += 1

        return {
            "checked": checked,
            "online": online,
            "offline": offline,
            "queues_verified": queues_verified,
            "infrastructure_checked": infra_checked,
            "infrastructure_online": infra_online,
            "infrastructure_offline": infra_offline,
            "infrastructure_unknown": infra_unknown,
            "alerts_raised": raised,
            "alerts_resolved": resolved,
        }
    finally:
        try:
            redis.delete(_LOCK_KEY)
        except Exception:  # noqa: BLE001 - lock TTL will clear it anyway
            logger.warning("Could not release the device health lock", exc_info=True)
