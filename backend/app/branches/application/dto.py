"""Application DTOs for the Branches context."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.branches.domain.entities.branch import Branch


@dataclass(frozen=True, slots=True)
class BranchDTO:
    id: int
    name: str
    location: str
    timezone: str
    device_ip: str | None
    max_clients: int | None
    device_status: str
    is_active: bool
    created_at: datetime | None
    updated_at: datetime | None
    # Live device count for this branch, supplied by the presentation layer
    # from the sessions snapshot. 0 for write responses, which never touch a
    # router.
    active_sessions: int = 0

    @classmethod
    def from_entity(cls, branch: Branch) -> "BranchDTO":
        if branch.id is None:
            raise ValueError("Branch must be persisted before it can be returned.")
        return cls(
            id=branch.id,
            name=branch.name,
            location=branch.location,
            timezone=branch.timezone,
            device_ip=branch.device_ip,
            max_clients=branch.max_clients,
            device_status=branch.device_status,
            is_active=branch.is_active,
            created_at=branch.created_at,
            updated_at=branch.updated_at,
        )


@dataclass(frozen=True, slots=True)
class BranchSummaryDTO:
    total: int
    active: int
    inactive: int


@dataclass(frozen=True, slots=True)
class BranchPage:
    items: list[BranchDTO]
    total: int
    page: int
    page_size: int
    summary: BranchSummaryDTO
