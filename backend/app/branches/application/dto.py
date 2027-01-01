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
    hotspot_subnets: list[str]
    device_ip: str | None
    max_clients: int | None
    upload_capacity_mbps: float | None
    download_capacity_mbps: float | None
    pcq_download_rate: float
    pcq_upload_rate: float
    pcq_total_limit_kib: int
    device_status: str
    is_active: bool
    branch_slug: str = ""
    portal_key: str = ""
    portal_url: str = ""
    created_at: datetime | None = None
    updated_at: datetime | None = None
    # Live device count for this branch, supplied by the presentation layer
    # from the sessions snapshot. 0 for write responses, which never touch a
    # router.
    active_sessions: int = 0
    free_trial_status: str = "UNKNOWN"
    free_trial_claims: int | None = None
    free_trial_daily_cap: int | None = None

    @classmethod
    def from_entity(cls, branch: Branch) -> "BranchDTO":
        if branch.id is None:
            raise ValueError("Branch must be persisted before it can be returned.")
        return cls(
            id=branch.id,
            name=branch.name,
            location=branch.location,
            timezone=branch.timezone,
            hotspot_subnets=list(branch.hotspot_subnets),
            device_ip=branch.device_ip,
            max_clients=branch.max_clients,
            upload_capacity_mbps=branch.upload_capacity_mbps,
            download_capacity_mbps=branch.download_capacity_mbps,
            pcq_download_rate=branch.pcq_download_rate,
            pcq_upload_rate=branch.pcq_upload_rate,
            pcq_total_limit_kib=branch.pcq_total_limit_kib,
            device_status=branch.device_status,
            is_active=branch.is_active,
            branch_slug=branch.branch_slug,
            portal_key=branch.portal_key,
            created_at=branch.created_at,
            updated_at=branch.updated_at,
            free_trial_status=branch.free_trial_status,
            free_trial_claims=branch.free_trial_claims,
            free_trial_daily_cap=branch.free_trial_daily_cap,
        )

    @property
    def portal_token(self) -> str:
        """Alias used by clients that call the public key a portal token."""
        return self.portal_key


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
