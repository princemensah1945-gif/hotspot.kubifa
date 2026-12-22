"""CreateBranch use case."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.application.dto import BranchDTO
from app.branches.domain.entities.branch import Branch
from app.branches.domain.repositories.branch_repository import BranchRepository


@dataclass(frozen=True, slots=True)
class CreateBranchCommand:
    name: str
    location: str
    timezone: str = "UTC"
    subnet: str | None = None
    upload_capacity_mbps: int | None = None
    download_capacity_mbps: int | None = None
    is_active: bool = True


class CreateBranchHandler:
    def __init__(self, repository: BranchRepository) -> None:
        self._repository = repository

    def handle(self, command: CreateBranchCommand) -> BranchDTO:
        # device_ip, max_clients and device_status stay UNKNOWN until a device
        # reports them.
        branch = Branch(
            id=None,
            name=command.name,
            location=command.location,
            timezone=command.timezone,
            subnet=command.subnet,
            upload_capacity_mbps=command.upload_capacity_mbps,
            download_capacity_mbps=command.download_capacity_mbps,
            is_active=command.is_active,
        )
        return BranchDTO.from_entity(self._repository.add(branch))
