"""Celery task: compare live hotspot HTML with the configured templates.

Runs every 15 minutes. For each ACTIVE router it reuses the same comparison
handler as the admin Files tab (local template rendered with PORTAL_BASE_URL,
downloaded over FTP/SFTP, SHA-256 compared). A mismatch raises a WARNING; a
match auto-resolves the open mismatch alert for that file.
"""

from __future__ import annotations

import logging
from typing import Any

from app.alerts.domain.entities.alert import (
    SOURCE_HTML_MISMATCH,
    WARNING,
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
from app.devices.application.queries.template_comparison import (
    MATCH,
    MISMATCH,
    MISSING,
    CompareHotspotFilesHandler,
    CompareHotspotFilesQuery,
    LocalTemplateSnapshot,
)
from app.devices.domain.entities.device import ACTIVE
from app.devices.infrastructure.network.file_transfer import FileTransferFactoryImpl
from app.devices.infrastructure.persistence.filesystem.template_repo import (
    FileSystemTemplateRepository,
)
from app.devices.infrastructure.persistence.sqlalchemy.device_repo import (
    SqlAlchemyDeviceRepository,
)
from app.shared.persistence.base import session_scope
from app.sms.infrastructure.smsonlinegh_adapter import SmsOnlineGhAdapter

logger = logging.getLogger(__name__)

_MAX_DEVICES = 500


@celery.task(name="alerts.html_match", bind=True, max_retries=0)
def html_match(self) -> dict[str, Any]:  # noqa: ANN001
    settings = get_settings()
    sms = SmsOnlineGhAdapter.from_settings(settings)

    checked = mismatches = raised = resolved = 0
    ignored_transport = 0

    with session_scope() as session:
        devices_repo = SqlAlchemyDeviceRepository(session)
        branch_repo = SqlAlchemyBranchRepository(session)
        alert_repo = SqlAlchemyAlertRepository(session)
        template_repo = FileSystemTemplateRepository()
        service = AlertService(
            repository=alert_repo,
            sms=sms,
            notify_phone=settings.admin_seed_phone,
        )

        def local_provider() -> list[LocalTemplateSnapshot]:
            snapshots: list[LocalTemplateSnapshot] = []
            for filename in template_repo.list():
                try:
                    content = template_repo.read(filename).content
                except Exception:  # noqa: BLE001 - keep the fleet run going
                    continue
                snapshots.append(
                    LocalTemplateSnapshot(
                        template_id=None,
                        name=filename,
                        filename=filename,
                        content=content,
                    )
                )
            return snapshots

        comparison = CompareHotspotFilesHandler(
            device_repository=devices_repo,
            local_provider=local_provider,
            transfer_factory=FileTransferFactoryImpl.from_settings(settings),
            portal_base_url=settings.portal_base_url,
            # Must render with the branch slug/key exactly like the router
            # file, otherwise every alert re-raises despite a MATCH in the UI.
            branch_repository=branch_repo,
        )

        devices, _ = devices_repo.list(
            branch_id=None,
            status=ACTIVE,
            search=None,
            offset=0,
            limit=_MAX_DEVICES,
        )

        for device in devices:
            if device.id is None:
                continue
            checked += 1
            try:
                results = comparison.handle(
                    CompareHotspotFilesQuery(device_id=device.id)
                )
            except Exception as exc:  # noqa: BLE001 - keep the fleet run going
                logger.warning(
                    "HTML comparison failed for %s: %s", device.host_ip, exc
                )
                continue

            for item in results:
                key = f"html-mismatch:{device.id}:{item.filename}"
                missing_on_router = (
                    item.status == MISSING
                    and item.live_error is not None
                    and "not present" in item.live_error
                )
                if item.status == MISMATCH or missing_on_router:
                    mismatches += 1
                    _alert, created = service.create_or_dedup(
                        severity=WARNING,
                        source=SOURCE_HTML_MISMATCH,
                        message=(
                            f"{item.filename} on {device.host_ip} does not match "
                            "the configured template."
                        ),
                        branch_id=device.branch_id,
                        device_id=device.id,
                        dedup_key=key,
                    )
                    if created:
                        raised += 1
                elif item.status == MATCH:
                    resolved += service.auto_resolve(
                        source=SOURCE_HTML_MISMATCH,
                        device_id=device.id,
                        dedup_key=key,
                    )
                else:
                    # Transport failure: the router content is unknown, so
                    # neither raise nor resolve a drift alert for it.
                    ignored_transport += 1

    return {
        "devices_checked": checked,
        "mismatches": mismatches,
        "alerts_raised": raised,
        "alerts_resolved": resolved,
        "transport_errors_ignored": ignored_transport,
    }
