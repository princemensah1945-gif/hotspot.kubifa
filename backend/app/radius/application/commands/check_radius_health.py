"""CheckRadiusHealth use case (handler invoked by the Celery task and route).

A Status-Server packet is sent to every configuration; the persisted `status`
flips to ACTIVE or UNREACHABLE and `last_checked` is stamped.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from app.radius.application.dto import (
    RadiusConfigDTO,
    RadiusHealthProbeDTO,
    RadiusHealthSummaryDTO,
)
from app.radius.domain.entities.radius_config import ACTIVE, UNREACHABLE
from app.radius.domain.exceptions import RadiusConfigNotFound
from app.radius.domain.repositories.radius_repository import RadiusRepository
from app.radius.infrastructure.network.radius_pinger import RadiusPinger
from app.shared.clock import utcnow


class CheckRadiusHealthHandler:
    def __init__(
        self,
        *,
        repository: RadiusRepository,
        pinger: RadiusPinger,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._repository = repository
        self._pinger = pinger
        self._clock = clock

    def handle(self) -> RadiusHealthSummaryDTO:
        results = [self._probe(config) for config in self._repository.list()]
        return RadiusHealthSummaryDTO(
            checked=len(results),
            active=sum(1 for item in results if item.reachable),
            unreachable=sum(1 for item in results if not item.reachable),
            results=results,
        )

    def handle_one(self, config_id: int) -> RadiusConfigDTO:
        config = self._repository.get(config_id)
        if config is None:
            raise RadiusConfigNotFound()
        self._probe(config)
        return RadiusConfigDTO.from_entity(config)

    def _probe(self, config) -> RadiusHealthProbeDTO:  # noqa: ANN001
        probe = self._pinger.ping(
            server_ip=config.server_ip,
            secret=config.secret,
            port=config.auth_port,
        )
        checked_at = self._clock()
        config.mark_status(ACTIVE if probe.reachable else UNREACHABLE, checked_at)
        self._repository.save(config)
        return RadiusHealthProbeDTO(
            config_id=config.id or 0,
            name=config.name,
            server_ip=config.server_ip,
            reachable=probe.reachable,
            status=config.status,
            detail=probe.detail,
            checked_at=checked_at,
        )
