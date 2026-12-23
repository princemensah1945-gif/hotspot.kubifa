"""Celery entry points of the VPN context.

`vpn.check_health` runs every `VPN_HEALTH_INTERVAL_SECONDS` (default 60s). It
asks the hub container for its client list - never the routers - so a tunnel
that is down can still be diagnosed.
"""

from __future__ import annotations

import logging
from typing import Any

from app.alerts.domain.services.alert_service import AlertService
from app.alerts.infrastructure.persistence.sqlalchemy.alert_repo import (
    SqlAlchemyAlertRepository,
)
from app.celery.celery import celery
from app.core.config import get_settings
from app.shared.persistence.base import session_scope
from app.sms.infrastructure.smsonlinegh_adapter import SmsOnlineGhAdapter
from app.vpn.application.commands.check_vpn_health import (
    CheckVpnHealthCommand,
    CheckVpnHealthHandler,
)
from app.vpn.domain.exceptions import VpnHubUnavailable
from app.vpn.infrastructure.network.wireguard_hub_adapter import WireGuardHubAdapter
from app.vpn.infrastructure.persistence.sqlalchemy.vpn_peer_repo import (
    SqlAlchemyVpnPeerRepository,
)

logger = logging.getLogger(__name__)


@celery.task(name="vpn.check_health", bind=True, max_retries=0)
def check_vpn_health(self) -> dict[str, Any]:  # noqa: ANN001
    settings = get_settings()
    hub = WireGuardHubAdapter(
        base_url=settings.wg_hub_url,
        username=settings.wg_hub_username,
        password=settings.wg_hub_password,
        timeout=settings.wg_hub_timeout_seconds,
    )
    try:
        try:
            with session_scope() as session:
                handler = CheckVpnHealthHandler(
                    peers=SqlAlchemyVpnPeerRepository(session),
                    hub=hub,
                    alerts=AlertService(
                        repository=SqlAlchemyAlertRepository(session),
                        sms=SmsOnlineGhAdapter.from_settings(settings),
                        notify_phone=settings.admin_seed_phone,
                    ),
                )
                report = handler.handle(
                    CheckVpnHealthCommand(
                        timeout_seconds=settings.wg_handshake_timeout_seconds
                    )
                )
        except VpnHubUnavailable as exc:
            # The hub is down or still starting. Peers are UNKNOWN, not down:
            # leave their stored status alone and skip this beat instead of
            # raising, otherwise Celery logs a full traceback every minute.
            logger.warning("VPN health skipped: %s", exc)
            return {"skipped": "wireguard hub unreachable", "error": str(exc)}
    finally:
        hub.close()

    if report.alerts_raised:
        logger.warning("VPN health: %s tunnel(s) down", report.alerts_raised)

    return {
        "checked": report.checked,
        "connected": report.connected,
        "disconnected": report.disconnected,
        "alerts_raised": report.alerts_raised,
        "alerts_resolved": report.alerts_resolved,
    }
