"""UpdateBranch use case (partial update, including disable)."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.application.dto import BranchDTO
from app.branches.domain.exceptions import BranchNotFound
from app.branches.domain.repositories.branch_repository import BranchRepository


@dataclass(frozen=True, slots=True)
class UpdateBranchCommand:
    branch_id: int
    name: str | None = None
    location: str | None = None
    timezone: str | None = None
    subnet: str | None = None
    upload_capacity_mbps: float | None = None
    download_capacity_mbps: float | None = None
    pcq_download_rate: float | None = None
    pcq_upload_rate: float | None = None
    pcq_total_limit_kib: int | None = None
    is_active: bool | None = None


class UpdateBranchHandler:
    def __init__(self, repository: BranchRepository) -> None:
        self._repository = repository

    def handle(self, command: UpdateBranchCommand) -> BranchDTO:
        branch = self._repository.get(command.branch_id)
        if branch is None:
            raise BranchNotFound()

        changes: dict[str, object] = {
            field: value
            for field, value in (
                ("name", command.name),
                ("location", command.location),
                ("timezone", command.timezone),
                ("subnet", command.subnet),
                (
                    "upload_capacity_mbps",
                    command.upload_capacity_mbps,
                ),
                (
                    "download_capacity_mbps",
                    command.download_capacity_mbps,
                ),
                # `0` is a valid PCQ rate (no per-user cap): only `None` is
                # "leave unchanged".
                ("pcq_download_rate", command.pcq_download_rate),
                ("pcq_upload_rate", command.pcq_upload_rate),
                ("pcq_total_limit_kib", command.pcq_total_limit_kib),
            )
            if value is not None
        }
        if command.is_active is not None:
            changes["is_active"] = command.is_active

        updated = branch.change(**changes) if changes else branch
        return BranchDTO.from_entity(self._repository.update(updated))
