"""DeleteBranch use case (hard delete, refused while plans/vouchers reference it)."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.domain.repositories.branch_repository import BranchRepository


@dataclass(frozen=True, slots=True)
class DeleteBranchCommand:
    branch_id: int


class DeleteBranchHandler:
    def __init__(self, repository: BranchRepository) -> None:
        self._repository = repository

    def handle(self, command: DeleteBranchCommand) -> None:
        self._repository.delete(command.branch_id)
