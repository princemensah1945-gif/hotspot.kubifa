"""GetBranch query."""

from __future__ import annotations

from app.branches.application.dto import BranchDTO
from app.branches.domain.exceptions import BranchNotFound
from app.branches.domain.repositories.branch_repository import BranchRepository


class GetBranchHandler:
    def __init__(self, repository: BranchRepository) -> None:
        self._repository = repository

    def handle(self, branch_id: int) -> BranchDTO:
        branch = self._repository.get(branch_id)
        if branch is None:
            raise BranchNotFound()
        return BranchDTO.from_entity(branch)
