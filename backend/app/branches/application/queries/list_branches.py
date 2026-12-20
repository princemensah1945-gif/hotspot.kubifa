"""ListBranches query."""

from __future__ import annotations

from dataclasses import dataclass

from app.branches.application.dto import BranchDTO, BranchPage, BranchSummaryDTO
from app.branches.domain.repositories.branch_repository import BranchRepository

MAX_PAGE_SIZE = 200


@dataclass(frozen=True, slots=True)
class ListBranchesQuery:
    page: int = 1
    page_size: int = 50
    active_only: bool = False
    search: str | None = None


class ListBranchesHandler:
    def __init__(self, repository: BranchRepository) -> None:
        self._repository = repository

    def handle(self, query: ListBranchesQuery) -> BranchPage:
        page = max(1, query.page)
        page_size = min(max(1, query.page_size), MAX_PAGE_SIZE)

        items, total = self._repository.list(
            active_only=query.active_only,
            search=query.search,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
        total_all, active_all = self._repository.summary()
        return BranchPage(
            items=[BranchDTO.from_entity(branch) for branch in items],
            total=total,
            page=page,
            page_size=page_size,
            summary=BranchSummaryDTO(
                total=total_all,
                active=active_all,
                inactive=max(0, total_all - active_all),
            ),
        )
